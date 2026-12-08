"""Step 4: Set the vibe. Either a pretend room (demo) or your real home via Home Assistant."""

from __future__ import annotations

import logging
import threading
import time

from .models import Vibe

log = logging.getLogger(__name__)


def hex_to_rgb(h: str) -> list[int]:
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def rgb_to_hex(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, int(c))):02x}" for c in rgb)


def color_distance(a: str, b: str) -> float:
    return sum((x - y) ** 2 for x, y in zip(hex_to_rgb(a), hex_to_rgb(b))) ** 0.5


def c_to_unit(c: float, unit: str) -> float:
    return round(c * 9 / 5 + 32) if unit.upper() == "F" else round(c, 1)


def unit_to_c(v: float, unit: str) -> float:
    return round((v - 32) * 5 / 9, 1) if unit.upper() == "F" else round(v, 1)


class FakeRoom:
    """A room that only exists on the demo web page."""

    name = "fake room"

    def __init__(self):
        self.state: dict = {"light_color": "#2a2a33", "brightness": 10, "music_style": "silence",
                            "music_volume": 0, "temperature_c": 20.0}
        self.changed_at = time.time()

    def apply(self, vibe: Vibe):
        self.state = vibe.settings()
        self.changed_at = time.time()

    def set(self, field: str, value):
        self.state[field] = value
        self.changed_at = time.time()


class HomeAssistantRoom:
    """Sends the vibe to real lights, thermostat and speaker through Home Assistant."""

    name = "home assistant"

    def __init__(self, ha, cfg: dict):
        self.ha = ha
        h = cfg["home_assistant"]
        self.lights: list[str] = h.get("lights", [])
        self.climate: str = h.get("climate", "")
        self.player: str = h.get("media_player", "")
        self.music_assistant: bool = h.get("use_music_assistant", True)
        self.styles: dict = cfg.get("music", {}).get("styles", {})
        self.unit = cfg["general"]["temperature_unit"]
        self.state: dict = {}
        self.changed_at = time.time()

    def apply(self, vibe: Vibe):
        errors = []
        for step in (self._lights, self._climate, self._music):
            try:
                step(vibe)
            except Exception as e:  # one broken device shouldn't stop the others
                errors.append(f"{step.__name__.strip('_')}: {e}")
                log.warning("Home Assistant %s failed: %s", step.__name__, e)
        self.state = vibe.settings()
        self.changed_at = time.time()
        return errors

    def _lights(self, v: Vibe):
        if self.lights:
            self.ha.call("light", "turn_on", entity_id=self.lights,
                         rgb_color=hex_to_rgb(v.light_color), brightness_pct=v.brightness)

    def _climate(self, v: Vibe):
        if self.climate:
            self.ha.call("climate", "set_temperature", entity_id=self.climate,
                         temperature=c_to_unit(v.temperature_c, self.unit))

    def _music(self, v: Vibe):
        if not self.player:
            return
        if v.music_style == "silence" or v.music_volume == 0:
            self.ha.call("media_player", "media_pause", entity_id=self.player)
            return
        self.ha.call("media_player", "volume_set", entity_id=self.player, volume_level=v.music_volume / 100)
        target = self.styles.get(v.music_style, v.music_style)
        if self.music_assistant:
            self.ha.call("music_assistant", "play_media", entity_id=self.player,
                         media_id=target, media_type="playlist", enqueue="replace")
        else:
            self.ha.call("media_player", "play_media", entity_id=self.player,
                         media_content_id=target, media_content_type="music")

    def read_back(self) -> dict:
        """What the home is set to right now, in Vibe units. Used to notice your changes."""
        now: dict = {}
        if self.lights:
            st = self.ha.get_state(self.lights[0])
            a = st.get("attributes", {})
            if st.get("state") == "off":
                now["brightness"] = 0
            elif a.get("brightness") is not None:
                now["brightness"] = round(a["brightness"] / 255 * 100)
            if a.get("rgb_color"):
                now["light_color"] = rgb_to_hex(a["rgb_color"])
        if self.climate:
            t = self.ha.get_state(self.climate).get("attributes", {}).get("temperature")
            if t is not None:
                now["temperature_c"] = unit_to_c(float(t), self.unit)
        if self.player:
            vol = self.ha.get_state(self.player).get("attributes", {}).get("volume_level")
            if vol is not None:
                now["music_volume"] = round(vol * 100)
        return now


def diff_changes(set_to: dict, now: dict) -> dict:
    """Which settings the person really changed (ignoring tiny device rounding)."""
    out = {}
    for f, v in now.items():
        old = set_to.get(f)
        if old is None:
            continue
        if f == "light_color" and color_distance(old, v) > 40:
            out[f] = v
        elif f in ("brightness", "music_volume") and abs(int(old) - int(v)) > 5:
            out[f] = int(v)
        elif f == "temperature_c" and abs(float(old) - float(v)) > 0.4:
            out[f] = float(v)
    return out


class ChangeWatcher(threading.Thread):
    """After a vibe is set, watch Home Assistant for the learning window and save your changes."""

    def __init__(self, room: HomeAssistantRoom, memory, poll_seconds: float = 15, on_learned=None):
        super().__init__(daemon=True)
        self.room, self.memory, self.poll = room, memory, poll_seconds
        self.on_learned = on_learned
        self.seen = dict(room.state)

    def run(self):
        while self.memory.window_left() > 0:
            time.sleep(self.poll)
            try:
                changes = diff_changes(self.seen, self.room.read_back())
            except Exception as e:
                log.debug("watch failed: %s", e)
                continue
            for f, v in changes.items():
                if self.memory.record_change(f, v):
                    log.info("Learned: you changed %s to %s", f, v)
                    if self.on_learned:
                        self.on_learned()
                self.seen[f] = v
