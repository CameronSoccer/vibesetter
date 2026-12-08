"""Tiny Home Assistant REST client (standard library only).

Talks only to the Home Assistant URL in your config, usually on your home network.
"""

from __future__ import annotations

import json
import urllib.request


class HomeAssistant:
    def __init__(self, url: str, token: str, timeout: float = 10):
        if not token:
            raise ValueError("Home Assistant needs a long-lived access token (set HA_TOKEN).")
        self.url = url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def _req(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            self.url + path, data=data, method=method,
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            raw = r.read()
        return json.loads(raw) if raw else None

    def ping(self) -> bool:
        try:
            return bool(self._req("GET", "/api/"))
        except Exception:
            return False

    def states(self) -> list[dict]:
        return self._req("GET", "/api/states")

    def get_state(self, entity_id: str) -> dict:
        return self._req("GET", f"/api/states/{entity_id}")

    def call(self, domain: str, service: str, **data):
        return self._req("POST", f"/api/services/{domain}/{service}", data)
