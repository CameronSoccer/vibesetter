"""Step 5: Learn. Remember what you change, locally, in one SQLite file.

What's stored: the reading (words and scores, no images or sound), the vibe we set,
and any setting you changed within the learning window. That's it.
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
"""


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
        with self._lock, self.db:
            self.db.execute("DELETE FROM corrections")
            self.db.execute("DELETE FROM sessions")
        self.current = None
