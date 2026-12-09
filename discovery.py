"""Best-effort discovery on the connected Wi-Fi IPv4 subnet; no port scanning."""
from concurrent.futures import ThreadPoolExecutor, as_completed
import ctypes
from ctypes import wintypes
import ipaddress
import os
import socket
import sys
import time

import diagnostics as d

CAVEATS = [
    "PC discovery can miss isolated or sleeping devices.",
    "PC discovery cannot reliably distinguish Wi-Fi from Ethernet connections.",
    "This is a best-effort IPv4 device list, not a complete router client list. ARP results can come from the Windows cache; cached mappings do not prove a device is currently online.",
]


def subnet_hosts(address, prefix):
    interface = ipaddress.IPv4Interface(f"{address}/{int(prefix)}")
    network = interface.network
    private_ranges = [ipaddress.ip_network(x) for x in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
    if not any(network.subnet_of(block) for block in private_ranges):
        raise ValueError("Device discovery supports private home-network IPv4 subnets only.")
    if network.num_addresses > 1024:
        raise ValueError("This subnet is larger than 1,022 hosts. Automatic discovery is limited to /22 or smaller networks.")
    return str(network), [str(ip) for ip in network.hosts() if ip != interface.ip]


def context():
    wifi = d.wifi_snapshot()
    if wifi.get("state") != "connected" or not wifi.get("name"):
        raise RuntimeError("Connect this PC to Wi-Fi before discovering devices.")
    # Names remain data; all PowerShell queries below are fixed or use validated numeric indices.
    data = d.powershell(
        "$ErrorActionPreference='Stop'; [PSCustomObject]@{"
        "addresses=@(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.AddressState -eq 'Preferred' -and -not $_.SkipAsSource } | Select-Object IPAddress,PrefixLength,InterfaceIndex,InterfaceAlias);"
        "adapters=@(Get-NetAdapter | Select-Object InterfaceIndex,MacAddress);"
        "routes=@(Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0' | Select-Object InterfaceIndex,NextHop)"
        "} | ConvertTo-Json -Depth 4 -Compress")
    addresses = [a for a in data['addresses'] if a['InterfaceAlias'] == wifi['name']]
    valid = []
    for a in addresses:
        try:
            network, hosts = subnet_hosts(a['IPAddress'], a['PrefixLength'])
            valid.append((a, network, hosts))
        except ValueError:
            pass
    if not valid:
        raise RuntimeError("No supported private IPv4 subnet on the connected Wi-Fi adapter. Discovery is limited to /22 or smaller networks.")
    if len(valid) != 1:
        raise RuntimeError("This Wi-Fi adapter has multiple eligible IPv4 addresses. Discovery was not started because the subnet is ambiguous.")
    a, network, hosts = valid[0]
    index = int(a['InterfaceIndex'])
    adapter = next((x for x in data['adapters'] if x['InterfaceIndex'] == index), {})
    gateway = next((x['NextHop'] for x in data['routes'] if x['InterfaceIndex'] == index), None)
    return {"ssid": wifi['ssid'], "interface": wifi['name'], "interface_index": index,
            "source_ip": a['IPAddress'], "network": network, "hosts": hosts,
            "mac": adapter.get('MacAddress'), "gateway": gateway, "pc_name": socket.gethostname()}


def resolve_arp(destination, source):
    if os.name != 'nt':
        raise RuntimeError("Windows is required for ARP discovery.")
    api = ctypes.WinDLL('iphlpapi.dll').SendARP
    api.argtypes = [wintypes.ULONG, wintypes.ULONG, ctypes.c_void_p, ctypes.POINTER(wintypes.ULONG)]
    api.restype = wintypes.DWORD
    buffer = (wintypes.ULONG * 2)()
    length = wintypes.ULONG(8)
    dest = int.from_bytes(socket.inet_aton(destination), sys.byteorder)
    src = int.from_bytes(socket.inet_aton(source), sys.byteorder)
    code = api(dest, src, ctypes.byref(buffer), ctypes.byref(length))
    if code in (50, 87, 1168):
        raise RuntimeError(f"Windows ARP discovery is unavailable (error {code}). The adapter may have changed.")
    if code or length.value != 6:
        return None
    raw = ctypes.string_at(buffer, 6)
    return '-'.join(f'{b:02X}' for b in raw)


def normalize_neighbors(rows, network):
    subnet = ipaddress.ip_network(network)
    found = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        try:
            ip = ipaddress.IPv4Address(row.get('IPAddress', ''))
            mac = row.get('LinkLayerAddress', '').replace(':', '-').upper()
            parts = mac.split('-')
            octets = bytes(int(x, 16) for x in parts)
            if (ip not in subnet or ip in (subnet.network_address, subnet.broadcast_address)
                    or len(octets) != 6 or octets == bytes(6) or octets[0] & 1
                    or str(row.get('State')) in ('0', '1', 'Unreachable', 'Incomplete')):
                continue
            found[str(ip)] = {'ip': str(ip), 'mac': mac, 'name': None,
                              'role': 'Device', 'evidence': 'Neighbor cache only; presence unconfirmed', 'ping_ms': None}
        except (ValueError, TypeError):
            continue
    return found


def scan(cancelled, progress):
    report = {'id': str(time.time_ns()), 'started': d.now(), 'status': 'running',
              'caveats': list(CAVEATS), 'devices': [], 'tested': 0, 'total': 0,
              'method': 'Windows IPv4 ARP resolution and ICMP checks on the connected Wi-Fi subnet. No service ports or external vendor lookups.'}
    try:
        ctx = context()
        report.update({k: v for k, v in ctx.items() if k not in ('hosts', 'mac', 'pc_name')})
        report['total'] = len(ctx['hosts'])
        rows = d.powershell(f"@(Get-NetNeighbor -AddressFamily IPv4 -InterfaceIndex {ctx['interface_index']} | "
                            "Select-Object IPAddress,LinkLayerAddress,@{n='State';e={$_.State.ToString()}}) | ConvertTo-Json -Compress")
        found = normalize_neighbors(rows if isinstance(rows, list) else [rows] if rows else [], ctx['network'])
        found[ctx['source_ip']] = {'ip': ctx['source_ip'], 'mac': ctx['mac'], 'name': ctx['pc_name'],
                                  'role': 'This PC', 'evidence': 'Local adapter', 'ping_ms': None}
        progress('Checking local IPv4 addresses', report)

        def probe(ip):
            if cancelled.is_set():
                return ip, None
            return ip, resolve_arp(ip, ctx['source_ip'])

        with ThreadPoolExecutor(max_workers=24) as pool:
            futures = [pool.submit(probe, ip) for ip in ctx['hosts']]
            for future in as_completed(futures):
                if cancelled.is_set():
                    for pending in futures:
                        pending.cancel()
                    break
                ip, mac = future.result()
                report['tested'] += 1
                if mac:
                    found[ip] = {'ip': ip, 'mac': mac, 'name': None, 'role': 'Device',
                                 'evidence': 'ARP address resolved; may use cache', 'ping_ms': None}
                report['devices'] = sorted(found.values(), key=lambda x: ipaddress.ip_address(x['ip']))
                progress(f"Checked {report['tested']} / {report['total']} addresses", report)
        if not cancelled.is_set():
            progress('Checking which discovered addresses answer ping', report)
            with ThreadPoolExecutor(max_workers=8) as pool:
                futures = {pool.submit(d.ping, ip): ip for ip in found if ip != ctx['source_ip']}
                for future in as_completed(futures):
                    ip, rtt = futures[future], future.result()
                    if rtt is not None:
                        found[ip].update(evidence='Ping reply during this scan', ping_ms=rtt)
        # Mark gateway and randomized MACs without guessing vendor, identity or connection type.
        for device in found.values():
            if device['ip'] == ctx['gateway']:
                device['role'] = 'Router / gateway'
            try:
                device['locally_administered_mac'] = bool(int(device['mac'].split('-')[0], 16) & 2)
            except (ValueError, AttributeError):
                device['locally_administered_mac'] = None
            device['connection_type'] = 'Unknown (Wi-Fi or Ethernet)'
        report['devices'] = sorted(found.values(), key=lambda x: ipaddress.ip_address(x['ip']))
        report['status'] = 'cancelled' if cancelled.is_set() else 'complete'
        final_wifi = d.wifi_snapshot()
        if final_wifi.get('name') != ctx['interface'] or final_wifi.get('ssid') != ctx['ssid']:
            report['status'] = 'error'
            report['error'] = 'The Wi-Fi connection changed during discovery. Results may combine different networks; rescan.'
    except Exception as exc:
        report.update(status='error', error=str(exc))
    report['ended'] = d.now()
    progress('Device discovery ' + report['status'], report)
    return report
