"""Loopback-only Wi-Fi diagnostics server. Run: python app.py --open"""
from __future__ import annotations

import argparse
import copy
from concurrent.futures import ThreadPoolExecutor
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import threading
import time
import urllib.parse
import webbrowser

import diagnostics as d
import discovery
import finder

ROOT = Path(__file__).resolve().parent


class BusyError(Exception):
    pass


class Manager:
    def __init__(self, data_dir):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.cancel = threading.Event()
        self.active = None
        self.sessions = []
        self.latest = None
        self.details = None
        self.notice = None
        self.device_scan = None
        self.scan_active = False
        self.scan_cancel = None
        self.finder = finder.BluetoothFinder()
        self.snapshot_lock = threading.Lock()
        self.details_lock = threading.Lock()
        self.persist_lock = threading.Lock()
        self.load()
        device_path = self.data_dir / 'device-latest.json'
        if device_path.exists():
            try:
                self.device_scan = json.loads(device_path.read_text(encoding='utf-8'))
                self.device_scan['caveats'] = list(discovery.CAVEATS)
            except (ValueError, OSError, TypeError):
                self.device_scan = None
                self.notice = 'The latest device report could not be read. Run a new discovery.'

    def load(self):
        for path in sorted(self.data_dir.glob("session-*.json"), reverse=True):
            try:
                item = json.loads(path.read_text(encoding="utf-8"))
                if item.get("status") == "running":
                    item["status"] = "interrupted"
                    item["stage"] = "App closed before this run finished."
                if "samples" in item:
                    item["summary"] = d.session_summary(item)
                    item["findings"] = d.findings(item)
                    item.setdefault('device_discovery', {'status': 'not_run', 'devices': []})
                    item['device_discovery']['caveats'] = list(discovery.CAVEATS)
                self.sessions.append(item)
            except (ValueError, OSError):
                self.notice = "An unreadable history file was skipped. Other runs are still available."

    def persist(self, session):
        with self.persist_lock:
            with self.lock:
                snapshot = copy.deepcopy(session)
            path = self.data_dir / f"session-{snapshot['id']}.json"
            temp = path.with_suffix(".tmp")
            try:
                temp.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")
                temp.replace(path)
            except OSError as exc:
                with self.lock:
                    self.notice = f"Could not save this run: {exc}"

    def status(self, force=False):
        with self.snapshot_lock:
            if force or not self.latest or time.monotonic() - self.latest["cached_at"] > 12:
                self.latest = {"wifi": d.wifi_snapshot(), "route": d.route_snapshot(), "cached_at": time.monotonic()}
            snapshot = copy.deepcopy(self.latest)
        with self.lock:
            return {"snapshot": snapshot, "active_id": self.active["id"] if self.active else None,
                    "sessions": copy.deepcopy(self.sessions), "notice": self.notice,
                    "device_scan": copy.deepcopy(self.device_scan), "scan_active": self.scan_active,
                    "discovery_caveats": list(discovery.CAVEATS), "finder_running": self.finder.running}

    def start_finder(self):
        with self.lock:
            if self.active or self.scan_active:
                raise BusyError('Wait for the Wi-Fi test or device discovery to finish before searching with Bluetooth.')
            return self.finder.start()

    def run_discovery(self, cancelled, session=None):
        def progress(stage, report):
            with self.lock:
                self.device_scan = copy.deepcopy(report)
                self.device_scan['stage'] = stage
                if session is not None:
                    session['stage'] = stage
        try:
            report = discovery.scan(cancelled, progress)
            with self.lock:
                self.device_scan = copy.deepcopy(report)
                if session is not None:
                    session['device_discovery'] = copy.deepcopy(report)
            serialized = json.dumps(report, indent=2, ensure_ascii=False)
            for filename in (f"device-{report['id']}.json", 'device-latest.json'):
                path = self.data_dir / filename
                temp = path.with_suffix('.tmp')
                temp.write_text(serialized, encoding='utf-8')
                temp.replace(path)
            return report
        except Exception as exc:
            with self.lock:
                self.notice = f'Device report could not be saved: {exc}'
                if self.device_scan and self.device_scan.get('status') == 'running':
                    self.device_scan.update(status='error', error=str(exc))
            return copy.deepcopy(self.device_scan)
        finally:
            with self.lock:
                self.scan_active = False
                self.scan_cancel = None

    def start_discovery(self):
        with self.lock:
            if self.finder.running:
                raise BusyError('Stop the Bluetooth search before running Wi-Fi discovery.')
            if self.active or self.scan_active:
                raise BusyError('Wait for the current test or discovery to finish first.')
            self.scan_active = True
            self.scan_cancel = threading.Event()
            self.device_scan = {'status': 'running', 'stage': 'Reading the connected Wi-Fi subnet…',
                                'devices': [], 'caveats': list(discovery.CAVEATS)}
            threading.Thread(target=self.run_discovery, args=(self.scan_cancel,), daemon=True).start()
            return copy.deepcopy(self.device_scan)

    def stop_discovery(self):
        with self.lock:
            if self.scan_cancel:
                self.scan_cancel.set()

    def get_inventory(self):
        with self.details_lock:
            if self.details is None:
                self.details = d.inventory()
            return self.details

    def start(self, options):
        label = options.get("label", "Desk")
        if not isinstance(label, str) or not label.strip() or len(label) > 100:
            raise ValueError("Enter a location or experiment label of 1–100 characters.")
        seconds = options.get("seconds", 30)
        if type(seconds) is not int or seconds not in (15, 30, 60):
            raise ValueError("Duration must be 15, 30 or 60 seconds.")
        budget = options.get("budget", "none")
        if budget not in ("none", "quick", "extended"):
            raise ValueError("Unknown transfer budget.")
        include_devices = options.get('discover_devices', False)
        if type(include_devices) is not bool:
            raise ValueError('Device discovery must be on or off.')
        with self.lock:
            if self.finder.running:
                raise BusyError('Stop the Bluetooth search before running Wi-Fi measurements.')
            if self.active or self.scan_active:
                raise BusyError("A test is already running. Stop it before starting another.")
            self.cancel = threading.Event()
            session = {"id": str(time.time_ns()), "started": d.now(), "label": label.strip(),
                       "seconds": seconds, "budget": budget, "status": "running", "stage": "Reading the current connection…",
                       "progress": 0, "samples": [], "wifi_samples": [], "targets": {}, "bandwidth": {},
                       "discover_devices": include_devices,
                       "device_discovery": {'status': 'not_run', 'devices': [], 'caveats': list(discovery.CAVEATS)}}
            if include_devices:
                self.scan_active = True
                self.scan_cancel = self.cancel
            self.active = session
            self.sessions.insert(0, session)
            threading.Thread(target=self.run, args=(session, self.cancel), daemon=True).start()
            return copy.deepcopy(session)

    def stop(self):
        with self.lock:
            if self.active:
                self.cancel.set()
                self.active["stage"] = "Stopping… an in-flight network request may take up to 30 seconds."

    def run(self, session, cancelled):
        try:
            route, wifi = d.route_snapshot(), d.wifi_snapshot()
            targets = {"cloudflare": "1.1.1.1", "google": "8.8.8.8"}
            if route.get("gateway"):
                targets = {"gateway": route["gateway"], **targets}
            with self.lock:
                session.update(route=route, wifi_start=wifi, targets=targets)
            self.persist(session)
            if session.get('discover_devices') and not cancelled.is_set():
                self.run_discovery(cancelled, session)
                self.persist(session)
                # Keep ARP discovery traffic out of the latency baseline.
                cancelled.wait(2)

            def sample(phase, pool):
                futures = {key: pool.submit(d.ping, host) for key, host in targets.items()}
                row = {"at": d.now(), "phase": phase}
                row.update({key: f.result() for key, f in futures.items()})
                with self.lock:
                    session["samples"].append(row)

            with ThreadPoolExecutor(max_workers=5) as pool:
                started = time.monotonic()
                last_wifi = 0
                while time.monotonic() - started < session["seconds"] and not cancelled.is_set():
                    tick = time.monotonic()
                    with self.lock:
                        session["stage"] = "Measuring baseline latency and unanswered probes"
                        session["progress"] = min(90, int(90 * (tick - started) / session["seconds"]))
                    sample("baseline", pool)
                    if tick - last_wifi > 4:
                        reading = d.wifi_snapshot()
                        with self.lock:
                            session["wifi_samples"].append(reading)
                        last_wifi = tick
                    cancelled.wait(max(0, 1 - (time.monotonic() - tick)))
                if session["budget"] != "none" and not cancelled.is_set():
                    sizes = (20_000_000, 5_000_000) if session["budget"] == "quick" else (100_000_000, 25_000_000)
                    for phase, size in zip(("download", "upload"), sizes):
                        if cancelled.is_set():
                            break
                        with self.lock:
                            session["stage"] = f"Measuring {phase} to Cloudflare ({size / 1e6:g} MB)"

                        def progress(done, total):
                            with self.lock:
                                session["stage"] = f"Measuring {phase}: {done / 1e6:.1f} / {total / 1e6:g} MB"

                        future = pool.submit(d.transfer, phase, size, cancelled, progress)
                        while not future.done():
                            sample(phase, pool)
                            if not future.done():
                                time.sleep(.25)
                        with self.lock:
                            session["bandwidth"][phase] = future.result()
            wifi_end, route_end = d.wifi_snapshot(), d.route_snapshot()
            with self.lock:
                session.update(wifi_end=wifi_end, route_end=route_end,
                               status="cancelled" if cancelled.is_set() else "complete",
                               stage="Stopped; partial measurements saved." if cancelled.is_set() else "Run complete", progress=100)
        except Exception as exc:
            with self.lock:
                session.update(status="error", stage=str(exc))
        finally:
            with self.lock:
                session["ended"] = d.now()
                session["summary"] = d.session_summary(session)
                session["findings"] = d.findings(session)
            self.persist(session)
            with self.lock:
                self.active = None
                self.scan_active = False
                self.scan_cancel = None


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, manager):
        super().__init__(address, Handler)
        self.manager = manager
        self.token = secrets.token_urlsafe(32)


class Handler(BaseHTTPRequestHandler):
    server_version = "WiFiDiagnostics/1.0"

    def log_message(self, fmt, *args):
        pass

    def send(self, status, body, content_type="application/json; charset=utf-8"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(body)

    def allowed_host(self):
        port = self.server.server_port
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def do_GET(self):
        if not self.allowed_host():
            return self.send(403, {"error": "Local access only."})
        path = urllib.parse.urlsplit(self.path).path
        if path == "/api/health":
            return self.send(200, {"app": "wifi-diagnostics", "version": 1})
        if path == "/api/bootstrap":
            return self.send(200, {"token": self.server.token})
        if path == "/api/status":
            return self.send(200, self.server.manager.status(force=urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("refresh") == ["1"]))
        if path == "/api/inventory":
            return self.send(200, self.server.manager.get_inventory())
        if path == '/api/finder/status':
            return self.send(200, self.server.manager.finder.snapshot())
        assets = {"/": ("index.html", "text/html; charset=utf-8"),
                  "/simple": ("simple.html", "text/html; charset=utf-8"),
                  "/simple.css": ("simple.css", "text/css; charset=utf-8"),
                  "/simple_model.js": ("simple_model.js", "text/javascript; charset=utf-8"),
                  "/simple.js": ("simple.js", "text/javascript; charset=utf-8"),
                  "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                  "/finder.js": ("finder.js", "text/javascript; charset=utf-8"),
                  "/style.css": ("style.css", "text/css; charset=utf-8")}
        if path in assets:
            name, mime = assets[path]
            return self.send(200, (ROOT / "static" / name).read_bytes(), mime)
        return self.send(404, {"error": "Not found."})

    def do_POST(self):
        if not self.allowed_host():
            return self.send(403, {"error": "Local access only."})
        origins = (f"http://127.0.0.1:{self.server.server_port}", f"http://localhost:{self.server.server_port}")
        if self.headers.get("Origin") not in origins or not hmac.compare_digest(self.headers.get("X-App-Token", "").encode(), self.server.token.encode()):
            return self.send(403, {"error": "Reload the app before starting a test."})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 0 or length > 4096:
                return self.send(413, {"error": "Request too large."})
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("Expected an options object.")
            if self.path == "/api/start":
                return self.send(200, self.server.manager.start(body))
            if self.path == "/api/stop":
                self.server.manager.stop()
                return self.send(200, {"ok": True})
            if self.path == '/api/devices/start':
                return self.send(200, self.server.manager.start_discovery())
            if self.path == '/api/devices/stop':
                self.server.manager.stop_discovery()
                return self.send(200, {'ok': True})
            if self.path == '/api/finder/start':
                return self.send(200, self.server.manager.start_finder())
            if self.path == '/api/finder/stop':
                self.server.manager.finder.stop()
                return self.send(200, self.server.manager.finder.snapshot())
            if self.path == '/api/finder/select':
                return self.send(200, self.server.manager.finder.select(body.get('address')))
            if self.path == '/api/finder/mark':
                return self.send(200, self.server.manager.finder.mark_reference(body.get('label', 'Starting point')))
            if self.path == '/api/finder/room/start':
                return self.send(200, self.server.manager.finder.begin_room_measurement(body.get('label')))
            if self.path == '/api/finder/rooms/start':
                return self.send(200, self.server.manager.finder.begin_room_survey(body.get('label')))
            return self.send(404, {"error": "Not found."})
        except BusyError as exc:
            return self.send(409, {"error": str(exc)})
        except (ValueError, TypeError) as exc:
            return self.send(400, {"error": str(exc)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true")
    parser.add_argument('--simple', action='store_true', help='Open the separate simple iPhone finder UI')
    args = parser.parse_args()
    url = f"http://127.0.0.1:{args.port}"
    open_url = url + ('/simple' if args.simple else '')
    try:
        server = Server(("127.0.0.1", args.port), Manager(ROOT / "data"))
    except OSError:
        import urllib.request
        try:
            with urllib.request.urlopen(url + "/api/health", timeout=2) as response:
                if json.load(response).get("app") != "wifi-diagnostics":
                    raise RuntimeError("Port in use by another app.")
            if args.open:
                webbrowser.open(open_url)
            print(f"Wi-Fi Diagnostics is already running: {url}")
            return
        except Exception:
            raise SystemExit(f"Port {args.port} is unavailable. Try: python app.py --open --port 8766")
    if args.open:
        threading.Timer(.6, webbrowser.open, args=(open_url,)).start()
    print(f"Wi-Fi Diagnostics: {url}\nLocal only. Press Ctrl+C to stop.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.manager.stop()
        server.manager.finder.stop()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
