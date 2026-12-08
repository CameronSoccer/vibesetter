"""Tests for the de-identified visit log, the 'what it learned' view, and off-by-default sharing."""

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from vibesetter.decide import RulesDecider
from vibesetter.insights import direction, learned_sentences, summary_numbers
from vibesetter.learn import EVENT_SCHEMA, Memory
from vibesetter.sharing import Sharing

from .test_decide_learn import reading_for

MON = datetime(2026, 12, 7, 19, 0)  # Monday evening
SAT = datetime(2026, 12, 12, 19, 0)  # Saturday evening

ALLOWED_TOP = {"schema", "visit", "time", "weekday", "is_weekend", "part_of_day", "minutes_away", "weather",
               "reading", "vibe", "corrected", "corrections"}


def visit(mem, scenario, at, changes=()):
    r = reading_for(scenario, now=at)
    mem.start_session(r, RulesDecider(21).decide(r), at=at)
    for i, (field, value) in enumerate(changes):
        mem.record_change(field, value, now=at + timedelta(minutes=1 + i))


class VisitLogTests(unittest.TestCase):
    def setUp(self):
        self.mem = Memory(":memory:")

    def test_one_event_per_visit_with_corrections(self):
        visit(self.mem, "tired", MON, [("brightness", 15)])
        visit(self.mem, "happy", SAT)
        ev = self.mem.visit_events()
        self.assertEqual(len(ev), 2)
        self.assertEqual(ev[0]["schema"], EVENT_SCHEMA)
        self.assertTrue(ev[0]["corrected"])
        self.assertEqual(ev[0]["corrections"][0]["field"], "brightness")
        self.assertEqual(ev[0]["corrections"][0]["to"], 15)
        self.assertEqual(ev[0]["corrections"][0]["after_seconds"], 60)
        self.assertFalse(ev[1]["corrected"])
        self.assertTrue(ev[1]["is_weekend"])
        self.assertEqual(ev[0]["reading"]["signals"], ["simulated", "context"])

    def test_only_numbers_and_labels(self):
        """No free text (summary, notes, reason), no person, no media in the log."""
        visit(self.mem, "tired", MON, [("music_style", "warm jazz")])
        ev = self.mem.visit_events()[0]
        self.assertEqual(set(ev), ALLOWED_TOP)
        self.assertEqual(set(ev["reading"]), {"energy", "energy_score", "mood", "confidence", "signals"})
        self.assertNotIn("reason", ev["vibe"])
        text = json.dumps(ev).lower()
        for banned in ("summary", "notes", "heavy eyes", "slow walk", "person", "frame", "audio", "face", "voice"):
            self.assertNotIn(banned, text)


class LearnedViewTests(unittest.TestCase):
    def test_tired_weekday_pattern(self):
        mem = Memory(":memory:")
        visit(mem, "tired", MON, [("light_color", "#ff8040"), ("brightness", 15)])
        visit(mem, "tired", MON + timedelta(days=1), [("brightness", 10)])
        lines = learned_sentences(mem.visit_events())
        self.assertIn("When you look tired on weekdays, you turn the lights down (every time).", lines)
        self.assertIn("When you look tired on weekdays, you make the lights warmer (1 of 2 times).", lines)

    def test_weekend_kept_apart(self):
        mem = Memory(":memory:")
        visit(mem, "stressed", SAT, [("music_style", "silence")])
        self.assertEqual(learned_sentences(mem.visit_events()),
                         ["When you seem stressed on weekends, you turn the music off (once so far)."])

    def test_nothing_learned_without_corrections(self):
        mem = Memory(":memory:")
        visit(mem, "happy", MON)
        self.assertEqual(learned_sentences(mem.visit_events()), [])
        self.assertEqual(summary_numbers(mem.visit_events()), {"visits": 1, "corrected": 0, "kept_as_is": 1})

    def test_directions(self):
        self.assertEqual(direction("light_color", "#ffffff", "#ff8040"), "make the lights warmer")
        self.assertEqual(direction("light_color", "#ffb46b", "#8090ff"), "make the lights cooler")
        self.assertIsNone(direction("light_color", "#ffb46b", "#ffb06a"))
        self.assertEqual(direction("temperature_c", 21.0, 22.0), "make it warmer")


class SharingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mem = Memory(":memory:")
        self.sh = Sharing(self.mem, self.tmp.name)
        visit(self.mem, "tired", MON, [("brightness", 15)])

    def tearDown(self):
        self.tmp.cleanup()

    def test_off_by_default_and_not_yet_asked(self):
        self.assertFalse(self.sh.enabled)
        self.assertFalse(self.sh.asked)
        self.assertIsNone(self.sh.write())
        self.assertFalse(self.sh.path.exists())

    def test_saying_no_counts_as_asked_and_writes_nothing(self):
        self.sh.set_enabled(False)
        self.assertTrue(self.sh.asked)
        self.assertFalse(self.sh.path.exists())

    def test_on_writes_jsonl_one_line_per_visit(self):
        self.sh.set_enabled(True)
        visit(self.mem, "happy", SAT)
        self.sh.write()
        lines = Path(self.sh.path).read_text().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(json.loads(lines[0])["schema"], EVENT_SCHEMA)

    def test_turning_off_deletes_the_file(self):
        self.sh.set_enabled(True)
        self.assertTrue(self.sh.path.exists())
        self.sh.set_enabled(False)
        self.assertFalse(self.sh.path.exists())
        self.assertTrue(self.sh.asked)

    def test_choice_survives_restart(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "m.sqlite3"
            Sharing(Memory(db), d).set_enabled(True)
            self.assertTrue(Sharing(Memory(db), d).enabled)


if __name__ == "__main__":
    unittest.main()
