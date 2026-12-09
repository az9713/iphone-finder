"""Read-only Windows measurements and conservative interpretation. Standard library only."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import math
import os
import re
import statistics
import subprocess
import time
import urllib.request


def now():
    return datetime.now(timezone.utc).isoformat()


def command(args, timeout=15):
    result = subprocess.run(args, capture_output=True, text=True, errors="replace",
                            timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return result.returncode, result.stdout.strip(), result.stderr.strip()


def powershell(script, timeout=20):
    code, out, err = command(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], timeout)
    if code:
        raise RuntimeError(err or out or "Windows did not return this measurement.")
    return json.loads(out) if out else None


def parse_wifi(text):
    """Parse English netsh output without confusing SSID with BSSID."""
    interfaces, fields = [], {}
    for line in text.splitlines():
        match = re.match(r"^\s+([^:]+?)\s*:\s*(.*?)\s*$", line)
        if not match:
            continue
        key, value = match.groups()
        if key == "Name" and fields:
            interfaces.append(fields)
            fields = {}
        fields[key] = value
    if fields:
        interfaces.append(fields)
    connected = next((x for x in interfaces if x.get("State") == "connected"), None)
    selected = connected or next((x for x in interfaces if "Name" in x), {})

    def numeric(key):
        match = re.search(r"-?\d+(?:\.\d+)?", selected.get(key, ""))
        return float(match.group()) if match else None

    error = None
    if not selected:
        error = "Wi-Fi readings unavailable. Check the adapter, WLAN service, and Windows location permission. English Windows output is currently required."
    return {"name": selected.get("Name"), "adapter": selected.get("Description"),
            "state": selected.get("State", "unavailable"), "ssid": selected.get("SSID"),
            "band": selected.get("Band"), "channel": numeric("Channel"),
            "radio": selected.get("Radio type"), "signal_percent": numeric("Signal"),
            "rssi_dbm": numeric("Rssi"), "rx_mbps": numeric("Receive rate (Mbps)"),
            "tx_mbps": numeric("Transmit rate (Mbps)"), "error": error}


def wifi_snapshot():
    try:
        _, out, err = command(["netsh", "wlan", "show", "interfaces"], 10)
        result = parse_wifi(out)
        if not out and err:
            result["error"] = err[:300]
        result["at"] = now()
        return result
    except Exception as exc:
        return {"state": "unavailable", "error": str(exc), "at": now()}


def route_snapshot():
    try:
        route = powershell("Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0' "
                           "| Where-Object { $_.NextHop -ne '0.0.0.0' } "
                           "| Sort-Object @{Expression={$_.RouteMetric + $_.InterfaceMetric}} "
                           "| Select-Object -First 1 InterfaceAlias,NextHop,InterfaceIndex | ConvertTo-Json -Compress")
        return {"interface": route.get("InterfaceAlias"), "gateway": route.get("NextHop")} if route else {"error": "No IPv4 default route found."}
    except Exception as exc:
        return {"error": str(exc)}


def ping(host):
    """ICMP response RTT; <1 ms is represented by 0.5 ms, never by zero."""
    try:
        _, out, _ = command(["ping", "-4", "-n", "1", "-w", "900", host], 3)
        match = re.search(r"time([=<])\s*(\d+)\s*ms", out, re.I)
        # Unreachable replies can have exit code zero; only timed echo replies count.
        return (0.5 if match[1] == "<" else float(match[2])) if match else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def summarize(values):
    good = [v for v in values if isinstance(v, (int, float)) and math.isfinite(v)]
    return {"sent": len(values), "received": len(good),
            "loss_percent": round(100 * (len(values) - len(good)) / len(values), 1) if values else None,
            "median_ms": round(statistics.median(good), 2) if good else None,
            "p95_ms": sorted(good)[max(0, math.ceil(len(good) * .95) - 1)] if good else None,
            "jitter_ms": round(statistics.mean([abs(b - a) for a, b in zip(values, values[1:])
                                               if a is not None and b is not None]), 2)
            if any(a is not None and b is not None for a, b in zip(values, values[1:])) else None}


def session_summary(session):
    samples = session.get("samples", [])
    result = {}
    for name in session.get("targets", {}):
        result[name] = {phase: summarize([s.get(name) for s in samples if s["phase"] == phase])
                        for phase in ("baseline", "download", "upload")}
    return result


def findings(session):
    """Heuristics suggest the next discriminating experiment, never an automatic fix."""
    result = []

    def add(level, title, evidence, action):
        result.append({"level": level, "title": title, "evidence": evidence, "action": action})

    summary = session_summary(session)
    gateway = summary.get("gateway", {}).get("baseline", {})
    internet = [summary.get(k, {}).get("baseline", {}) for k in ("cloudflare", "google")]
    good_internet = [s for s in internet if s.get("received", 0) >= 5]
    wifi = session.get("wifi_end") or session.get("wifi_start", {})
    route = session.get("route", {})
    route_end = session.get("route_end", route)
    active_wifi = wifi.get("name") == route.get("interface") and wifi.get("state") == "connected"
    connection_changed = (route_end.get("interface"), route_end.get("gateway")) != (route.get("interface"), route.get("gateway"))
    start_wifi = session.get("wifi_start", {})
    connection_changed |= start_wifi.get("ssid") != wifi.get("ssid")
    if connection_changed:
        add("notice", "The connection changed during this run", "The network name or default route differs between the start and end.",
            "Repeat while connected to one network; these results may combine different paths.")
    if not active_wifi:
        add("notice", "This run may not be using Wi-Fi", f"Default route: {route.get('interface', 'unavailable')}; Wi-Fi interface: {wifi.get('name', 'unavailable')}.",
            "Check VPN and Ethernet routing before attributing internet results to the wireless link.")
    if active_wifi and wifi.get("rssi_dbm") is not None and wifi["rssi_dbm"] < -70:
        add("warning", "Weak wireless signal is a candidate", f"Latest signal: {wifi['rssi_dbm']:g} dBm.",
            "Repeat closer to the router, at the same time and with the same test settings. Compare router latency and transfer rates.")
    if gateway.get("sent", 0) >= 5:
        if gateway.get("received", 0) == 0:
            add("notice", "The router did not answer ICMP", f"No timed replies in {gateway['sent']} attempts.",
                "The router may block ping. This is not proof of Wi-Fi loss; compare application performance or test another local device.")
        elif gateway.get("loss_percent", 0) > 5 or (gateway.get("p95_ms") or 0) > 20:
            add("warning", "Local path deserves a closer look", f"Router: {gateway['loss_percent']}% unanswered probes; p95 {gateway['p95_ms']} ms.",
                "Compare an Ethernet run and a run near the router. Router ICMP deprioritization can also cause these readings.")
    if len(good_internet) == 2 and all(s["loss_percent"] > 5 for s in good_internet):
        add("warning", "Both internet targets missed replies", "; ".join(f"{name}: {summary[name]['baseline']['loss_percent']}%" for name in ("cloudflare", "google")),
            "Repeat over Ethernet. Loss on both paths strengthens the case for a connection problem, but ICMP filtering remains possible.")
    elif any(s.get("sent", 0) >= 5 and s.get("received", 0) == 0 for s in internet):
        add("notice", "An internet target did not answer ICMP", "At least one external target returned no timed echo replies.",
            "Check web connectivity before concluding the internet is down; ICMP may be blocked.")
    elif any(s.get("loss_percent", 0) for s in internet):
        evidence = "; ".join(f"{target}: {summary.get(target, {}).get('baseline', {}).get('loss_percent')}% unanswered"
                             for target in ("cloudflare", "google") if summary.get(target, {}).get("baseline", {}).get("sent"))
        add("notice", "Some internet probes went unanswered", evidence + ". Router replies should be compared separately.",
            "Repeat at another time and over Ethernet. A target, its network path, or ICMP handling can cause missing replies; this does not isolate a Wi-Fi fault.")
    if 0 < (gateway.get("loss_percent") or 0) <= 5 and gateway.get("received", 0):
        add("notice", "A few router probes went unanswered", f"Router: {gateway['received']} / {gateway['sent']} replies.",
            "Repeat the same run. A small number of unanswered probes is inconclusive; compare an Ethernet run if it repeats.")
    for phase in ("download", "upload"):
        base = summary.get("cloudflare", {}).get("baseline", {})
        loaded = summary.get("cloudflare", {}).get(phase, {})
        if base.get("received", 0) >= 5 and loaded.get("received", 0) >= 3:
            delta = loaded["median_ms"] - base["median_ms"]
            if delta > 30:
                add("warning", f"Latency rose during {phase}", f"Median increased by {delta:.1f} ms during a single transfer ({loaded['received']} replies).",
                    "Repeat with the larger transfer budget and over Ethernet. A repeatable rise can suggest queueing; this short test does not establish bufferbloat.")
    if session.get("bandwidth"):
        for direction, transfer in session["bandwidth"].items():
            if transfer.get("error"):
                add("notice", f"{direction.capitalize()} measurement unavailable", transfer["error"],
                    "The measurement service may be unreachable or require authorization. Retry later; no speed is inferred from a failed transfer.")
    if not result and gateway.get("received", 0) >= 5 and len(good_internet) == 2:
        add("ok", "No clear fault in this short sample", f"Router median {gateway['median_ms']} ms; both internet targets returned at least five replies.",
            "Test during the slowdown and in the affected room. A clean short run cannot rule out intermittent problems.")
    if not result:
        add("notice", "More measurements are needed", "There are not enough replies for a useful interpretation.",
            "Run a 30-second baseline. Missing measurements remain unknown rather than being scored as healthy.")
    return result


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RuntimeError("Measurement endpoint redirected; transfer stopped.")


def transfer(direction, size, cancelled, progress):
    """Bounded single-stream HTTPS measurement. Includes connection/TLS setup time."""
    url = f"https://speed.cloudflare.com/__{'down' if direction == 'download' else 'up'}?bytes={size}"
    payload = os.urandom(size) if direction == "upload" else None
    req = urllib.request.Request(url, data=payload, headers={"User-Agent": "WiFi-Diagnostics/1.0",
                                 "Content-Type": "application/octet-stream", "Cache-Control": "no-store"})
    started = time.perf_counter()
    total = 0
    if cancelled.is_set():
        return {"error": "Cancelled before transfer."}
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=12) as response:
            if response.status != 200:
                raise RuntimeError(f"Measurement service returned HTTP {response.status}.")
            if direction == "download":
                while total < size and not cancelled.is_set():
                    block = response.read(min(65536, size - total))
                    if not block:
                        break
                    total += len(block)
                    progress(total, size)
                    if time.perf_counter() - started > 30:
                        raise TimeoutError("Download exceeded the 30-second limit.")
            else:
                response.read(1024)
                total = size
        elapsed = time.perf_counter() - started
        if cancelled.is_set():
            return {"error": "Cancelled; a transfer already in progress may have consumed data.", "bytes": total}
        if total != size:
            return {"error": "Incomplete response; speed was not calculated.", "bytes": total}
        return {"bytes": total, "seconds": round(elapsed, 3), "mbps": round(total * 8 / elapsed / 1e6, 2),
                "method": "Single HTTPS transfer including setup; not a line-capacity estimate."}
    except Exception as exc:
        return {"error": str(exc), "bytes": total}


def inventory():
    result = {"at": now()}
    with ThreadPoolExecutor(max_workers=2) as pool:
        drivers = pool.submit(command, ["netsh", "wlan", "show", "drivers"])
        events = pool.submit(powershell,
            "$ErrorActionPreference='Stop'; @(Get-WinEvent -FilterHashtable @{LogName='Microsoft-Windows-WLAN-AutoConfig/Operational';"
            "StartTime=(Get-Date).AddDays(-3);Id=8001,8002,8003} -MaxEvents 25 | "
            "Select-Object @{n='at';e={$_.TimeCreated.ToString('o')}},Id,Message) | ConvertTo-Json -Depth 3 -Compress")
        try:
            code, out, err = drivers.result()
            result["drivers"] = out if not code else err or out
        except Exception as exc:
            result["drivers"] = str(exc)
        try:
            result["events"] = events.result() or []
        except Exception as exc:
            result["events"] = []
            result["events_note"] = "No readable recent events: " + str(exc)[:400]
    return result
