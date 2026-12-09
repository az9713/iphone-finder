"""Multi-signal room checks: actual sampling rules without requiring a radio."""
from collections import deque
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import finder


class RoomSurvey(unittest.TestCase):
    def setUp(self):
        self.finder = finder.BluetoothFinder()
        self.finder.running = True
        self.finder.phase = 'searching'

    def receive(self, address, at, rssi=-65, apple=True, name=None):
        with patch.object(finder.time, 'time', return_value=at):
            self.finder.receive(SimpleNamespace(address=address, name=None),
                SimpleNamespace(rssi=rssi, local_name=name, manufacturer_data={0x004C:b'hint'} if apple else {}))

    def start(self, label='Room 1', at=100):
        with patch.object(finder.time, 'time', return_value=at):
            return self.finder.begin_room_survey(label)

    def snapshot(self, at=120):
        with patch.object(finder.time, 'time', return_value=at):
            return self.finder.snapshot()

    def measure(self, label, start, address='A', rssi=-60):
        self.start(label, start)
        for offset in (2, 10, 19):
            self.receive(address, start+offset, rssi)
        return self.snapshot(start+20)['room_survey']

    def test_all_matching_signals_without_selection_including_faint_and_late(self):
        self.receive('A', 99, -20)
        self.receive('not-apple', 99, apple=False)
        self.start()
        for at in (102, 110, 119):
            self.receive('A', at, -60)
            self.receive('B', at, -95)  # First heard after the room check began.
            self.receive('C', at, -75, apple=False, name='Example iPhone')
            self.receive('not-apple', at, apple=False)
        survey = self.snapshot()['room_survey']
        rows = {r['address']:r for r in survey['visits'][0]['results']}
        self.assertEqual(set(rows), {'A','B','C'})
        self.assertEqual(rows['A']['rssi'], -60)  # Pre-start -20 excluded.
        self.assertEqual(rows['B']['rssi'], -95)
        self.assertTrue(all(r['status']=='measured' for r in rows.values()))
        self.assertIsNone(self.finder.target)

    def test_collects_more_than_four_candidates(self):
        self.start()
        for i in range(7):
            for at in (101, 110, 119):
                self.receive(str(i), at)
        self.assertEqual(len(self.snapshot()['room_survey']['visits'][0]['results']), 7)

    def test_full_twenty_second_window_and_late_snapshot_excludes_later_samples(self):
        self.start()
        for at in (101, 109, 118):self.receive('A', at, -70)
        self.assertEqual(self.snapshot(119.9)['room_survey']['measurement']['status'], 'measuring')
        self.receive('A', 121, -10)
        visit = self.snapshot(130)['room_survey']['visits'][0]
        self.assertEqual(visit['duration'], 20)
        self.assertEqual(visit['results'][0]['rssi'], -70)
        self.assertEqual(visit['results'][0]['sample_seconds'], 3)

    def test_insufficient_stale_and_missing_samples_never_become_measurements(self):
        for address in ('none','single','stale'):self.receive(address, 99, -20)
        self.start()
        self.receive('single', 119, -30)
        for at in (101, 102, 103):self.receive('stale', at, -40)
        rows = self.snapshot()['room_survey']['visits'][0]['results']
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(r['status']=='insufficient' and r['rssi'] is None for r in rows))

    def test_saved_visits_survive_target_selection_and_stop(self):
        self.measure('Room 1', 100)
        self.measure('Room 2', 130)
        before = self.snapshot(150)['room_survey']['visits']
        self.finder.select('A')
        self.start('Room 3', 160)
        self.finder.stop()
        survey = self.snapshot(180)['room_survey']
        self.assertEqual(survey['measurement']['status'], 'cancelled')
        self.assertEqual(survey['visits'], before)

    def test_last_three_visits_per_room_kept_with_monotonic_check_number(self):
        for i in range(4):self.measure('Room 1', 100+i*30)
        self.measure('Room 2', 250)
        visits=self.finder.room_survey['visits']
        self.assertEqual([v['sequence'] for v in visits if v['label']=='Room 1'], [2,3,4])
        self.assertEqual(sum(v['label']=='Room 2' for v in visits), 1)

    def test_no_signal_still_records_an_honest_empty_check(self):
        self.start()
        survey=self.snapshot()['room_survey']
        self.assertEqual(survey['visits'][0]['results'], [])
        self.assertEqual(survey['measurement']['measured_count'], 0)

    def test_invalid_room_stopped_scanner_and_overlapping_checks_rejected(self):
        for label in (None, 'Room 4', 'Bedroom', ['Room 1']):
            with self.assertRaises(ValueError):self.start(label)
        self.finder.running=False
        with self.assertRaises(ValueError):self.start()
        self.finder.running=True
        self.start()
        with self.assertRaises(ValueError):self.start('Room 2', 101)
        self.finder.cancel_survey()
        self.finder.room_measurement={'status':'measuring'}
        with self.assertRaises(ValueError):self.start('Room 2', 101)

    def test_original_room_check_cannot_overlap_all_signal_check(self):
        self.receive('A', 99)
        self.finder.select('A')
        self.start()
        with patch.object(finder.time,'time',return_value=101):
            with self.assertRaises(ValueError):self.finder.begin_room_measurement('Room 2')

    def test_sample_seconds_are_not_packet_count_and_signal_labels_are_stable(self):
        self.start()
        for at in (101.1,101.2,101.3,118):self.receive('A',at)
        row=self.snapshot()['room_survey']['visits'][0]['results'][0]
        self.assertEqual(row['sample_seconds'], 2)
        self.assertEqual(row['status'], 'insufficient')
        self.assertEqual(row['signal_number'],self.finder.records['A']['signal_number'])

    def test_new_search_clears_survey(self):
        self.measure('Room 1',100)
        self.finder.running=False
        with patch.object(finder.threading.Thread,'start'):
            state=self.finder.start()
        self.assertEqual(state['room_survey'],{'measurement':None,'visits':[]})
        self.assertEqual(self.finder.next_signal_number,1)


if __name__=='__main__':unittest.main()
