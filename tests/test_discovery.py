import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import app
import diagnostics as d
import discovery


CONTEXT = {'ssid': 'Test Wi-Fi', 'interface': 'Wi-Fi', 'interface_index': 12,
           'source_ip': '192.168.1.10', 'network': '192.168.1.0/24',
           'hosts': ['192.168.1.1', '192.168.1.20'], 'mac': 'AA-BB-CC-DD-EE-10',
           'gateway': '192.168.1.1', 'pc_name': 'Test PC'}
NEIGHBORS = [{'IPAddress': '192.168.1.30', 'LinkLayerAddress': '02-00-00-00-00-30', 'State': 'Stale'}]


class DeviceDiscovery(unittest.TestCase):
    def test_scope_excludes_source_broadcast_and_network(self):
        network, hosts = discovery.subnet_hosts('192.168.1.10', 24)
        self.assertEqual(network, '192.168.1.0/24')
        self.assertEqual(len(hosts), 253)
        for address in ('192.168.1.0', '192.168.1.255', '192.168.1.10'):
            self.assertNotIn(address, hosts)

    def test_scope_refuses_public_and_large_networks(self):
        for ip, prefix in [('8.8.8.8', 24), ('10.1.1.1', 8), ('127.0.0.1', 24)]:
            with self.subTest(ip=ip), self.assertRaises(ValueError):
                discovery.subnet_hosts(ip, prefix)

    def test_neighbor_filter_omits_invalid_and_unreachable_entries(self):
        rows = NEIGHBORS + [
            {'IPAddress': '192.168.1.255', 'LinkLayerAddress': 'FF-FF-FF-FF-FF-FF', 'State': 'Permanent'},
            {'IPAddress': '224.0.0.251', 'LinkLayerAddress': '01-00-5E-00-00-FB', 'State': 'Permanent'},
            {'IPAddress': '192.168.1.31', 'LinkLayerAddress': '00-00-00-00-00-00', 'State': 'Incomplete'},
            {'IPAddress': '192.168.1.32', 'LinkLayerAddress': '02-00-00-00-00-32', 'State': 'Unreachable'},
            {'IPAddress': '10.1.1.10', 'LinkLayerAddress': '02-00-00-00-00-40', 'State': 'Reachable'}, None]
        result = discovery.normalize_neighbors(rows, CONTEXT['network'])
        self.assertEqual(list(result), ['192.168.1.30'])
        self.assertIn('unconfirmed', result['192.168.1.30']['evidence'])

    def test_scan_keeps_cache_distinct_from_a_fresh_ping(self):
        with patch.object(discovery, 'context', return_value=CONTEXT), \
             patch.object(d, 'powershell', return_value=NEIGHBORS), \
             patch.object(discovery, 'resolve_arp', side_effect=lambda ip, _: '02-00-00-00-00-01' if ip.endswith('.1') else None), \
             patch.object(d, 'ping', side_effect=lambda ip: 2 if ip.endswith('.1') else None), \
             patch.object(d, 'wifi_snapshot', return_value={'name': 'Wi-Fi', 'ssid': 'Test Wi-Fi'}):
            result = discovery.scan(threading.Event(), lambda *_: None)
        self.assertEqual(result['status'], 'complete')
        devices = {x['ip']: x for x in result['devices']}
        self.assertEqual(len(devices), 3)
        self.assertEqual(devices['192.168.1.1']['role'], 'Router / gateway')
        self.assertIn('Ping reply', devices['192.168.1.1']['evidence'])
        self.assertIn('unconfirmed', devices['192.168.1.30']['evidence'])
        self.assertIsNone(devices['192.168.1.30']['ping_ms'])
        self.assertEqual(result['caveats'], discovery.CAVEATS)
        self.assertTrue(all(x['connection_type'].startswith('Unknown') for x in devices.values()))

    def test_errors_still_include_requested_caveats(self):
        with patch.object(discovery, 'context', side_effect=RuntimeError('Wi-Fi disconnected')):
            result = discovery.scan(threading.Event(), lambda *_: None)
        self.assertEqual(result['status'], 'error')
        self.assertEqual(result['caveats'], discovery.CAVEATS)

    def test_network_change_flags_partial_result(self):
        cancel = threading.Event()
        cancel.set()
        with patch.object(discovery, 'context', return_value=CONTEXT), \
             patch.object(d, 'powershell', return_value=[]), \
             patch.object(d, 'wifi_snapshot', return_value={'name': 'Wi-Fi', 'ssid': 'Another Wi-Fi'}):
            result = discovery.scan(cancel, lambda *_: None)
        self.assertEqual(result['status'], 'error')
        self.assertIn('changed', result['error'])

    def test_discovery_and_latency_runs_cannot_overlap(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = app.Manager(tmp)
            manager.scan_active = True
            with self.assertRaises(app.BusyError):
                manager.start({'label': 'Overlap test', 'seconds': 15})
            with self.assertRaises(app.BusyError):
                manager.start_discovery()

    def test_embedded_and_saved_report_preserve_caveats(self):
        result = {'id': '1234', 'status': 'complete', 'devices': [], 'caveats': list(discovery.CAVEATS)}
        with tempfile.TemporaryDirectory() as tmp:
            manager = app.Manager(tmp)
            session = {'id': '5678', 'device_discovery': None}
            with patch.object(discovery, 'scan', return_value=result):
                manager.run_discovery(threading.Event(), session)
            self.assertEqual(session['device_discovery']['caveats'], discovery.CAVEATS)
            saved = json.loads(Path(tmp, 'device-latest.json').read_text())
            self.assertEqual(saved['caveats'], discovery.CAVEATS)
            self.assertEqual(app.Manager(tmp).device_scan['caveats'], discovery.CAVEATS)
            result['devices'].append({'ip': '192.168.1.2'})
            self.assertEqual(session['device_discovery']['devices'], [])

    def test_diagnostic_run_saves_its_own_device_snapshot(self):
        report = {'id': '4321', 'status': 'complete', 'devices': [{'ip': '192.168.1.20'}],
                  'caveats': list(discovery.CAVEATS)}
        def fake_scan(cancelled, progress):
            cancelled.set()  # Skip the real baseline; exercise saving the discovered snapshot.
            return report
        with tempfile.TemporaryDirectory() as tmp:
            manager = app.Manager(tmp)
            with patch.object(discovery, 'scan', side_effect=fake_scan), \
                 patch.object(d, 'route_snapshot', return_value={'interface': 'Wi-Fi', 'gateway': '192.168.1.1'}), \
                 patch.object(d, 'wifi_snapshot', return_value={'name': 'Wi-Fi', 'state': 'connected', 'ssid': 'Test Wi-Fi'}):
                run = manager.start({'label': 'Discovery snapshot', 'seconds': 15, 'discover_devices': True})
                for _ in range(200):
                    if manager.active is None:
                        break
                    threading.Event().wait(.01)
                self.assertIsNone(manager.active)
                saved = json.loads(Path(tmp, f"session-{run['id']}.json").read_text())
            self.assertEqual(saved['device_discovery']['devices'], report['devices'])
            self.assertEqual(saved['device_discovery']['caveats'], discovery.CAVEATS)


if __name__ == '__main__':
    unittest.main()
