"""The local web page. Listens on 127.0.0.1 only, so only this computer can open it."""

from __future__ import annotations

import json
import logging
import threading
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .decide import MUSIC_STYLES
from .insights import learned_sentences, summary_numbers
from .models import VIBE_FIELDS, Arrival
from .read.simulated import SCENARIOS
from .rooms import FakeRoom, c_to_unit, unit_to_c

log = logging.getLogger(__name__)
WEB = Path(__file__).parent / "web"


def make_handler(vs, cfg):
    unit = cfg["general"]["temperature_unit"].upper()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # keep the terminal quiet
            pass

        def _json(self, obj, code=200):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(n) or b"{}") if n else {}

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                body = (WEB / "index.html").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/api/state":
                self._json(state(vs, unit))
            else:
                self._json({"error": "not found"}, 404)

        def do_POST(self):
            try:
                data = self._body()
            except json.JSONDecodeError:
                return self._json({"error": "bad json"}, 400)
            if self.path == "/api/arrive":
                if vs.status in ("reading", "deciding", "setting"):
                    return self._json({"ok": False, "error": "busy"}, 409)
                now = None
                if data.get("hour") is not None:
                    now = datetime.now().replace(hour=int(data["hour"]) % 24, minute=0)
                arrival = Arrival(scenario=data.get("scenario"),
                                  minutes_away=data.get("minutes_away"), at=now or datetime.now())
                vs.status = "reading"
                threading.Thread(target=_safe_arrive, args=(vs, arrival, now, data.get("weather")),
                                 daemon=True).start()
                self._json({"ok": True})
            elif self.path == "/api/change":
                learned = {}
                if "temperature" in data:  # the page shows °F or °C; we store °C
                    data["temperature_c"] = unit_to_c(float(data.pop("temperature")), unit)
                for field, value in data.items():
                    if field not in VIBE_FIELDS:
                        continue
                    if field == "temperature_c":
                        value = float(value)
                    elif field in ("brightness", "music_volume"):
                        value = int(value)
                    learned[field] = vs.change(field, value)
                self._json({"ok": True, "learned": learned})
            elif self.path == "/api/forget":
                vs.forget_all()
                self._json({"ok": True})
            elif self.path == "/api/sharing":
                if not isinstance(data.get("enabled"), bool):
                    return self._json({"error": "enabled must be true or false"}, 400)
                vs.sharing.set_enabled(data["enabled"])
                self._json({"ok": True, "sharing": vs.sharing.status()})
            else:
                self._json({"error": "not found"}, 404)

    return Handler


def _safe_arrive(vs, arrival, now, weather):
    try:
        vs.arrive(arrival, now=now, weather=weather or None)
    except Exception as e:
        log.exception("arrive failed")
        vs.status = "error"
        vs.last_errors = [str(e)]


def state(vs, unit: str) -> dict:
    events = vs.memory.visit_events()
    room = dict(vs.room.state)
    if "temperature_c" in room:
        room["temperature"] = c_to_unit(room["temperature_c"], unit)
    vibe = vs.vibe.to_dict() if vs.vibe else None
    if vibe:
        vibe["temperature"] = c_to_unit(vibe["temperature_c"], unit)
    return {
        "status": vs.status,
        "mode": "demo" if isinstance(vs.room, FakeRoom) else "home",
        "room": room,
        "reading": vs.reading.to_dict() if vs.reading else None,
        "vibe": vibe,
        "errors": vs.last_errors,
        "learn_window_seconds": round(vs.memory.window_left()),
        "memory": vs.memory.count(),
        "learned": learned_sentences(events),
        "log": summary_numbers(events),
        "sharing": vs.sharing.status(),
        "decider": getattr(vs.decider, "name", "rules"),
        "signals": [getattr(r, "name", "?") for r in vs.readers] + ["context"],
        "unit": unit,
        "scenarios": {k: v["label"] for k, v in SCENARIOS.items()},
        "music_styles": MUSIC_STYLES,
    }


def serve(vs, cfg, open_browser: bool = True):
    host, port = cfg["general"]["host"], int(cfg["general"]["port"])
    httpd = ThreadingHTTPServer((host, port), make_handler(vs, cfg))
    url = f"http://{host}:{port}/"
    print(f"\n  Vibesetter is running.  Open {url}\n"
          f"  Reading with: {', '.join(getattr(r, 'name', '?') for r in vs.readers) or 'clock only'}"
          f" + context.  Deciding with: {getattr(vs.decider, 'name', 'rules')}.\n"
          "  Everything stays on this computer. Press Ctrl+C to stop.\n")
    if open_browser:
        threading.Timer(0.8, webbrowser.open, args=(url,)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n  Bye.")
