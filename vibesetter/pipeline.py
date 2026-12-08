"""Arrive -> Read you -> Decide -> Set -> Learn, in one place."""

from __future__ import annotations

import logging
import threading
from datetime import datetime

from .config import data_dir
from .decide import apply_learning, make_decider
from .learn import Memory
from .models import Arrival, Reading, Vibe
from .read import build_readers, read_person
from .read.context import ContextReader
from .rooms import ChangeWatcher, FakeRoom, HomeAssistantRoom
from .sharing import Sharing

log = logging.getLogger(__name__)


class Vibesetter:
    def __init__(self, cfg: dict, *, ha=None, decider=None, memory: Memory | None = None, room=None,
                 readers: list | None = None):
        self.cfg = cfg
        self.ha = ha
        self.readers = readers if readers is not None else build_readers(cfg, ha)
        self.context_reader = ContextReader(ha, cfg["home_assistant"].get("weather_entity", ""))
        self.decider = decider or make_decider(cfg)
        self.memory = memory or Memory(data_dir(cfg) / "memory.sqlite3", cfg["general"]["learn_window_minutes"])
        if room is None:
            room = HomeAssistantRoom(ha, cfg) if (cfg["general"]["mode"] == "home" and ha) else FakeRoom()
        self.room = room
        self.sharing = Sharing(self.memory, cfg["sharing"]["export_dir"])
        self.status = "waiting"  # waiting / reading / deciding / set
        self.reading: Reading | None = None
        self.vibe: Vibe | None = None
        self.last_errors: list[str] = []
        self._lock = threading.Lock()

    def arrive(self, arrival: Arrival, *, now: datetime | None = None, weather: str | None = None) -> Vibe:
        with self._lock:
            self.status = "reading"
            self.context_reader.weather_override = weather
            reading = read_person(arrival, self.readers, self.context_reader, now=now)
            self.reading = reading
            log.info("Read: %s (energy %s, mood %s, confidence %.2f)",
                     reading.summary, reading.energy, reading.mood, reading.confidence)

            self.status = "deciding"
            vibe = self.decider.decide(reading, self.memory.corrections_text())
            vibe = apply_learning(vibe, reading, self.memory)

            self.status = "setting"
            self.last_errors = self.room.apply(vibe) or []
            self.memory.start_session(reading, vibe, at=datetime.now())
            self.sharing.write()  # no-op unless you turned sharing on
            self.vibe = vibe
            self.status = "set"
            log.info("Vibe: %s light at %s%%, %s at %s%%, %.1f C. %s", vibe.light_color, vibe.brightness,
                     vibe.music_style, vibe.music_volume, vibe.temperature_c, vibe.reason)
            if isinstance(self.room, HomeAssistantRoom):
                ChangeWatcher(self.room, self.memory, self.cfg["home_assistant"].get("poll_seconds", 15),
                              on_learned=self.sharing.write).start()
            return vibe

    def change(self, field: str, value) -> bool:
        """The person changed a setting by hand (demo page). Returns True if it was learned."""
        if hasattr(self.room, "set"):
            self.room.set(field, value)
        learned = self.memory.record_change(field, value)
        if learned:
            self.sharing.write()
        return learned

    def forget_all(self):
        self.memory.forget_all()
        self.sharing.write()  # if sharing is on, the file is emptied too
