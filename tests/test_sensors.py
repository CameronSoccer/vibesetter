"""Sensor math tests with synthetic data (no real camera or mic). Skipped if extras aren't installed."""

import unittest

try:
    import numpy as np
except ImportError:  # core install has no numpy
    np = None


@unittest.skipIf(np is None, "numpy not installed")
class VoiceAnalyzeTests(unittest.TestCase):
    def setUp(self):
        try:
            from vibesetter.read import voice
        except (ImportError, OSError):
            self.skipTest("sounddevice not installed")
        self.analyze = voice.analyze

    def tone(self, hz, amp, seconds=2.0, wobble=0.0, rate=16000):
        t = np.arange(int(seconds * rate)) / rate
        f = hz * (1 + wobble * np.sin(2 * np.pi * 1.5 * t))
        return (amp * np.sin(2 * np.pi * np.cumsum(f) / rate)).astype(np.float32)

    def test_silence_says_nothing(self):
        self.assertIsNone(self.analyze(np.zeros(32000, dtype=np.float32)))

    def test_loud_lively_voice_is_higher_energy_than_quiet_flat(self):
        lively = self.analyze(self.tone(200, 0.5, wobble=0.3))
        flat = self.analyze(self.tone(120, 0.01))
        self.assertGreater(lively.energy, flat.energy)
        self.assertIn("quiet voice", flat.notes)


@unittest.skipIf(np is None, "numpy not installed")
class CameraStatsTests(unittest.TestCase):
    def setUp(self):
        try:
            from vibesetter.read.camera import FrameStats
        except ImportError:
            self.skipTest("opencv not installed")
        self.FrameStats = FrameStats

    def test_no_face_says_nothing(self):
        st = self.FrameStats()
        for _ in range(10):
            st.add(np.zeros((480, 640), dtype=np.uint8), [])
        self.assertIsNone(st.to_signal())

    def test_smiling_face_reads_happy(self):
        st = self.FrameStats()
        face = {"box": (100, 100, 200, 200), "smiling": True, "eyes_open": True}
        for i in range(10):
            st.add(np.full((480, 640), (i * 20) % 255, dtype=np.uint8), [face])
        s = st.to_signal()
        self.assertIn("smiling", s.notes)
        self.assertGreater(s.mood.get("happy", 0), s.mood.get("calm", 0))

    def test_still_heavy_eyes_is_low_energy(self):
        st = self.FrameStats()
        face = {"box": (100, 100, 200, 200), "smiling": False, "eyes_open": False}
        for _ in range(10):
            st.add(np.zeros((480, 640), dtype=np.uint8), [face])
        s = st.to_signal()
        self.assertLess(s.energy, 0.38)
        self.assertIn("heavy eyes", s.notes)


if __name__ == "__main__":
    unittest.main()
