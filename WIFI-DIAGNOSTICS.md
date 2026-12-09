# Advanced Wi-Fi diagnostics

A local Windows dashboard for diagnosing connection problems and comparing changes. Python 3.10+; no packages, API keys, administrator account or build tools needed for the core app.

## Start

Double-click **Start Wi-Fi Diagnostics.cmd**, or run:

```powershell
cd iphone-finder
python app.py --open
```

The app opens at http://127.0.0.1:8765. Keep the launcher console open. Close it or press Ctrl+C to stop the server. If it is already running, launching again opens the existing app. To use another port: `python app.py --open --port 8766`.

For the **separate, simpler iPhone finder**, open http://127.0.0.1:8765/simple or use **Start Simple iPhone Finder.cmd**. Check each room once for 20 seconds: every matching signal is measured together, with saved comparisons and dBm readings under each room. No signal selection is needed. Repeating all three checks tests whether the same room is strongest again. The original dashboard is preserved. See [SIMPLE-FINDER.md](SIMPLE-FINDER.md) for its limitations and verification.

## Use

1. Label the location or experiment: “Desk baseline”, “Near router”, “Ethernet comparison”.
2. Run a 30-second baseline with transfers off. Close unrelated heavy traffic if you want a controlled measurement.
3. Optionally select a 25 MB or 125 MB transfer payload budget. Downloads/uploads go to Cloudflare, whose public endpoint availability may change. An unavailable endpoint yields an error, never an invented speed. Protocol overhead is additional.
4. Read the evidence and suggested next experiment. Change one variable yourself, then repeat with the same duration and budget.
5. Choose before/after runs. Repeat the pair several times before judging a change.

## Devices found

Use **Devices found → Discover devices** for a standalone list. The default **Discover local devices before this test** checkbox also creates a fresh device snapshot before each diagnostic baseline and includes it in that run's JSON report. Discovery traffic finishes before latency measurements start. Uncheck it to skip discovery; that report explicitly says no device snapshot was collected.

Every device view and JSON export repeats these caveats:

- **PC discovery can miss isolated or sleeping devices.**
- **PC discovery cannot reliably distinguish Wi-Fi from Ethernet connections.**
- The list covers private IPv4 on the connected Wi-Fi subnet, not every router client. Windows ARP cache entries may be stale and do not establish current presence.

Rows include IP, MAC, this PC's name when known, gateway/PC role, detection evidence and a ping time when a reply is received. Other names remain unknown rather than guessed. Counts refer to **addresses**, including this PC and the gateway: multiple IPs may belong to one device, and proxy ARP can obscure device identity. Locally administered MACs are flagged as possibly randomized, with no vendor guess.

The app uses Windows `SendARP` with the Wi-Fi source IP, reads that interface's neighbor cache, and pings addresses it found. It never scans service ports, asks for router credentials, or sends MACs to external vendor services. Discovery is limited to a single unambiguous private IPv4 subnet of /22 or smaller (at most 1,022 hosts); it does not scan IPv6, guest networks, other interfaces, or remote subnets. The current subnet is shown explicitly. A standalone discovery and a latency test cannot run simultaneously. Stopping may wait briefly for Windows ARP calls already in progress.

Reports persist under `data/device-*.json`; the latest list is restored on restart. Older runs retain their own snapshots. A list from a different SSID is visibly marked; rescanning is required to refresh it. JSON contains the caveats alongside the data. Reference: [Microsoft SendARP](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/nf-iphlpapi-sendarp).

The app never logs in to your router or changes DNS, drivers, channels, adapter settings or credentials. No Wi-Fi passwords are collected.

## Find a misplaced phone or tablet

The **Find a phone** section now offers an **experimental Bluetooth signal finder**. It is not Wi-Fi positioning and does not locate arbitrary devices from their IP addresses.

Optional dependency: Bleak 3.1.0 and Python/WinRT packages, installed in the project-local `.venv`. Run **Setup Bluetooth Finder.cmd** if needed, then reopen **Start Wi-Fi Diagnostics.cmd** (which uses `.venv` when present). Core Wi-Fi diagnostics still run with ordinary Python without these packages.

1. First consider the phone account's **Play sound** feature: the app links to Apple Find Devices and Google Find Hub. You sign in directly to the official service; this app receives no account credentials or account-location data.
2. Start Bluetooth search. Select a recognizable advertiser. An anonymous signal is **not an identified phone**. A Wi-Fi MAC is not automatically matched to a Bluetooth address.
3. Stand still for 5–6 seconds. Label your current spot and click **Measure this spot**. The app records the median of recent samples and uses it as a reference.
4. Walk a little and pause again. A sustained stronger/weaker signal is a possible warmer/colder clue. Record several spots, such as room doorways; the strongest measured spot is highlighted. Its label describes where you measured, not an inferred phone location.

The scanner requests BLE scan responses (which can include names), but does not connect, pair, ring, identify ownership or inspect device services. Bluetooth must already be enabled. Search stops after ten minutes or on Stop. Measurements stay in memory and are cleared on a new search; there is no background tracking or persistent Bluetooth log. Changing the selected signal clears the reference and measured spots.

The median uses at most one latest RSSI sample per second over the last six seconds. At least three observed seconds are required for comparisons and marking a spot. Differences of 4 dB or more are labelled stronger/weaker; this is a heuristic, **not an accuracy guarantee**. No recently received readings means no guidance; stopped searches are explicitly historical. The graph retains up to two minutes and does not draw across gaps longer than five seconds. Up to 256 advertiser records are retained in memory.

Phones/tablets may not advertise, may have anonymous names, or may rotate addresses. Walls, reflections, body and antenna orientation, transmit power and interference can affect RSSI. No metres, direction, room, or identity is inferred. The tool cannot find every powered-on phone, and successful reception does not demonstrate that a lost phone has been found. Wi-Fi tests/discovery and Bluetooth search are kept mutually exclusive to avoid contaminating measurements.

References: [Bleak Windows scanner](https://bleak.readthedocs.io/en/stable/backends/windows.html), [Apple Play Sound](https://support.apple.com/guide/icloud/mmfc0f19b5/icloud), [Google Find Hub](https://support.google.com/accounts/answer/6160491).

## What measurements mean

- Wi-Fi signal, band, channel, and negotiated link rates come from `netsh wlan show interfaces`. These are not internet speed. The current parser supports English output. Missing permission/service/adapter data is shown as unavailable. Windows may require location access for connection details.
- The selected default IPv4 route is the lowest combined route/interface metric. VPN or Ethernet routing can mean internet probes do not traverse Wi-Fi. Starting/ending route and SSID differences are flagged; a transient switch between these observations may still be missed.
- ICMP echo is sent to the default gateway, Cloudflare (1.1.1.1), and Google (8.8.8.8), approximately once per second at baseline. Probes have a 900 ms reply timeout. Unreachable replies count as unanswered. ICMP filtering/deprioritization can resemble loss; unanswered probes do not alone establish connection loss. Windows `<1 ms` replies use 0.5 ms in calculations.
- Median and nearest-rank p95 use successful replies. Jitter is the mean absolute difference between **adjacent successful probes**; it does not bridge gaps. Loss is unanswered/sent. Short sample statistics are noisy.
- Transfer rates are a **single HTTPS transfer per direction**, including DNS/TCP/TLS/request time; they can substantially underestimate high-speed capacity. They are not an Ookla equivalent or an ISP speed certification. Cloudflare sees your public IP. Upload payload is randomly generated, not your files.
- Pings continue during transfers. Short transfers may yield too few samples. A repeatable loaded-latency increase suggests further investigation; this app does not definitively diagnose bufferbloat.
- Driver information and up to 25 recent connect/failure/disconnect events (IDs 8001–8003, last three days) are loaded only on request. The events may be inaccessible or absent. The app does not guess why if Windows provides no result.
- Stopping a run preserves partial measurements. An upload already underway may finish before cancellation; requests have timeouts. A force-close mid-run is restored as “interrupted” next launch. Recent samples since the last save can be lost on a force-close.

## Privacy and storage

The server listens only on 127.0.0.1, checks request Host, and requires an origin and per-process token for starting/stopping tests. The dashboard uses no CDN, analytics, remote fonts, or external scripts. It is a local desktop utility, not a server to publish on the internet.

Runs are JSON files under `data/` beside the app, including SSID, adapter, route/gateway, labels, timestamps and measurements. The app does not upload reports. Exported JSON contains these details: inspect before sharing. Delete individual `session-*.json` files while the app is stopped to remove history. This folder uses normal Windows filesystem permissions; it is not encrypted by the app.

## Validation

```powershell
python -m unittest discover -s tests -v
node --check static/app.js
node --check static/finder.js
```

## References

- [Microsoft Wi-Fi troubleshooting](https://learn.microsoft.com/en-us/troubleshoot/windows-client/networking/wireless-network-connectivity-issues-troubleshooting)
- [Windows Wi-Fi location permissions](https://learn.microsoft.com/en-us/windows/win32/nativewifi/wi-fi-access-location-changes)
- [Cloudflare speed-test engine](https://github.com/cloudflare/speedtest)
- [Cloudflare measurement endpoints](https://developers.cloudflare.com/network-quality/reference/measurement-endpoints/)

Cloudflare’s newer Network Quality documentation specifies tokens for its measurement API. The public speed-test endpoints accepted small unauthenticated GET/POST probes during development on December 8, 2026. No authentication workaround is included: authorization or endpoint errors are reported to the user.
