from collections import deque
import tempfile
import sys
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import app
import finder


class SignalFinder(unittest.TestCase):
    def wait_until(self, predicate):
        for _ in range(300):
            if predicate():return
            threading.Event().wait(.01)
        self.fail('Finder lifecycle did not finish within three seconds')

    def test_scanner_startup_failure_is_not_reported_as_normal_stop(self):
        class FailedScanner:
            def __init__(self,**kwargs):pass
            async def __aenter__(self):raise RuntimeError('simulated radio unavailable')
            async def __aexit__(self,*args):pass
        f=finder.BluetoothFinder()
        with patch.dict(sys.modules,{'bleak':SimpleNamespace(BleakScanner=FailedScanner)}):
            f.start();self.wait_until(lambda:not f.running)
        state=f.snapshot()
        self.assertEqual(state['phase'],'error')
        self.assertEqual(state['stop_reason'],'scanner_error')
        self.assertIn('simulated radio unavailable',state['error'])

    def test_clean_stop_and_restart_have_distinct_sessions(self):
        class Scanner:
            def __init__(self,**kwargs):pass
            async def __aenter__(self):return self
            async def __aexit__(self,*args):pass
        f=finder.BluetoothFinder()
        with patch.dict(sys.modules,{'bleak':SimpleNamespace(BleakScanner=Scanner)}):
            for expected in (1,2,3):
                f.start();self.wait_until(lambda:f.phase=='searching')
                self.assertEqual(f.session_id,expected)
                f.stop();self.wait_until(lambda:not f.running)
                self.assertEqual(f.stop_reason,'requested')
        self.assertEqual(sum(e['event']=='scanner_ready' for e in f.events),3)

    def test_expired_search_records_time_limit_reason(self):
        class Scanner:
            def __init__(self,**kwargs):pass
            async def __aenter__(self):return self
            async def __aexit__(self,*args):pass
        f=finder.BluetoothFinder();f.running=True;f.session_id=1
        with patch.dict(sys.modules,{'bleak':SimpleNamespace(BleakScanner=Scanner)}):
            f.run(1,threading.Event(),time.time()-1)
        self.assertFalse(f.running)
        self.assertEqual(f.stop_reason,'time_limit')

    def test_old_worker_cannot_stop_or_error_a_new_search(self):
        class FailedScanner:
            def __init__(self,**kwargs):pass
            async def __aenter__(self):raise RuntimeError('old worker')
            async def __aexit__(self,*args):pass
        f=finder.BluetoothFinder();f.running=True;f.phase='searching';f.session_id=2
        with patch.dict(sys.modules,{'bleak':SimpleNamespace(BleakScanner=FailedScanner)}):
            f.run(1,threading.Event(),time.time()+10)
        self.assertTrue(f.running)
        self.assertEqual(f.phase,'searching')
        self.assertIsNone(f.error)

    def test_comparison_uses_recent_median_not_single_peak(self):
        history=[(96,-72),(97,-71),(98,-45),(99,-73),(100,-72)]
        s=finder.signal_summary(history,{'rssi':-80},100)
        self.assertEqual(s['median_rssi'],-72)
        self.assertEqual(s['comparison'],'stronger')
        self.assertEqual(s['delta_db'],8)

    def test_stale_signal_never_gives_warmer_guidance(self):
        s=finder.signal_summary([(80,-40)],{'rssi':-90},100)
        self.assertEqual(s['comparison'],'stale')
        self.assertIsNone(s['delta_db'])

    def test_no_reference_and_insufficient_data_are_explicit(self):
        self.assertEqual(finder.signal_summary([(100,-50)],None,100)['comparison'],'collecting')
        self.assertEqual(finder.signal_summary([(98,-50),(99,-52),(100,-51)],None,100)['comparison'],'no_reference')

    def test_one_sample_second_avoids_packet_rate_bias(self):
        f=finder.BluetoothFinder()
        device=SimpleNamespace(address='AA:BB:CC:DD:EE:FF',name=None)
        with patch.object(finder.time,'time',return_value=100.2):
            f.receive(device,SimpleNamespace(rssi=-70,local_name='Phone'))
            f.receive(device,SimpleNamespace(rssi=-60,local_name=None))
        record=f.records[device.address]
        self.assertEqual(len(record['history']),1)
        self.assertEqual(record['name'],'Phone')
        self.assertEqual(record['packets'],2)

    def test_apple_company_hint_does_not_identify_an_iphone(self):
        f=finder.BluetoothFinder();device=SimpleNamespace(address='AA:BB:CC:DD:EE:FF',name=None)
        f.receive(device,SimpleNamespace(rssi=-65,local_name=None,manufacturer_data={0x004C:b'example'}))
        record=f.records[device.address]
        self.assertTrue(record['apple_company_data'])
        self.assertFalse(record['iphone_name_hint'])
        self.assertNotIn('manufacturer_data',record)
        f.receive(device,SimpleNamespace(rssi=-64,local_name=None,manufacturer_data={}))
        self.assertTrue(record['apple_company_data'])

    def test_late_broadcast_name_is_only_a_name_hint(self):
        f=finder.BluetoothFinder();device=SimpleNamespace(address='AA:BB:CC:DD:EE:FF',name=None)
        f.receive(device,SimpleNamespace(rssi=-65,local_name=None,manufacturer_data={}))
        self.assertFalse(f.records[device.address]['iphone_name_hint'])
        f.receive(device,SimpleNamespace(rssi=-65,local_name='Test iPhone',manufacturer_data={}))
        self.assertTrue(f.records[device.address]['iphone_name_hint'])
        self.assertFalse(f.records[device.address]['apple_company_data'])

    def make_ready(self):
        f=finder.BluetoothFinder();at=time.time();address='AA:BB:CC:DD:EE:FF'
        f.records[address]={'address':address,'name':'Test signal','rssi':-70,'last_seen':at,'packets':3,
                            'history':deque([(at-2,-70),(at-1,-72),(at,-71)],maxlen=180)}
        f.running=True;f.target=address
        return f

    def test_measured_spot_is_real_reference_and_reset_for_another_signal(self):
        f=self.make_ready();state=f.mark_reference('Bedroom doorway')
        self.assertEqual(state['reference']['rssi'],-71)
        self.assertEqual(state['checkpoints'][0]['label'],'Bedroom doorway')
        f.select(f.target)
        self.assertIsNone(f.reference)
        self.assertEqual(f.checkpoints,[])

    def test_missing_target_or_old_samples_cannot_be_marked(self):
        f=finder.BluetoothFinder()
        with self.assertRaises(ValueError):f.mark_reference()
        f=self.make_ready();f.records[f.target]['history']=deque([(time.time()-30,-50)])
        with self.assertRaises(ValueError):f.mark_reference()

    def test_stopped_search_reports_historical_readings(self):
        f=self.make_ready();f.running=False
        s=f.snapshot()
        self.assertEqual(s['target']['comparison'],'stopped')
        self.assertIn('PC discovery can miss isolated or sleeping devices.',s['caveats'])

    def test_room_check_uses_only_measurements_after_it_started(self):
        f=self.make_ready();at=time.time();record=f.records[f.target]
        record['history']=deque([(at-1,-20)],maxlen=180)
        with patch.object(finder.time,'time',return_value=at):f.begin_room_measurement('Room 1')
        record['history'].extend([(at+2,-70),(at+5,-71),(at+8,-72)])
        record['last_seen']=at+8
        with patch.object(finder.time,'time',return_value=at+9):s=f.snapshot()
        self.assertEqual(s['room_measurement']['status'],'complete')
        self.assertEqual(s['checkpoints'][0]['rssi'],-71)
        self.assertEqual(s['checkpoints'][0]['sample_seconds'],3)

    def test_room_check_waits_at_least_eight_seconds(self):
        f=self.make_ready();at=time.time();record=f.records[f.target]
        with patch.object(finder.time,'time',return_value=at):f.begin_room_measurement('Room 1')
        record['history'].extend([(at+1,-65),(at+2,-66),(at+3,-67)]);record['last_seen']=at+3
        with patch.object(finder.time,'time',return_value=at+4):s=f.snapshot()
        self.assertEqual(s['room_measurement']['status'],'measuring')
        self.assertEqual(s['checkpoints'],[])

    def test_room_check_times_out_without_inventing_a_result(self):
        f=self.make_ready();at=time.time();record=f.records[f.target]
        record['history']=deque([(at-1,-20)],maxlen=180)
        with patch.object(finder.time,'time',return_value=at):f.begin_room_measurement('Room 1')
        record['history'].append((at+19,-70));record['last_seen']=at+19
        with patch.object(finder.time,'time',return_value=at+20):s=f.snapshot()
        self.assertEqual(s['room_measurement']['status'],'insufficient')
        self.assertEqual(s['checkpoints'],[])

    def test_stop_cancels_a_room_check(self):
        f=self.make_ready();f.begin_room_measurement('Room 1');f.stop()
        self.assertEqual(f.room_measurement['status'],'cancelled')
        self.assertEqual(f.checkpoints,[])

    def test_bluetooth_search_and_wifi_measurements_cannot_overlap(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager=app.Manager(tmp);manager.finder.running=True
            with self.assertRaises(app.BusyError):manager.start({'label':'Desk','seconds':15})
            with self.assertRaises(app.BusyError):manager.start_discovery()


if __name__=='__main__':unittest.main()
