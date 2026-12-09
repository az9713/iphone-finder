"""Experimental BLE signal finder. Receives advertisements; never connects or pairs."""
import asyncio
from collections import deque
import copy
import re
import statistics
import threading
import time

import diagnostics as d

CAVEATS = [
    'Only devices emitting detectable Bluetooth LE advertisements appear. A phone with Bluetooth enabled may still not advertise a recognizable signal.',
    'Names can be missing or misleading, and Bluetooth addresses can rotate. A Wi-Fi IP/MAC entry is not automatically matched to a Bluetooth advertiser.',
    'Stronger/weaker signal is only a search clue. Walls, reflections, body position, laptop orientation and transmit power can change it without a distance change. No reliable metres, room or direction are inferred.',
    'PC discovery can miss isolated or sleeping devices.',
    'PC discovery cannot reliably distinguish Wi-Fi from Ethernet connections.',
]


def signal_summary(history, reference=None, current_time=None):
    at = time.time() if current_time is None else current_time
    recent = [rssi for when, rssi in history if 0 <= at - when <= 6]
    median = statistics.median(recent) if recent else None
    age = at - history[-1][0] if history else None
    delta = median - reference['rssi'] if median is not None and reference else None
    if age is None or age > 12:
        state = 'stale'
    elif len(recent) < 3:
        state = 'collecting'
    elif reference is None:
        state = 'no_reference'
    else:
        state = 'stronger' if delta >= 4 else 'weaker' if delta <= -4 else 'similar'
    return {'median_rssi': median, 'sample_seconds': len(recent), 'age_seconds': round(max(0, age), 1) if age is not None else None,
            'delta_db': round(delta, 1) if delta is not None else None, 'comparison': state}


class BluetoothFinder:
    def __init__(self):
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.running = False
        self.phase = 'idle'
        self.error = None
        self.records = {}
        self.target = None
        self.reference = None
        self.checkpoints = []
        self.room_measurement = None
        self.started = None
        self.deadline = None
        self.session_id = 0
        self.stop_reason = None
        self.events = deque(maxlen=30)
        self.room_survey = {'measurement': None, 'visits': []}
        self.next_signal_number = 1

    def event(self, name, reason=None):
        self.events.append({'at': d.now(), 'session_id': self.session_id, 'event': name, 'reason': reason})

    def start(self):
        try:
            import bleak  # Optional dependency; core Wi-Fi diagnostics still work without it.
        except ImportError:
            raise ValueError('Bluetooth finder dependency is missing. Run Setup Bluetooth Finder.cmd, then reopen the app.')
        with self.lock:
            if self.running:
                raise ValueError('Bluetooth search is already running.')
            self.stop_event = threading.Event()
            self.session_id += 1
            self.running = True
            self.phase = 'starting'
            self.error = None
            self.records = {}
            self.target = None
            self.reference = None
            self.checkpoints = []
            self.room_measurement = None
            self.room_survey = {'measurement': None, 'visits': []}
            self.next_signal_number = 1
            self.started = d.now()
            self.deadline = time.time() + 600
            self.stop_reason = None
            self.event('start_requested')
            threading.Thread(target=self.run, args=(self.session_id, self.stop_event, self.deadline), daemon=True).start()
        return self.snapshot()

    def stop(self):
        self.stop_event.set()
        with self.lock:
            if self.running:
                self.phase = 'stopping'
                self.event('stop_requested', 'requested')
            if self.room_measurement and self.room_measurement['status'] == 'measuring':
                self.room_measurement['status'] = 'cancelled'
            self.cancel_survey()

    def receive(self, device, advertisement):
        at = time.time()
        rssi = advertisement.rssi
        if not isinstance(rssi, (int, float)) or not -127 < rssi < 0:
            return
        with self.lock:
            address = device.address
            if address not in self.records and len(self.records) >= 256:
                candidates = [k for k in self.records if k != self.target]
                if candidates:
                    del self.records[min(candidates, key=lambda k: self.records[k]['last_seen'])]
            if address not in self.records:
                self.records[address] = {'address': address, 'name': None, 'signal_number': self.next_signal_number,
                    'history': deque(maxlen=180), 'packets': 0, 'last_seen': at}
                self.next_signal_number += 1
            record = self.records[address]
            record['name'] = advertisement.local_name or device.name or record['name']
            # A company identifier is a hint, not a model or ownership identification.
            record['apple_company_data'] = record.get('apple_company_data', False) or 0x004C in getattr(advertisement, 'manufacturer_data', {})
            record['iphone_name_hint'] = bool(re.search('iphone', record['name'] or '', re.I))
            record['last_seen'] = at
            record['packets'] += 1
            record['rssi'] = rssi
            history = record['history']
            if history and int(history[-1][0]) == int(at):
                history[-1] = (at, rssi)
            else:
                history.append((at, rssi))
            measurement = self.room_survey['measurement']
            if measurement and measurement['status'] == 'measuring' and at <= measurement['ends']:
                self.add_survey_candidate(measurement, record)

    @staticmethod
    def add_survey_candidate(measurement, record):
        if not (record.get('apple_company_data') or record.get('iphone_name_hint')):
            return
        address = record['address']
        if address in measurement['candidates'] or len(measurement['candidates']) < 256:
            measurement['candidates'][address] = {key: record.get(key) for key in
                ('address', 'name', 'signal_number', 'apple_company_data', 'iphone_name_hint')}

    def cancel_survey(self):
        measurement = self.room_survey['measurement']
        if measurement and measurement['status'] == 'measuring':
            measurement['status'] = 'cancelled'

    def begin_room_survey(self, label):
        if label not in ('Room 1', 'Room 2', 'Room 3'):
            raise ValueError('Choose Room 1, Room 2 or Room 3.')
        with self.lock:
            if not self.running or self.phase in ('stopping', 'error'):
                raise ValueError('Start searching before checking a room.')
            self.update_room_survey(time.time())
            active = self.room_survey['measurement']
            if ((active and active['status'] == 'measuring') or
                    (self.room_measurement and self.room_measurement['status'] == 'measuring')):
                raise ValueError('A room check is already in progress.')
            at = time.time()
            measurement = {'label': label, 'started': at, 'ends': at + 20,
                           'duration': 20, 'elapsed': 0, 'status': 'measuring', 'candidates': {}}
            for record in self.records.values():
                if at - record['last_seen'] <= 12:
                    self.add_survey_candidate(measurement, record)
            self.room_survey['measurement'] = measurement
        return self.snapshot()

    def update_room_survey(self, at):
        measurement = self.room_survey['measurement']
        if not measurement or measurement['status'] != 'measuring':
            return
        if not self.running:
            self.cancel_survey()
            return
        measurement['elapsed'] = round(max(0, min(at, measurement['ends']) - measurement['started']), 1)
        if at < measurement['ends']:
            return
        results = []
        for address, metadata in measurement['candidates'].items():
            record = self.records.get(address)
            samples = [(when, rssi) for when, rssi in record['history']
                       if measurement['started'] <= when <= measurement['ends']] if record else []
            enough = len(samples) >= 3 and measurement['ends'] - samples[-1][0] <= 6
            results.append({**metadata, 'status': 'measured' if enough else 'insufficient',
                            'rssi': statistics.median([rssi for _, rssi in samples]) if enough else None,
                            'sample_seconds': len(samples)})
        prior = [visit for visit in self.room_survey['visits'] if visit['label'] == measurement['label']]
        sequence = prior[-1]['sequence'] + 1 if prior else 1
        visit = {'label': measurement['label'], 'sequence': sequence, 'started': measurement['started'],
                 'ended': measurement['ends'], 'duration': measurement['duration'], 'results': results}
        visits = self.room_survey['visits']
        visits.append(visit)
        # Keep three checks per room, independently of how often other rooms are checked.
        same_room = [item for item in visits if item['label'] == visit['label']]
        if len(same_room) > 3:
            visits.remove(same_room[0])
        measurement['status'] = 'complete'
        measurement['measured_count'] = sum(item['status'] == 'measured' for item in results)

    def select(self, address):
        with self.lock:
            if address not in self.records:
                raise ValueError('That signal has not been observed in this search.')
            self.target = address
            self.reference = None
            self.checkpoints = []
            self.room_measurement = None
        return self.snapshot()

    def begin_room_measurement(self, label):
        if not isinstance(label, str) or not label.strip() or len(label) > 80:
            raise ValueError('Choose a room name of 1–80 characters.')
        with self.lock:
            record = self.records.get(self.target)
            if not self.running or not record:
                raise ValueError('Start searching and choose a signal first.')
            if time.time() - record['last_seen'] > 12:
                raise ValueError('There is no recent signal. Wait for it to reappear before checking a room.')
            if self.room_measurement and self.room_measurement['status'] == 'measuring':
                raise ValueError('A room check is already in progress.')
            if self.room_survey['measurement'] and self.room_survey['measurement']['status'] == 'measuring':
                raise ValueError('A room check is already in progress.')
            self.room_measurement = {'label': label.strip(), 'address': self.target, 'started': time.time(),
                                     'status': 'measuring', 'elapsed': 0}
        return self.snapshot()

    def update_room_measurement(self, at):
        measurement = self.room_measurement
        if not measurement or measurement['status'] != 'measuring':
            return
        measurement['elapsed'] = round(max(0, at - measurement['started']), 1)
        if not self.running or measurement['address'] != self.target:
            measurement['status'] = 'cancelled'
            return
        record = self.records.get(self.target)
        history = [(when, rssi) for when, rssi in record['history'] if measurement['started'] <= when <= at] if record else []
        if measurement['elapsed'] >= 8 and len(history) >= 3 and at - history[-1][0] <= 6:
            rssi = statistics.median([value for _, value in history])
            self.reference = {'rssi': rssi, 'at': d.now(), 'address': self.target}
            point = {**self.reference, 'label': measurement['label'], 'sample_seconds': len(history),
                     'measurement_seconds': measurement['elapsed']}
            self.checkpoints.append(point)
            self.checkpoints = self.checkpoints[-30:]
            measurement.update(status='complete', result=copy.deepcopy(point))
        elif measurement['elapsed'] >= 20:
            measurement['status'] = 'insufficient'

    def mark_reference(self, label='Starting point'):
        if not isinstance(label, str) or not label.strip() or len(label) > 80:
            raise ValueError('Give this measured spot a label of 1–80 characters.')
        with self.lock:
            record = self.records.get(self.target)
            if not self.running or not record:
                raise ValueError('Start searching and choose a signal first.')
            summary = signal_summary(record['history'])
            if summary['sample_seconds'] < 3 or summary['comparison'] == 'stale':
                raise ValueError('Wait for at least three recent seconds of readings before marking a reference.')
            self.reference = {'rssi': summary['median_rssi'], 'at': d.now(), 'address': self.target}
            self.checkpoints.append({**self.reference, 'label': label.strip(), 'sample_seconds': summary['sample_seconds']})
            self.checkpoints = self.checkpoints[-30:]
        return self.snapshot()

    def snapshot(self):
        at = time.time()
        with self.lock:
            self.update_room_measurement(at)
            self.update_room_survey(at)
            devices = []
            for record in self.records.values():
                row = {k: v for k, v in record.items() if k != 'history'}
                row.update(signal_summary(record['history'], self.reference if record['address'] == self.target else None, at))
                devices.append(row)
            devices.sort(key=lambda x: (x['age_seconds'] > 12, -x['rssi']))
            chosen = copy.deepcopy(next((x for x in devices if x['address'] == self.target), None))
            if chosen:
                chosen['history'] = [{'age_seconds': round(at - when, 2), 'rssi': rssi}
                                     for when, rssi in self.records[self.target]['history'] if 0 <= at - when <= 120]
                if not self.running:
                    chosen['comparison'] = 'stopped'
            return {'running': self.running, 'phase': self.phase, 'error': self.error, 'started': self.started,
                    'session_id': self.session_id, 'stop_reason': self.stop_reason, 'events': list(self.events),
                    'seconds_remaining': max(0, int(self.deadline - at)) if self.running and self.deadline else 0,
                    'devices': devices, 'target': chosen, 'reference': copy.deepcopy(self.reference), 'checkpoints': copy.deepcopy(self.checkpoints),
                    'room_measurement': copy.deepcopy(self.room_measurement),
                    'room_survey': copy.deepcopy(self.room_survey),
                    'caveats': list(CAVEATS), 'method': 'Bluetooth LE advertisements, received locally. No pairing or connection.'}

    def run(self, session_id, stop_event, deadline):
        def receive_current(device, advertisement):
            with self.lock:
                if session_id == self.session_id and not stop_event.is_set():
                    self.receive(device, advertisement)
        async def scan():
            from bleak import BleakScanner
            # Active scanning requests scan responses for names; it does not pair or connect.
            async with BleakScanner(detection_callback=receive_current, scanning_mode='active'):
                with self.lock:
                    if session_id != self.session_id:
                        return
                    self.phase = 'searching'
                    self.event('scanner_ready')
                while not stop_event.is_set() and time.time() < deadline:
                    with self.lock:
                        self.update_room_survey(time.time())
                    await asyncio.sleep(.25)
        try:
            asyncio.run(scan())
        except Exception as exc:
            with self.lock:
                if session_id == self.session_id:
                    self.error = f'Bluetooth search could not continue: {exc}. Check that Bluetooth is enabled and available to Windows apps.'
                    self.phase = 'error'
                    self.stop_reason = 'scanner_error'
                    self.event('scanner_error', str(exc))
        finally:
            with self.lock:
                if session_id == self.session_id:
                    self.running = False
                    self.cancel_survey()
                    if self.phase != 'error':
                        self.phase = 'stopped'
                        self.stop_reason = 'requested' if stop_event.is_set() else 'time_limit'
                    self.event('scanner_finished', self.stop_reason)
