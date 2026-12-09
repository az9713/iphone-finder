# iPhone Finder

An experimental Windows app for looking for a misplaced iPhone using Bluetooth signal comparisons across three rooms. Each room check measures all matching signals together and shows their received strengths under the corresponding room headings.

**[Interactive GitHub Pages demo](https://az9713.github.io/iphone-finder/)** · **[Download source ZIP](https://github.com/az9713/iphone-finder/archive/refs/heads/main.zip)**

**[How it works: interactive technology guide and code map](https://az9713.github.io/iphone-finder/how-it-works.html)** — radio reception, the Windows/Bleak/Python/browser stack, sampling and comparison rules, privacy boundaries, and direct links to the implementing code.

The public website is a clearly labelled simulation using synthetic data. **Live Bluetooth scanning runs in the local Windows app**, not on GitHub Pages. It does not require the missing phone to scan a QR code, install an app, or sign in to Apple.

## Install and launch on Windows

Requirements: Windows 11 build 22000 or newer (the [official support baseline for pinned Bleak 3.1](https://bleak.readthedocs.io/en/stable/backends/index.html)), Python 3.10 or newer, and a working Bluetooth LE adapter. Windows 10 Bluetooth support has not been validated. Python must be available as `python` in a terminal. No paid API or API key is required.

1. Download and unzip the source, or clone it:

   ```powershell
   git clone https://github.com/az9713/iphone-finder.git
   cd iphone-finder
   ```

2. Double-click **Setup Bluetooth Finder.cmd**. It creates a project-local `.venv` and installs the pinned Bluetooth dependencies.
3. Double-click **Start Simple iPhone Finder.cmd**.
4. Open **http://127.0.0.1:8765/simple** if the browser does not open automatically. Keep the launcher console open.

Equivalent terminal commands:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-finder.txt
.venv\Scripts\python.exe app.py --simple --open
```

The optional advanced dashboard is at **http://127.0.0.1:8765/**, or use **Start Wi-Fi Diagnostics.cmd**. Its core Wi-Fi diagnostics use Python's standard library; Bluetooth search requires the optional dependencies above.

## Search your three rooms

1. Click **Search with this laptop**.
2. Carry the laptop into Room 1, click **Check Room 1**, and hold still for **20 seconds**.
3. Repeat in Rooms 2 and 3, keeping the laptop facing roughly the same way.
4. Read each signal's row. Its latest measured dBm value appears directly under each room. No signal selection is needed.
5. For a repeat check, revisit all three rooms and press their buttons again. The app distinguishes a first comparison, a repeated strongest room, changed winners, similar readings and insufficient data.

For the **same signal**, **−45 dBm is stronger than −68 dBm**. A number closer to zero means a stronger received signal. It does not provide metres, direction or proof of a phone's location. “Signal 1” is just a label.

All matching Apple-associated or iPhone-named advertisements heard during a room check are included, even faint signals or signals first heard during the check. Four result rows are shown initially; **Show all** reveals every retained signal. A signal needs usable latest readings from all three rooms before the app names a strongest room.

Room checks survive a page refresh or Stop within the same running server. A new search or server restart clears them. Up to three completed checks per room stay in memory. Stopping mid-check saves no partial visit.

See [the detailed finder guide](SIMPLE-FINDER.md) and [advanced Wi-Fi diagnostics](WIFI-DIAGNOSTICS.md).

## Practical limits

- An anonymous Apple-associated signal may belong to a watch, earbuds, another Apple device or a neighbor. Company IDs and broadcast names do not establish ownership.
- A phone may not emit a detectable or recognizable advertisement. Addresses can change; different addresses remain separate rather than being guessed to be one phone.
- Walls, reflections, body position, antenna orientation and transmit power affect received strength. This is an experimental search clue; reliable phone identification and physical room accuracy have not been established.
- A 2,000-square-foot home is not a radio boundary. Outside signals may appear.
- The app cannot ring a phone itself. Its optional Apple Find Devices link opens Apple's own service; credentials are never entered into this app.

**PC discovery can miss isolated or sleeping devices. PC discovery cannot reliably distinguish Wi-Fi from Ethernet connections.** These caveats are repeated in device-related views and exports.

## Privacy and security

The local server binds to `127.0.0.1`, validates Host and Origin, and uses a per-process token for modifying requests. It has no analytics, remote fonts or external JavaScript. Bluetooth scanning receives advertisements without pairing or connecting. Raw manufacturer payloads are not retained.

Bluetooth observations and room comparisons stay in server memory. Advanced Wi-Fi reports are saved locally under `data/` and may include network names, addresses, device names, timestamps and labels. Review an exported report before sharing it. Optional internet diagnostics contact public measurement services; see [the advanced guide](WIFI-DIAGNOSTICS.md).

Local runtime reports, development notes, virtual environments, logs, credentials and secret-file formats are excluded by `.gitignore`. Published examples and demo data are synthetic. Commits use a GitHub noreply address.

The Pages demo uses local scripts and synthetic data only. It never requests Bluetooth, camera, location, Apple credentials, or a connection to the laptop's local app. GitHub's hosting infrastructure has its own [privacy practices](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages#data-collection).

## Development and verification

Python tests and optional JavaScript tests (Node.js 18+):

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
node tests/simple_model.test.js
node tests/survey_model.test.js
node tests/startup_transport.test.js
node tests/pages_demo.test.js
node --check static/simple.js
python scripts/build_pages.py
python scripts/audit_publication.py
```

Tests cover sampling windows, missing data, concurrent checks, room-history retention, independent signals, repeat comparisons, scanner lifecycle, request recovery, discovery boundaries and the static demo. Real-radio browser checks have exercised the workflow at one stationary laptop position. Those are interface and reception tests, not verified physical room-location accuracy.

Project layout:

| Path | Purpose |
|---|---|
| `app.py` | Protected local HTTP server |
| `finder.py` | Bluetooth reception and room sampling |
| `diagnostics.py`, `discovery.py` | Advanced Wi-Fi tests and local device discovery |
| `static/simple.*`, `static/simple_model.js` | Simple three-room interface and comparisons |
| `static/index.html`, `app.js`, `finder.js`, `style.css` | Original advanced interface (all under `static/`) |
| `tests/` | Python, model, transport and browser integration checks |
| `scripts/build_pages.py`, `scripts/pages-demo.js` | Reproducible static demo builder and synthetic adapter |
| `scripts/audit_publication.py` | Checks staged source and optional Git history for common leaks |
| `docs/` | Generated GitHub Pages site |

## GitHub Pages

The site publishes **`main` → `/docs`**. After changing the simple UI or demo adapter, rebuild and commit `docs/`:

```powershell
python scripts/build_pages.py
```

GitHub Pages serves static files and cannot run the Python/Windows Bluetooth backend. The demo reuses the app's UI and comparison model with a separate synthetic-data adapter. The live server's access restrictions are not relaxed for the public website.

## References

- [Bleak Windows backend](https://bleak.readthedocs.io/en/stable/backends/windows.html)
- [Apple Play Sound](https://support.apple.com/guide/icloud/mmfc0f19b5/icloud)
- [GitHub Pages overview](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages)

