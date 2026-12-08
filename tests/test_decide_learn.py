"""Tests for reading, deciding and learning. Run: python -m unittest -v"""

import json
import threading
import unittest
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from vibesetter.config import DEFAULTS, _merge
from vibesetter.decide import (MUSIC_STYLES, OllamaDecider, RulesDecider, apply_learning, make_decider,
                               parse_vibe)
from vibesetter.learn import Memory
from vibesetter.models import Arrival, Context, Signal
from vibesetter.pipeline import Vibesetter
from vibesetter.read import combine, read_person
from vibesetter.read.simulated import SimulatedReader
from vibesetter.rooms import FakeRoom, c_to_unit, diff_changes, unit_to_c

EVENING = datetime(2026, 12, 7, 19, 0)  # a Monday evening


def reading_for(scenario, now=EVENING, minutes_away=540):
    return read_person(Arrival(scenario=scenario, at=now, minutes_away=minutes_away), [SimulatedReader()], now=now)


def cfg(**over):
    return _merge(DEFAULTS, over)


class ReadTests(unittest.TestCase):
    def test_tired_reads_low_energy(self):
        r = reading_for("tired")
        self.assertEqual(r.energy, "low")
        self.assertEqual(r.mood, "calm")
        self.assertIn("long day out", r.summary.lower())

    def test_stressed_reads_tense(self):
        self.assertEqual(reading_for("stressed").mood, "tense")

    def test_happy_reads_happy(self):
        r = reading_for("happy", minutes_away=60)
        self.assertEqual(r.mood, "happy")
        self.assertGreater(r.confidence, 0.5)

    def test_no_person_signals_still_works_with_low_confidence(self):
        r = read_person(Arrival(at=EVENING), [], now=EVENING)
        self.assertLess(r.confidence, 0.3)
        self.assertIn("guessing", r.summary.lower())

    def test_broken_sensor_is_skipped(self):
        class Broken:
            name = "broken"

            def read(self, arrival):
                raise RuntimeError("camera unplugged")

        r = read_person(Arrival(scenario="happy", at=EVENING), [Broken(), SimulatedReader()], now=EVENING)
        self.assertEqual(r.mood, "happy")
        self.assertNotIn("broken", r.sources)

    def test_confidence_weighting(self):
        ctx = Context(now=EVENING)
        strong = Signal("a", energy=0.9, mood={"happy": 1}, confidence=0.9)
        weak = Signal("b", energy=0.1, mood={"sad": 1}, confidence=0.1)
        r = combine([strong, weak], ctx)
        self.assertEqual(r.mood, "happy")
        self.assertEqual(r.energy, "high")


class RulesTests(unittest.TestCase):
    def test_tired_gets_dim_warm_quiet(self):
        v = RulesDecider(21).decide(reading_for("tired"))
        self.assertLessEqual(v.brightness, 50)
        self.assertLessEqual(v.music_volume, 25)
        self.assertGreaterEqual(v.temperature_c, 21)
        self.assertIn(v.music_style, MUSIC_STYLES)

    def test_wired_gets_brighter_than_tired(self):
        d = RulesDecider(21)
        self.assertGreater(d.decide(reading_for("wired")).brightness, d.decide(reading_for("tired")).brightness)

    def test_night_is_dimmer(self):
        d = RulesDecider(21)
        eve = d.decide(reading_for("calm", now=EVENING))
        night = d.decide(reading_for("calm", now=EVENING.replace(hour=23)))
        self.assertLess(night.brightness, eve.brightness)

    def test_every_mood_energy_has_a_vibe(self):
        d = RulesDecider(21)
        for s in ("tired", "stressed", "happy", "sad", "wired", "calm"):
            for h in (7, 13, 19, 1):
                v = d.decide(reading_for(s, now=EVENING.replace(hour=h)))
                self.assertTrue(0 <= v.brightness <= 100)
                self.assertTrue(v.reason)


class ParseVibeTests(unittest.TestCase):
    def test_clamps_wild_numbers(self):
        v = parse_vibe(json.dumps({"light_color": "#FFAA00", "brightness": 400, "music_style": "Soft Piano",
                                   "music_volume": 99, "temperature_c": 35, "reason": "You need rest."}), 21)
        self.assertEqual(v.brightness, 100)
        self.assertEqual(v.music_volume, 60)
        self.assertEqual(v.temperature_c, 23.5)
        self.assertEqual(v.light_color, "#ffaa00")
        self.assertEqual(v.music_style, "soft piano")

    def test_dim_gray_becomes_white(self):
        v = parse_vibe(json.dumps({"light_color": "#404040", "brightness": 5, "music_style": "ambient",
                                   "music_volume": 5, "temperature_c": 21}), 21)
        self.assertEqual(v.light_color, "#ffffff")

    def test_rejects_bad_color(self):
        with self.assertRaises(ValueError):
            parse_vibe(json.dumps({"light_color": "orange", "brightness": 5, "music_style": "ambient",
                                   "music_volume": 5, "temperature_c": 21}), 21)

    def test_color_with_extra_words_is_accepted(self):
        v = parse_vibe(json.dumps({"light_color": "#ffd700 warm", "brightness": 5, "music_style": "ambient",
                                   "music_volume": 5, "temperature_c": 21}), 21)
        self.assertEqual(v.light_color, "#ffd700")

    def test_unknown_style_snaps_to_a_known_one(self):
        v = parse_vibe(json.dumps({"light_color": "#ffffff", "brightness": 5, "music_style": "chill lo-fi beats mix",
                                   "music_volume": 5, "temperature_c": 21}), 21)
        self.assertEqual(v.music_style, "lo-fi beats")


class FakeOllama:
    """A pretend Ollama server so tests don't need a real model."""

    def __init__(self, reply):
        self.reply = reply
        self.prompts = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self._send({"models": [{"name": "testmodel:latest"}]})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.prompts.append(body["messages"][0]["content"])
                self._send({"message": {"content": outer.reply}})

            def _send(self, obj):
                b = json.dumps(obj).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()


class OllamaTests(unittest.TestCase):
    def test_uses_model_answer_and_sends_corrections(self):
        srv = FakeOllama(json.dumps({"light_color": "#112233", "brightness": 33, "music_style": "ambient",
                                     "music_volume": 10, "temperature_c": 21.5, "reason": "You seem tense."}))
        try:
            d = OllamaDecider(srv.url, "testmodel", 21, 5)
            self.assertTrue(d.available())
            v = d.decide(reading_for("stressed"), "- when tense: changed brightness from 45 to 20")
            self.assertEqual(v.light_color, "#55aaff")  # same hue, full strength
            self.assertEqual(v.decided_by, "ollama:testmodel")
            self.assertIn("changed brightness from 45 to 20", srv.prompts[0])
        finally:
            srv.close()

    def test_falls_back_to_rules_on_garbage(self):
        srv = FakeOllama("sorry, I can't do JSON")
        try:
            v = OllamaDecider(srv.url, "testmodel", 21, 5).decide(reading_for("tired"))
            self.assertTrue(v.decided_by.startswith("rules"))
        finally:
            srv.close()

    def test_falls_back_when_ollama_not_running(self):
        c = cfg(decide={"use_ollama": True, "ollama_url": "http://127.0.0.1:9", "model": "x", "timeout_seconds": 1})
        self.assertIsInstance(make_decider(c), RulesDecider)


class LearnTests(unittest.TestCase):
    def setUp(self):
        self.mem = Memory(":memory:", window_minutes=10)
        self.t0 = datetime(2026, 12, 7, 19, 0)

    def _session(self, scenario="tired", now=None):
        r = reading_for(scenario, now=now or self.t0)
        v = RulesDecider(21).decide(r)
        self.mem.start_session(r, v, at=now or self.t0)
        return r, v

    def test_change_inside_window_is_learned(self):
        self._session()
        self.assertTrue(self.mem.record_change("brightness", 15, now=self.t0 + timedelta(minutes=3)))
        self.assertEqual(self.mem.count()["corrections"], 1)

    def test_change_after_window_is_ignored(self):
        self._session()
        self.assertFalse(self.mem.record_change("brightness", 15, now=self.t0 + timedelta(minutes=11)))
        self.assertEqual(self.mem.count()["corrections"], 0)

    def test_same_value_is_not_a_correction(self):
        _, v = self._session()
        self.assertFalse(self.mem.record_change("brightness", v.brightness, now=self.t0))

    def test_unknown_field_is_ignored(self):
        self._session()
        self.assertFalse(self.mem.record_change("television", "on", now=self.t0))

    def test_next_time_uses_the_correction(self):
        self._session()
        self.mem.record_change("music_style", "warm jazz", now=self.t0 + timedelta(minutes=1))
        self.mem.record_change("brightness", 15, now=self.t0 + timedelta(minutes=2))
        # Next evening, same feeling
        r2 = reading_for("tired", now=self.t0 + timedelta(days=1))
        v2 = apply_learning(RulesDecider(21).decide(r2), r2, self.mem)
        self.assertEqual(v2.music_style, "warm jazz")
        self.assertEqual(v2.brightness, 15)
        self.assertEqual(set(v2.learned), {"music_style", "brightness"})
        self.assertIn("last time for: brightness, music.", v2.reason)

    def test_credit_learning_even_if_ai_already_matched(self):
        self._session()
        self.mem.record_change("music_style", "ambient", now=self.t0)
        r2 = reading_for("tired")
        v = RulesDecider(21).decide(r2)
        v.music_style = "ambient"  # the AI already followed the hint
        self.assertEqual(apply_learning(v, r2, self.mem).learned, ["music_style"])

    def test_correction_does_not_leak_to_other_moods(self):
        self._session("tired")
        self.mem.record_change("music_style", "upbeat funk", now=self.t0)
        r = reading_for("stressed")
        v = apply_learning(RulesDecider(21).decide(r), r, self.mem)
        self.assertNotEqual(v.music_style, "upbeat funk")
        self.assertEqual(v.learned, [])

    def test_same_mood_other_time_of_day_still_helps(self):
        self._session("tired", now=self.t0)  # evening
        self.mem.record_change("temperature_c", 23.0, now=self.t0)
        r = reading_for("tired", now=self.t0.replace(hour=13))  # afternoon
        v = apply_learning(RulesDecider(21).decide(r), r, self.mem)
        self.assertEqual(v.temperature_c, 23.0)

    def test_exact_situation_beats_loose_match(self):
        self._session("tired", now=self.t0.replace(hour=13))
        self.mem.record_change("brightness", 70, now=self.t0.replace(hour=13))
        self._session("tired", now=self.t0)
        self.mem.record_change("brightness", 10, now=self.t0)
        afternoon = reading_for("tired", now=self.t0.replace(hour=13) + timedelta(days=1))
        self.assertEqual(self.mem.preferences(afternoon)["brightness"], 70)

    def test_newest_correction_wins(self):
        self._session()
        self.mem.record_change("brightness", 30, now=self.t0)
        self.mem.record_change("brightness", 12, now=self.t0)
        self.assertEqual(self.mem.preferences(reading_for("tired"))["brightness"], 12)

    def test_corrections_text_for_llm(self):
        self._session()
        self.mem.record_change("brightness", 15, now=self.t0)
        self.assertIn("changed brightness", self.mem.corrections_text())

    def test_forget_all(self):
        self._session()
        self.mem.record_change("brightness", 15, now=self.t0)
        self.mem.forget_all()
        self.assertEqual(self.mem.count(), {"arrivals": 0, "corrections": 0})


class PipelineTests(unittest.TestCase):
    def test_full_loop_in_fake_room(self):
        c = cfg(decide={"use_ollama": False})
        vs = Vibesetter(c, decider=RulesDecider(21), memory=Memory(":memory:"), room=FakeRoom(),
                        readers=[SimulatedReader()])
        v1 = vs.arrive(Arrival(scenario="tired", minutes_away=540), now=EVENING)
        self.assertEqual(vs.room.state["brightness"], v1.brightness)
        self.assertEqual(vs.status, "set")
        self.assertTrue(vs.change("light_color", "#ff0000"))
        v2 = vs.arrive(Arrival(scenario="tired", minutes_away=540), now=EVENING)
        self.assertEqual(v2.light_color, "#ff0000")
        self.assertEqual(vs.room.state["light_color"], "#ff0000")


class HomeHelpersTests(unittest.TestCase):
    def test_unit_round_trip(self):
        self.assertEqual(c_to_unit(21.0, "F"), 70)
        self.assertAlmostEqual(unit_to_c(70, "F"), 21.1, places=1)
        self.assertEqual(c_to_unit(21.0, "C"), 21.0)

    def test_diff_ignores_device_rounding(self):
        set_to = {"brightness": 40, "light_color": "#ffb46b", "temperature_c": 21.0, "music_volume": 20}
        self.assertEqual(diff_changes(set_to, {"brightness": 41, "light_color": "#feb36a",
                                               "temperature_c": 21.1, "music_volume": 21}), {})
        self.assertEqual(diff_changes(set_to, {"brightness": 10, "light_color": "#0000ff"}),
                         {"brightness": 10, "light_color": "#0000ff"})


if __name__ == "__main__":
    unittest.main()


class FakeHA:
    def __init__(self):
        self.calls = []
        self.people = [{"entity_id": "person.alex", "state": "not_home",
                        "last_changed": "2026-12-07T09:00:00+00:00", "attributes": {"friendly_name": "Alex"}}]

    def call(self, domain, service, **data):
        self.calls.append((domain, service, data))

    def states(self):
        return self.people

    def get_state(self, eid):
        return {"state": "on", "attributes": {"brightness": 51, "rgb_color": [0, 0, 255], "temperature": 72,
                                              "volume_level": 0.2}}


class HomeAssistantOutputTests(unittest.TestCase):
    def test_vibe_becomes_service_calls(self):
        from vibesetter.models import Vibe
        from vibesetter.rooms import HomeAssistantRoom

        ha = FakeHA()
        c = cfg(home_assistant={"lights": ["light.lr"], "climate": "climate.t", "media_player": "media_player.s"})
        room = HomeAssistantRoom(ha, c)
        errors = room.apply(Vibe("#ffb46b", 40, "soft piano", 20, 21.0))
        self.assertEqual(errors, [])
        names = [(d, s) for d, s, _ in ha.calls]
        self.assertIn(("light", "turn_on"), names)
        self.assertIn(("climate", "set_temperature"), names)
        self.assertIn(("music_assistant", "play_media"), names)
        light = next(d for dom, s, d in ha.calls if dom == "light")
        self.assertEqual(light["rgb_color"], [255, 180, 107])
        self.assertEqual(light["brightness_pct"], 40)
        temp = next(d for dom, s, d in ha.calls if dom == "climate")
        self.assertEqual(temp["temperature"], 70)  # F by default
        back = room.read_back()
        self.assertEqual(back["brightness"], 20)
        self.assertEqual(back["light_color"], "#0000ff")
        self.assertEqual(back["music_volume"], 20)

    def test_arrival_detected_when_person_turns_home(self):
        from vibesetter.arrive import HomeAssistantArrivals

        ha = FakeHA()
        watcher = HomeAssistantArrivals(ha)
        self.assertEqual(watcher.check(), [])
        ha.people = [dict(ha.people[0], state="home")]
        got = watcher.check()
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0].person, "Alex")
        self.assertGreater(got[0].minutes_away, 0)
