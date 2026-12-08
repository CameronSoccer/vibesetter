"""Context signal: time, day, how long you were out, and (optionally) the weather.

Weather comes from your own Home Assistant weather entity, never a web call from Vibesetter.
"""

from __future__ import annotations

from datetime import datetime

from ..models import Arrival, Context

_WEATHER_WORDS = {
    "rainy": "rainy", "pouring": "rainy", "lightning-rainy": "stormy", "lightning": "stormy",
    "snowy": "snowy", "snowy-rainy": "snowy", "sunny": "sunny", "clear-night": "clear",
    "cloudy": "cloudy", "partlycloudy": "cloudy", "fog": "foggy", "windy": "windy",
}


class ContextReader:
    name = "context"

    def __init__(self, ha=None, weather_entity: str = "", weather_override: str | None = None):
        self.ha = ha
        self.weather_entity = weather_entity
        self.weather_override = weather_override

    def read(self, arrival: Arrival, now: datetime | None = None) -> Context:
        weather, temp = self.weather_override, None
        if weather is None and self.ha and self.weather_entity:
            try:
                st = self.ha.get_state(self.weather_entity)
                weather = _WEATHER_WORDS.get(st.get("state"), st.get("state"))
                temp = st.get("attributes", {}).get("temperature")
            except Exception:
                weather = None
        return Context(
            now=now or arrival.at,
            minutes_away=arrival.minutes_away,
            weather=weather,
            outside_temp_c=temp,
        )
