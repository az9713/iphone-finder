import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

import app
import diagnostics as d


SAMPLE = '''There is 1 interface on the system:
    Name                   : Wi-Fi
    Description            : Example Wi-Fi 6 adapter
    State                  : connected
    SSID                   : Test network : with colon
    AP BSSID               : 12:34:56:78:90:ab
    Band                   : 5 GHz
    Channel                : 157
    Radio type             : 802.11ax
    Receive rate (Mbps)    : 1201
    Transmit rate (Mbps)   : 1201
    Signal                 : 80%
    Rssi                   : -54
'''


class Measurements(unittest.TestCase):
    def test_wifi_parsing_preserves_ssid_and_numeric_fields(self):
        w = d.parse_wifi(SAMPLE)
        self.assertEqual(w['ssid'], 'Test network : with colon')
        self.assertEqual(w['rssi_dbm'], -54)
        self.assertEqual(w['rx_mbps'], 1201)
        self.assertIsNone(w['error'])

    def test_permission_failure_is_unknown_not_zero(self):
        w = d.parse_wifi('Access denied. Location permission is required.')
        self.assertIsNone(w['rssi_dbm'])
        self.assertIsNotNone(w['error'])

    def test_multiple_interfaces_selects_connected(self):
        text = '    Name : Unused\n    State : disconnected\n' + SAMPLE
        self.assertEqual(d.parse_wifi(text)['name'], 'Wi-Fi')

    def test_ping_ignores_unreachable_even_with_success_exit(self):
        with patch.object(d, 'command', return_value=(0, 'Reply from 192.168.1.1: Destination host unreachable.', '')):
            self.assertIsNone(d.ping('1.1.1.1'))
        with patch.object(d, 'command', return_value=(0, 'Reply from 192.168.1.1: bytes=32 time<1ms TTL=64', '')):
            self.assertEqual(d.ping('192.168.1.1'), .5)

    def test_statistics_count_loss_and_do_not_bridge_missing_replies(self):
        s = d.summarize([10, 20, None, 100, 102])
        self.assertEqual(s['loss_percent'], 20)
        self.assertEqual(s['median_ms'], 60)
        self.assertEqual(s['p95_ms'], 102)
        self.assertEqual(s['jitter_ms'], 6)
        self.assertIsNone(d.summarize([])['loss_percent'])
        self.assertIsNone(d.summarize([None]*5)['median_ms'])

    def test_blocked_router_is_not_called_a_wireless_fault(self):
        session = {'route': {'interface': 'Wi-Fi'}, 'wifi_start': {'name': 'Wi-Fi', 'state': 'connected'},
                   'targets': {'gateway': '192.168.1.1', 'cloudflare': '1.1.1.1', 'google': '8.8.8.8'},
                   'samples': [{'phase': 'baseline', 'gateway': None, 'cloudflare': 10, 'google': 12} for _ in range(10)]}
        f = d.findings(session)
        self.assertTrue(any('did not answer' in x['title'] for x in f))
        self.assertFalse(any('Local path' in x['title'] or x['level']=='ok' for x in f))

    def test_insufficient_loaded_samples_do_not_diagnose_queueing(self):
        session = {'route': {'interface': 'Wi-Fi'}, 'wifi_start': {'name': 'Wi-Fi', 'state': 'connected'},
                   'targets': {'cloudflare': '1.1.1.1'},
                   'samples': [{'phase': 'baseline', 'cloudflare': 10} for _ in range(10)] +
                              [{'phase': 'download', 'cloudflare': 200}]}
        self.assertFalse(any('Latency rose' in x['title'] for x in d.findings(session)))

    def test_partial_external_loss_gets_notice_instead_of_healthy_finding(self):
        session = {'route': {'interface': 'Wi-Fi'}, 'wifi_start': {'name': 'Wi-Fi', 'state': 'connected'},
                   'targets': {'gateway': '192.168.1.1', 'cloudflare': '1.1.1.1', 'google': '8.8.8.8'},
                   'samples': [{'phase': 'baseline', 'gateway': 2, 'cloudflare': 10 if i else None, 'google': 12} for i in range(15)]}
        results = d.findings(session)
        self.assertTrue(any('Some internet probes' in f['title'] for f in results))
        self.assertFalse(any(f['level']=='ok' for f in results))

    def test_failed_download_never_reports_speed(self):
        fake = unittest.mock.Mock()
        fake.open.side_effect = urllib.error.HTTPError('https://speed.cloudflare.com', 401, 'Unauthorized', {}, None)
        with patch('urllib.request.build_opener', return_value=fake):
            result = d.transfer('download', 1024, threading.Event(), lambda *_: None)
        self.assertIn('error', result)
        self.assertNotIn('mbps', result)

    def test_restore_running_session_marks_interrupted(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, 'session-1.json').write_text(json.dumps({'id': '1', 'status': 'running'}))
            manager = app.Manager(tmp)
            self.assertEqual(manager.sessions[0]['status'], 'interrupted')

    def test_stop_saves_partial_measurements(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = app.Manager(tmp)
            with patch.object(d, 'route_snapshot', return_value={'interface': 'Wi-Fi', 'gateway': '192.168.1.1'}), \
                 patch.object(d, 'wifi_snapshot', return_value=d.parse_wifi(SAMPLE)), \
                 patch.object(d, 'ping', return_value=10):
                run = manager.start({'label': 'Cancellation test', 'seconds': 15, 'budget': 'none'})
                manager.stop()
                for _ in range(200):
                    if manager.active is None:
                        break
                    threading.Event().wait(.01)
                self.assertIsNone(manager.active)
                saved = json.loads(Path(tmp, f"session-{run['id']}.json").read_text())
                self.assertEqual(saved['status'], 'cancelled')


class LocalServer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server = app.Server(('127.0.0.1', 0), app.Manager(self.tmp.name))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f'http://127.0.0.1:{self.server.server_port}'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def test_host_and_post_origin_protection(self):
        req = urllib.request.Request(self.url+'/api/bootstrap', headers={'Host': 'attacker.example'})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req)
        self.assertEqual(ctx.exception.code, 403)
        req = urllib.request.Request(self.url+'/api/stop', data=b'{}', headers={'Origin':'https://attacker.example','X-App-Token':self.server.token})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req)
        self.assertEqual(ctx.exception.code, 403)

    def test_invalid_start_rejected_and_history_unchanged(self):
        req = urllib.request.Request(self.url+'/api/start', data=b'{"label":"Desk","seconds":-1}',
                                     headers={'Origin':self.url,'X-App-Token':self.server.token})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req)
        self.assertEqual(ctx.exception.code, 400)
        self.assertEqual(self.server.manager.sessions, [])

    def test_static_files_and_no_arbitrary_file_access(self):
        with urllib.request.urlopen(self.url+'/') as response:
            self.assertIn(b'Find where the slowdown starts', response.read())
            self.assertIn("frame-ancestors 'none'", response.headers['Content-Security-Policy'])
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(self.url+'/../app.py')
        self.assertEqual(ctx.exception.code, 404)


if __name__ == '__main__':
    unittest.main()
