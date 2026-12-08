"""Step 2: Read you.

Each signal plugin is optional. `read_person` runs whichever ones are on,
skips any that fail or aren't installed, and blends what's left into one Reading.
"""

from __future__ import annotations

import logging
from datetime import datetime

from ..models import ENERGIES, MOODS, Arrival, Context, Reading, Signal
from .context import ContextReader

log = logging.getLogger(__name__)


def build_readers(cfg: dict, ha=None) -> list:
    """Make the signal plugins the config turns on. Missing libraries are skipped, not fatal."""
    on = cfg["signals"]
    readers = []
    if on.get("simulated"):
        from .simulated import SimulatedReader

        readers.append(SimulatedReader())
    if on.get("camera"):
        try:
            from .camera import CameraReader

            readers.append(CameraReader(**cfg["camera"]))
        except ImportError as e:
            log.warning("Camera is on in config but can't load (%s). Run: pip install '.[camera]'", e)
    if on.get("voice"):
        try:
            from .voice import VoiceReader

            readers.append(VoiceReader(**cfg["voice"]))
        except ImportError as e:
            log.warning("Voice is on in config but can't load (%s). Run: pip install '.[voice]'", e)
    return readers


def read_person(arrival: Arrival, readers: list, context_reader: ContextReader | None = None,
                now: datetime | None = None) -> Reading:
    context = (context_reader or ContextReader()).read(arrival, now=now)
    signals: list[Signal] = []
    for r in readers:
        try:
            s = r.read(arrival)
        except Exception as e:  # a broken sensor must never stop the home from working
            log.warning("Signal %s failed: %s", getattr(r, "name", r), e)
            continue
        if s is not None:
            signals.append(s)
    signals.append(context_signal(context))
    return combine(signals, context)


def context_signal(ctx: Context) -> Signal:
    """Weak hints from the moment itself. Low confidence: your face and voice should win."""
    energy = 0.5
    notes = []
    pod = ctx.part_of_day
    if pod == "night":
        energy -= 0.2
        notes.append("late")
    elif pod == "evening":
        energy -= 0.05
    elif pod == "morning":
        energy += 0.05
    if ctx.minutes_away is not None:
        hours = ctx.minutes_away / 60
        if hours >= 8:
            energy -= 0.15
            notes.append(f"long day out ({hours:.0f} hours)")
        elif hours < 1:
            notes.append("quick trip")
    mood = {}
    if ctx.weather in ("rainy", "snowy", "stormy"):
        mood["calm"] = 0.2
        notes.append(f"{ctx.weather} outside")
    elif ctx.weather == "sunny":
        mood["happy"] = 0.15
    if ctx.is_weekend:
        mood["happy"] = mood.get("happy", 0) + 0.1
    return Signal("context", energy=max(0.0, min(1.0, energy)), mood=mood, confidence=0.2, notes=notes)


def energy_label(score: float) -> str:
    if score < 0.38:
        return "low"
    if score > 0.65:
        return "high"
    return "medium"


def combine(signals: list[Signal], context: Context) -> Reading:
    """Blend signals, trusting each one by its confidence."""
    e_num = e_den = 0.0
    mood_scores = {m: 0.0 for m in MOODS}
    for s in signals:
        if s.energy is not None:
            e_num += s.energy * s.confidence
            e_den += s.confidence
        for m, v in s.mood.items():
            if m in mood_scores:
                mood_scores[m] += v * s.confidence
    energy_score = e_num / e_den if e_den else 0.5
    total = sum(mood_scores.values())
    mood = max(mood_scores, key=mood_scores.get) if total > 0 else "calm"

    person_signals = [s for s in signals if s.source != "context"]
    if person_signals:
        # Confidence: how sure the best sensor is, nudged by whether the mood is a clear winner.
        best = max(s.confidence for s in person_signals)
        clarity = (mood_scores[mood] / total) if total else 0.0
        confidence = round(min(1.0, best * (0.6 + 0.4 * clarity)), 2)
    else:
        confidence = 0.15  # only the clock and weather to go on

    notes = [n for s in signals for n in s.notes]
    energy = energy_label(energy_score)
    assert energy in ENERGIES
    return Reading(
        energy=energy,
        energy_score=round(energy_score, 2),
        mood=mood,
        confidence=confidence,
        summary=summarize(energy, mood, [n for s in person_signals for n in s.notes],
                          [n for s in signals if s.source == "context" for n in s.notes], bool(person_signals)),
        sources=[s.source for s in signals],
        notes=notes,
        context=context,
    )


_MOOD_WORDS = {
    ("low", "calm"): "Looks tired but settled",
    ("low", "happy"): "Tired, but in a good mood",
    ("low", "tense"): "Looks worn out and a bit stressed",
    ("low", "sad"): "Looks tired and down",
    ("medium", "calm"): "Seems calm and steady",
    ("medium", "happy"): "Seems in a good mood",
    ("medium", "tense"): "Seems a little on edge",
    ("medium", "sad"): "Seems a bit low",
    ("high", "calm"): "Alert and relaxed",
    ("high", "happy"): "Full of energy and happy",
    ("high", "tense"): "Wired and stressed",
    ("high", "sad"): "Restless, maybe upset",
}


def summarize(energy: str, mood: str, person_notes: list[str], context_notes: list[str], saw_person: bool) -> str:
    """'Looks tired but settled. Slow walk, heavy eyes. Long day out (9 hours).'"""
    head = _MOOD_WORDS[(energy, mood)] if saw_person else "Can't see or hear you, so guessing from the time of day"
    parts = [head + "."]
    for group in (_dedupe(person_notes)[:3], _dedupe(context_notes)[:2]):
        if group:
            parts.append(", ".join(group).capitalize() + ".")
    return " ".join(parts)


def _dedupe(items: list[str]) -> list[str]:
    out: list[str] = []
    for n in items:
        if n and n not in out:
            out.append(n)
    return out
