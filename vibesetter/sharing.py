"""Sharing the visit log. OFF by default.

When you turn it on, Vibesetter keeps one file up to date: `visits.jsonl` in your
export folder. One line per visit, de-identified (see docs/data-format.md).
It does not send that file anywhere. You choose whether to send it to anyone.
Turning sharing off deletes the file.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

ENABLED = "sharing.enabled"
ASKED = "sharing.asked"


class Sharing:
    def __init__(self, memory, export_dir: str | os.PathLike):
        self.memory = memory
        self.path = Path(os.path.expanduser(str(export_dir))) / "visits.jsonl"

    @property
    def enabled(self) -> bool:
        return bool(self.memory.get_setting(ENABLED, False))

    @property
    def asked(self) -> bool:
        return bool(self.memory.get_setting(ASKED, False))

    def set_enabled(self, on: bool) -> None:
        """The person's answer. Also counts as having been asked, so we never ask again."""
        self.memory.set_setting(ENABLED, bool(on))
        self.memory.set_setting(ASKED, True)
        if on:
            self.write()
        else:
            self.delete_file()

    def write(self) -> Path | None:
        """Rewrite the export file from the visit log. Does nothing while sharing is off."""
        if not self.enabled:
            return None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            for event in self.memory.visit_events():
                f.write(json.dumps(event, sort_keys=True) + "\n")
        tmp.replace(self.path)
        return self.path

    def delete_file(self) -> None:
        self.path.unlink(missing_ok=True)

    def status(self) -> dict:
        return {"enabled": self.enabled, "asked": self.asked, "file": str(self.path),
                "file_exists": self.path.exists()}
