"""Step 3: Decide the vibe.

A local LLM (Ollama) picks the vibe if it's running. If not, simple rules do.
Either way, your past corrections win last (see `apply_learning`).
"""

from __future__ import annotations

import json
import logging
import re
import urllib.request

from .models import VIBE_FIELDS, Reading, Vibe

log = logging.getLogger(__name__)

MUSIC_STYLES = [
    "soft piano", "ambient", "lo-fi beats", "acoustic chill", "warm jazz",
    "feel-good pop", "upbeat funk", "classical strings", "silence",
]

# mood, energy -> light color, brightness, music, volume, temperature shift (C), why
_TABLE = {
    ("calm", "low"): ("#ffb46b", 40, "soft piano", 20, +0.5, "you look tired, so soft warm light and quiet piano"),
    ("calm", "medium"): ("#ffd29a", 60, "acoustic chill", 25, 0.0, "you seem settled, so easy warm light"),
    ("calm", "high"): ("#fff1d6", 80, "lo-fi beats", 30, -0.5, "you're alert and relaxed, so bright and easy"),
    ("happy", "low"): ("#ffc27a", 50, "warm jazz", 25, +0.5, "good mood but low energy, so cozy and warm"),
    ("happy", "medium"): ("#ffe0a8", 70, "feel-good pop", 35, 0.0, "you seem happy, so bright and cheerful"),
    ("happy", "high"): ("#ffd36e", 90, "upbeat funk", 45, -1.0, "you're buzzing, so bright light and upbeat music"),
    ("tense", "low"): ("#9fb8ff", 35, "ambient", 18, +0.5, "you look worn and stressed, so cool dim light and calm sound"),
    ("tense", "medium"): ("#a8c6ff", 45, "ambient", 20, 0.0, "you seem on edge, so calm blue light and slow sound"),
    ("tense", "high"): ("#b6d0ff", 50, "classical strings", 22, -0.5, "you seem wired and stressed, so cool and steady"),
    ("sad", "low"): ("#ff9f6b", 35, "soft piano", 20, +1.0, "you seem down, so warm, gentle, and cozy"),
    ("sad", "medium"): ("#ffb27d", 45, "acoustic chill", 22, +0.5, "you seem a bit low, so warm and gentle"),
    ("sad", "high"): ("#ffbf8f", 55, "acoustic chill", 25, 0.0, "you seem restless, so warm and steady"),
}


class RulesDecider:
    name = "rules"

    def __init__(self, base_temperature_c: float = 21.0):
        self.base = base_temperature_c

    def decide(self, reading: Reading, corrections_text: str = "") -> Vibe:
        color, bright, music, vol, dt, why = _TABLE[(reading.mood, reading.energy)]
        pod = reading.context.part_of_day
        if pod == "night":
            bright = int(bright * 0.6)
            vol = int(vol * 0.7)
            why += "; it's late, so dimmer and quieter"
        elif pod == "morning":
            bright = min(100, bright + 10)
        if reading.confidence < 0.3:
            why += " (not very sure about this read)"
        return Vibe(
            light_color=color, brightness=bright, music_style=music, music_volume=vol,
            temperature_c=round(self.base + dt, 1), reason=why[0].upper() + why[1:] + ".",
            decided_by="rules",
        )


class OllamaDecider:
    """Asks a local model. Falls back to rules on any problem (not running, slow, bad answer)."""

    def __init__(self, url: str, model: str, base_temperature_c: float = 21.0, timeout_seconds: float = 60,
                 fallback: RulesDecider | None = None):
        self.url = url.rstrip("/")
        self.model = model
        self.base = base_temperature_c
        self.timeout = timeout_seconds
        self.fallback = fallback or RulesDecider(base_temperature_c)
        self.name = f"ollama:{model}"

    def available(self) -> bool:
        try:
            with urllib.request.urlopen(self.url + "/api/tags", timeout=2) as r:
                names = [m["name"] for m in json.load(r).get("models", [])]
            return any(n == self.model or n.split(":")[0] == self.model for n in names)
        except Exception:
            return False

    def prompt(self, reading: Reading, corrections_text: str) -> str:
        r = reading.to_dict()
        return (
            "You set the mood of a home for the person who just walked in.\n"
            f"How they seem: {reading.summary}\n"
            f"Energy: {r['energy']} ({r['energy_score']}). Mood: {r['mood']}. "
            f"Confidence in this read: {r['confidence']}.\n"
            f"Clues: {', '.join(reading.notes) or 'none'}.\n"
            f"Moment: {json.dumps(r['context'])}.\n"
            f"Their usual temperature is {self.base} C.\n"
            f"What they changed after past vibes (respect these):\n{corrections_text or '- nothing yet'}\n\n"
            "Pick a vibe that helps them feel better or stay good. Tired or late: dim, warm, quiet. "
            "Tense: calm, softer light, slow music. Happy with energy: brighter, livelier, a little cooler. "
            "Reply with JSON only:\n"
            '{"light_color": "#rrggbb", "brightness": 0-100, '
            f'"music_style": one of {json.dumps(MUSIC_STYLES)}, "music_volume": 0-60, '
            '"temperature_c": number within 2 of usual, '
            '"reason": "one short plain sentence to the person, starting with You"}'
        )

    def decide(self, reading: Reading, corrections_text: str = "") -> Vibe:
        body = json.dumps({
            "model": self.model,
            "messages": [{"role": "user", "content": self.prompt(reading, corrections_text)}],
            "format": "json",
            "stream": False,
            "options": {"temperature": 0.4},
        }).encode()
        try:
            req = urllib.request.Request(self.url + "/api/chat", data=body,
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                content = json.load(r)["message"]["content"]
            return parse_vibe(content, self.base, decided_by=self.name)
        except Exception as e:
            log.warning("Ollama didn't give a usable answer (%s); using rules.", e)
            vibe = self.fallback.decide(reading, corrections_text)
            vibe.decided_by = "rules (Ollama unavailable)"
            return vibe


_HEX = re.compile(r"#[0-9a-fA-F]{6}\b")


def parse_vibe(text: str, base_temperature_c: float, decided_by: str = "llm") -> Vibe:
    """Turn model output into a safe Vibe. Clamps every number. Raises ValueError if hopeless."""
    data = json.loads(text)
    raw = str(data.get("light_color", ""))
    m = _HEX.search(raw)  # models sometimes add words: "#ffd700 warm"
    if not m:
        raise ValueError(f"bad color {raw!r}")
    color = full_strength(m.group(0))
    style = str(data.get("music_style", "")).strip().lower()
    if style not in MUSIC_STYLES:
        style = min(MUSIC_STYLES, key=lambda s: 0 if s in style or style in s else 1)
    return Vibe(
        light_color=color.lower(),
        brightness=_clamp(int(float(data["brightness"])), 0, 100),
        music_style=style,
        music_volume=_clamp(int(float(data["music_volume"])), 0, 60),
        temperature_c=round(_clamp(float(data["temperature_c"]), base_temperature_c - 2.5,
                                   base_temperature_c + 2.5), 1),
        reason=str(data.get("reason", "")).strip()[:200],
        decided_by=decided_by,
    )


def full_strength(hex_color: str) -> str:
    """Brightness is its own setting, so a color like #404040 (dim gray) becomes #ffffff (white)."""
    rgb = [int(hex_color[i:i + 2], 16) for i in (1, 3, 5)]
    top = max(rgb)
    if top == 0:
        return "#ffffff"
    return "#" + "".join(f"{round(c * 255 / top):02x}" for c in rgb)


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


FIELD_WORDS = {"light_color": "light color", "brightness": "brightness", "music_style": "music",
               "music_volume": "volume", "temperature_c": "temperature"}


def apply_learning(vibe: Vibe, reading: Reading, memory) -> Vibe:
    """Your corrections beat any model. For each setting, use the newest change you made
    in the same situation (mood/energy/time of day), else in the same mood/energy."""
    prefs = memory.preferences(reading)
    for field_name, value in prefs.items():
        if field_name in VIBE_FIELDS:
            setattr(vibe, field_name, value)  # may already match if the AI followed the hint itself
            vibe.learned.append(field_name)
    if vibe.learned:
        nice = ", ".join(FIELD_WORDS.get(f, f) for f in vibe.learned)
        vibe.reason = (vibe.reason + f" Used what you chose last time for: {nice}.").strip()
    return vibe


def make_decider(cfg: dict):
    base = cfg["general"]["base_temperature_c"]
    rules = RulesDecider(base)
    d = cfg["decide"]
    if d.get("use_ollama"):
        ol = OllamaDecider(d["ollama_url"], d["model"], base, d["timeout_seconds"], rules)
        if ol.available():
            return ol
        log.info("Ollama or model %s not found; using rules.", d["model"])
    return rules
