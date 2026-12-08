"""Step 1: Arrive. Notice when someone gets home.

Demo: the web page's "I just got home" button makes a simulated Arrival.
Real: watch Home Assistant `person.*` entities flip to "home".
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

from .models import Arrival

log = logging.getLogger(__name__)


class HomeAssistantArrivals:
    def __init__(self, ha, people: list[str] | None = None, poll_seconds: float = 5):
        self.ha = ha
        self.people = people or []
        self.poll = poll_seconds
        self.last: dict[str, dict] = {}

    def _people_states(self) -> dict[str, dict]:
        out = {}
        for st in self.ha.states():
            eid = st["entity_id"]
            if eid.startswith("person.") and (not self.people or eid in self.people):
                out[eid] = st
        return out

    def check(self) -> list[Arrival]:
        """One poll. Returns anyone who just switched to home."""
        arrivals = []
        now_states = self._people_states()
        for eid, st in now_states.items():
            prev = self.last.get(eid)
            if prev and prev["state"] != "home" and st["state"] == "home":
                arrivals.append(Arrival(
                    person=st.get("attributes", {}).get("friendly_name", eid),
                    minutes_away=_minutes_since(prev.get("last_changed")),
                    source="home_assistant",
                ))
        self.last = now_states
        return arrivals

    def watch(self, on_arrival):
        log.info("Watching Home Assistant for people coming home...")
        self.check()  # first poll only learns the current state
        while True:
            time.sleep(self.poll)
            try:
                for a in self.check():
                    log.info("%s got home.", a.person)
                    on_arrival(a)
            except Exception as e:
                log.warning("Couldn't reach Home Assistant: %s", e)


def _minutes_since(iso: str | None) -> float | None:
    if not iso:
        return None
    try:
        t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return round((datetime.now(timezone.utc) - t).total_seconds() / 60, 1)
    except ValueError:
        return None
