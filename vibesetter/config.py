"""Load config.toml (or fall back to safe demo defaults)."""

from __future__ import annotations

import copy
import os
import tomllib
from pathlib import Path

DEFAULTS: dict = {
    "general": {
        "mode": "demo",  # "demo" (fake room) or "home" (Home Assistant)
        "temperature_unit": "F",  # how temperatures are shown and sent to Home Assistant
        "base_temperature_c": 21.0,
        "learn_window_minutes": 10,
        "data_dir": "~/.vibesetter",
        "host": "127.0.0.1",
        "port": 8765,
    },
    "signals": {
        "simulated": True,  # demo: you pick how the "person" feels
        "camera": False,  # webcam: face + movement (needs: pip install '.[camera]')
        "voice": False,  # microphone: loudness + pitch only (needs: pip install '.[voice]')
        "context": True,  # time, day, how long you were out, weather (from Home Assistant)
    },
    "camera": {"device": 0, "seconds": 3.0, "use_deepface": False},
    "voice": {"seconds": 4.0},
    "decide": {
        "use_ollama": True,
        "ollama_url": "http://127.0.0.1:11434",
        "model": "llama3.1:8b",
        "timeout_seconds": 60,
    },
    "home_assistant": {
        "url": "http://homeassistant.local:8123",
        "token": "",  # better: set the HA_TOKEN environment variable
        "people": [],  # e.g. ["person.alex"]; empty = watch every person.*
        "poll_seconds": 5,
        "weather_entity": "",  # e.g. "weather.home"
        "lights": [],  # e.g. ["light.living_room"]
        "climate": "",  # e.g. "climate.thermostat"
        "media_player": "",  # e.g. "media_player.living_room_speaker"
        "use_music_assistant": True,
    },
    "sharing": {
        # Sharing is OFF until you say yes on the page (or `vibesetter sharing on`).
        # When on, the de-identified visit log is kept in this folder as visits.jsonl. Nothing is uploaded.
        "export_dir": "~/.vibesetter/export",
    },
    "music": {
        # Optional: map a music style to something your player knows (playlist, radio, URI).
        # Anything not listed is searched by name.
        "styles": {},
    },
}


def _merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path: str | os.PathLike | None = None) -> dict:
    """Read config.toml if it exists. Missing keys use DEFAULTS."""
    candidates = [Path(path)] if path else [Path("config.toml")]
    cfg = copy.deepcopy(DEFAULTS)
    for p in candidates:
        if p.exists():
            with open(p, "rb") as f:
                cfg = _merge(cfg, tomllib.load(f))
            cfg["_path"] = str(p)
            break
    token_env = os.environ.get("HA_TOKEN")
    if token_env:
        cfg["home_assistant"]["token"] = token_env
    return cfg


def data_dir(cfg: dict) -> Path:
    d = Path(os.path.expanduser(cfg["general"]["data_dir"]))
    d.mkdir(parents=True, exist_ok=True)
    return d
