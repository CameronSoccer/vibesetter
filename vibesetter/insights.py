"""Turn the visit log into plain sentences: "When you look tired on weekdays, you make the lights warmer."

Runs locally on the de-identified visit log. Nothing here leaves the machine.
"""

from __future__ import annotations

from collections import Counter, defaultdict

from .rooms import hex_to_rgb


def feeling_words(energy: str | None, mood: str | None) -> str:
    if mood == "tense":
        return "seem stressed"
    if mood == "sad":
        return "seem down"
    if mood == "happy":
        return "seem happy and full of energy" if energy == "high" else "seem happy"
    if energy == "low":
        return "look tired"
    if energy == "high":
        return "seem full of energy"
    return "seem calm"


def warmth(hex_color: str) -> int:
    """Positive = warmer (more red than blue)."""
    r, _, b = hex_to_rgb(hex_color)
    return r - b


def direction(field: str, old, new) -> str | None:
    """One change, in words. None if it's too small to mention."""
    try:
        if field == "light_color":
            d = warmth(new) - warmth(old)
            return "make the lights warmer" if d > 30 else "make the lights cooler" if d < -30 else None
        if field == "brightness":
            return "turn the lights up" if new > old else "turn the lights down"
        if field == "music_volume":
            return "turn the music up" if new > old else "turn the music down"
        if field == "temperature_c":
            return "make it warmer" if new > old else "make it cooler"
        if field == "music_style":
            return "turn the music off" if new == "silence" else f"switch the music to {new}"
    except (TypeError, ValueError):
        return None
    return None


def learned_sentences(events: list[dict], limit: int = 6) -> list[str]:
    """Patterns from your corrections, most common first. Needs at least one correction."""
    visits: Counter = Counter()
    habits: dict[tuple, Counter] = defaultdict(Counter)
    for e in events:
        r = e.get("reading", {})
        key = (feeling_words(r.get("energy"), r.get("mood")), "on weekends" if e.get("is_weekend") else "on weekdays")
        visits[key] += 1
        seen = set()
        for c in e.get("corrections", []):
            words = direction(c["field"], c["from"], c["to"])
            if words and words not in seen:
                habits[key][words] += 1
                seen.add(words)
    out = []
    ranked = sorted(((n, key, words) for key, ws in habits.items() for words, n in ws.items()), reverse=True)
    for n, (feeling, when), words in ranked[:limit]:
        total = visits[(feeling, when)]
        how_often = "every time" if n == total and n > 1 else f"{n} of {total} times" if total > 1 else "once so far"
        out.append(f"When you {feeling} {when}, you {words} ({how_often}).")
    return out


def summary_numbers(events: list[dict]) -> dict:
    corrected = sum(1 for e in events if e.get("corrected"))
    return {"visits": len(events), "corrected": corrected,
            "kept_as_is": len(events) - corrected}
