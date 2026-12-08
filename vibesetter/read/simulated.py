"""Demo signal: pretend to read a person who feels a certain way.

Lets you try the whole loop with no camera, mic, or smart home.
"""

from __future__ import annotations

from ..models import Arrival, Signal

SCENARIOS: dict[str, dict] = {
    "tired": {
        "label": "Tired after a long day",
        "energy": 0.15, "mood": {"calm": 0.6, "sad": 0.2},
        "notes": ["slow walk", "heavy eyes", "quiet voice"],
    },
    "stressed": {
        "label": "Stressed and tense",
        "energy": 0.6, "mood": {"tense": 0.85},
        "notes": ["tight shoulders", "fast, sharp voice"],
    },
    "happy": {
        "label": "Happy and chatty",
        "energy": 0.7, "mood": {"happy": 0.9},
        "notes": ["smiling", "bright voice"],
    },
    "sad": {
        "label": "Down, a rough day",
        "energy": 0.25, "mood": {"sad": 0.85},
        "notes": ["head down", "flat voice"],
    },
    "wired": {
        "label": "Buzzing with energy",
        "energy": 0.95, "mood": {"happy": 0.5, "tense": 0.3},
        "notes": ["moving fast", "loud voice"],
    },
    "calm": {
        "label": "Calm and content",
        "energy": 0.5, "mood": {"calm": 0.8},
        "notes": ["relaxed face", "easy pace"],
    },
}


class SimulatedReader:
    name = "simulated"

    def read(self, arrival: Arrival) -> Signal | None:
        sc = SCENARIOS.get(arrival.scenario or "")
        if not sc:
            return None
        return Signal(
            source="simulated",
            energy=sc["energy"],
            mood=dict(sc["mood"]),
            confidence=0.9,
            notes=list(sc["notes"]),
        )
