"""Step 5: Learn. Remember what you change, locally, in one SQLite file.

What's stored: the reading (words and scores, no images or sound), the vibe we set,
and any setting you changed within the learning window. That's it.

`visit_events()` turns this into the de-identified visit log (numbers and labels only),
used by the "What it learned" view and, only if you turn sharing on, the JSONL export.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path

from .models import VIBE_FIELDS, Reading, Vibe

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    situation TEXT NOT NULL,
    reading TEXT NOT NULL,
    vibe TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS corrections (
    id INTEGER PRIMARY KEY,
    session_id INTEGER REFERENCES sessions(id),
    at TEXT NOT NULL,
    situation TEXT NOT NULL,
    field TEXT NOT NULL,
    old_value TEXT,
    new_value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

EVENT_SCHEMA = "vibesetter.visit/1"
_READING_KEYS = ("energy", "energy_score", "mood", "confidence")
_VIBE_KEYS = ("light_color", "brightness", "music_style", "music_volume", "temperature_c", "decided_by")


class Memory:
    def __init__(self, path: str | Path = ":memory:", window_minutes: float = 10):
        self.window = timedelta(minutes=window_minutes)
        self._lock = threading.Lock()
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.executescript(SCHEMA)
        self.current: dict | None = None  # the vibe set most recently

    # --- recording -------------------------------------------------------
    def start_session(self, reading: Reading, vibe: Vibe, at: datetime | None = None) -> int:
        at = at or datetime.now()
        with self._lock, self.db:
            cur = self.db.execute(
                "INSERT INTO sessions(at, situation, reading, vibe) VALUES (?,?,?,?)",
                (at.isoformat(), reading.situation, json.dumps(reading.to_dict()), json.dumps(vibe.to_dict())),
            )
        self.current = {"id": cur.lastrowid, "at": at, "situation": reading.situation,
                        "settings": vibe.settings()}
        return cur.lastrowid

    def window_left(self, now: datetime | None = None) -> float:
        """Seconds left to make a change that counts as a correction."""
        if not self.current:
            return 0.0
        left = (self.current["at"] + self.window) - (now or datetime.now())
        return max(0.0, left.total_seconds())

    def record_change(self, field: str, new_value, now: datetime | None = None) -> bool:
        """Save a change as a correction if it's within the window. Returns True if saved."""
        if field not in VIBE_FIELDS or not self.current:
            return False
        if self.window_left(now) <= 0:
            return False
        old = self.current["settings"].get(field)
        if old == new_value:
            return False
        with self._lock, self.db:
            self.db.execute(
                "INSERT INTO corrections(session_id, at, situation, field, old_value, new_value) "
                "VALUES (?,?,?,?,?,?)",
                (self.current["id"], (now or datetime.now()).isoformat(), self.current["situation"],
                 field, json.dumps(old), json.dumps(new_value)),
            )
        self.current["settings"][field] = new_value
        return True

    # --- using it --------------------------------------------------------
    def preferences(self, reading: Reading) -> dict:
        """Newest correction per setting: exact situation first, then same mood+energy any time."""
        exact = reading.situation
        loose = exact.rsplit("/", 1)[0] + "/%"
        prefs: dict = {}
        with self._lock:
            for pattern, op in ((exact, "="), (loose, "LIKE")):
                rows = self.db.execute(
                    f"SELECT field, new_value FROM corrections WHERE situation {op} ? ORDER BY id DESC",
                    (pattern,),
                ).fetchall()
                for f, v in rows:
                    prefs.setdefault(f, json.loads(v))
        return prefs

    def corrections_text(self, limit: int = 12) -> str:
        """Plain list for the LLM prompt."""
        with self._lock:
            rows = self.db.execute(
                "SELECT situation, field, old_value, new_value FROM corrections ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return "\n".join(
            f"- when {s.replace('/', ', ')}: changed {f} from {json.loads(o)} to {json.loads(n)}"
            for s, f, o, n in rows
        )

    def count(self) -> dict:
        with self._lock:
            s = self.db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
            c = self.db.execute("SELECT COUNT(*) FROM corrections").fetchone()[0]
        return {"arrivals": s, "corrections": c}

    def forget_all(self):
        """Delete every visit and correction. Your sharing choice is kept."""
        with self._lock, self.db:
            self.db.execute("DELETE FROM corrections")
            self.db.execute("DELETE FROM sessions")
        self.current = None

    # --- small saved choices (e.g. sharing on/off) ------------------------
    def get_setting(self, key: str, default=None):
        with self._lock:
            row = self.db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set_setting(self, key: str, value) -> None:
        with self._lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)", (key, json.dumps(value)))

    # --- the de-identified visit log -------------------------------------
    def visit_events(self) -> list[dict]:
        """One record per visit home. Only numbers and labels: no names, no free text,
        no images or sound. The format is documented in docs/data-format.md."""
        with self._lock:
            sessions = self.db.execute("SELECT id, at, reading, vibe FROM sessions ORDER BY id").fetchall()
            corr = self.db.execute(
                "SELECT session_id, at, field, old_value, new_value FROM corrections ORDER BY id").fetchall()
        by_session: dict[int, list] = {}
        for sid, at, f, old, new in corr:
            by_session.setdefault(sid, []).append((at, f, json.loads(old), json.loads(new)))
        events = []
        for sid, at, reading_json, vibe_json in sessions:
            r, v = json.loads(reading_json), json.loads(vibe_json)
            ctx = r.get("context", {})
            started = datetime.fromisoformat(at)
            changes = [
                {"field": f, "from": old, "to": new,
                 "after_seconds": max(0, round((datetime.fromisoformat(cat) - started).total_seconds()))}
                for cat, f, old, new in by_session.get(sid, [])
            ]
            events.append({
                "schema": EVENT_SCHEMA,
                "visit": sid,  # a counter within this home's log, not a person id
                "time": started.isoformat(timespec="minutes"),
                "weekday": started.strftime("%A"),
                "is_weekend": started.weekday() >= 5,
                "part_of_day": ctx.get("part_of_day"),
                "minutes_away": ctx.get("minutes_away"),
                "weather": ctx.get("weather"),
                "reading": {k: r.get(k) for k in _READING_KEYS}
                           | {"signals": [s for s in r.get("sources", []) if isinstance(s, str)]},
                "vibe": {k: v.get(k) for k in _VIBE_KEYS} | {"used_past_changes": v.get("learned", [])},
                "corrected": bool(changes),
                "corrections": changes,
            })
        return events
