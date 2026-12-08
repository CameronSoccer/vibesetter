"""The small set of things that flow through Vibesetter.

Arrival -> Signals -> Reading -> Vibe -> (room) -> Corrections
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime

MOODS = ("calm", "happy", "tense", "sad")
ENERGIES = ("low", "medium", "high")
VIBE_FIELDS = ("light_color", "brightness", "music_style", "music_volume", "temperature_c")


@dataclass
class Arrival:
    """Someone just got home."""

    person: str = "you"
    at: datetime = field(default_factory=datetime.now)
    minutes_away: float | None = None
    source: str = "simulated"  # "simulated" or "home_assistant"
    scenario: str | None = None  # demo only: how the simulated person feels


@dataclass
class Context:
    """Facts about the moment, not about the person's face or voice."""

    now: datetime
    minutes_away: float | None = None
    weather: str | None = None  # "rainy", "sunny", "cloudy", "snowy", ...
    outside_temp_c: float | None = None

    @property
    def part_of_day(self) -> str:
        h = self.now.hour
        if 5 <= h < 12:
            return "morning"
        if 12 <= h < 17:
            return "afternoon"
        if 17 <= h < 22:
            return "evening"
        return "night"

    @property
    def is_weekend(self) -> bool:
        return self.now.weekday() >= 5

    def to_dict(self) -> dict:
        return {
            "now": self.now.isoformat(timespec="minutes"),
            "part_of_day": self.part_of_day,
            "weekday": self.now.strftime("%A"),
            "minutes_away": self.minutes_away,
            "weather": self.weather,
            "outside_temp_c": self.outside_temp_c,
        }


@dataclass
class Signal:
    """What one sensor plugin noticed. Every field is a guess.

    energy: 0.0 (drained) to 1.0 (buzzing), or None if this plugin can't tell.
    mood: scores for any of MOODS, 0..1. Missing moods mean "no opinion".
    confidence: how much to trust this plugin right now, 0..1.
    notes: short plain words, e.g. "smiling", "quiet voice".
    """

    source: str
    energy: float | None = None
    mood: dict[str, float] = field(default_factory=dict)
    confidence: float = 0.5
    notes: list[str] = field(default_factory=list)


@dataclass
class Reading:
    """Vibesetter's best guess about how you are, in plain words."""

    energy: str  # low / medium / high
    energy_score: float  # 0..1
    mood: str  # calm / happy / tense / sad
    confidence: float  # 0..1
    summary: str  # "Looks tired and quiet. Long day out."
    sources: list[str]
    notes: list[str]
    context: Context

    @property
    def situation(self) -> str:
        """Key used to remember corrections: mood/energy/part of day."""
        return f"{self.mood}/{self.energy}/{self.context.part_of_day}"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["context"] = self.context.to_dict()
        d["situation"] = self.situation
        return d


@dataclass
class Vibe:
    """What the home should feel like."""

    light_color: str  # hex, e.g. "#ffb36b"
    brightness: int  # 0..100
    music_style: str  # e.g. "soft piano"
    music_volume: int  # 0..100
    temperature_c: float
    reason: str = ""
    decided_by: str = "rules"
    learned: list[str] = field(default_factory=list)  # fields taken from your past changes

    def to_dict(self) -> dict:
        return asdict(self)

    def settings(self) -> dict:
        return {k: getattr(self, k) for k in VIBE_FIELDS}
