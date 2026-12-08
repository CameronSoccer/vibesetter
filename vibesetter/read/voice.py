"""Microphone signal: how loud and how lively your voice is. Never the words.

Privacy: a few seconds of sound stays in memory, becomes three numbers
(loudness, pitch, pitch variety), and is thrown away. No speech-to-text,
nothing saved, nothing sent.
"""

from __future__ import annotations

import numpy as np
import sounddevice as sd  # pip install '.[voice]'

from ..models import Arrival, Signal

RATE = 16000


class VoiceReader:
    name = "voice"

    def __init__(self, seconds: float = 4.0):
        self.seconds = seconds

    def read(self, arrival: Arrival) -> Signal | None:
        audio = sd.rec(int(self.seconds * RATE), samplerate=RATE, channels=1, dtype="float32")
        sd.wait()
        try:
            return analyze(audio[:, 0], RATE)
        finally:
            del audio


def analyze(samples: np.ndarray, rate: int = RATE) -> Signal | None:
    """Loudness + pitch from raw samples. Pure function, so it's easy to test."""
    frame = int(0.03 * rate)
    n = len(samples) // frame
    if n < 5:
        return None
    frames = samples[: n * frame].reshape(n, frame)
    rms = np.sqrt(np.mean(frames ** 2, axis=1)) + 1e-9
    db = 20 * np.log10(rms)
    floor = float(np.percentile(db, 10))
    # Talking = louder than the room's background hum (and louder than near-silence).
    threshold = -50.0 if float(db.max()) - floor < 6 else max(-50.0, floor + 6)
    voiced = db > threshold
    if voiced.sum() < 4:
        return None  # silence: nobody talking
    loud = float(np.mean(db[voiced]))  # roughly -45 (soft) .. -10 (loud)
    pitches = [p for p in (_pitch(f, rate) for f in frames[voiced]) if p]
    variety = float(np.std(pitches) / np.mean(pitches)) if len(pitches) > 3 else 0.0

    loudness = min(1.0, max(0.0, (loud + 45) / 35))
    liveliness = min(1.0, variety / 0.25)
    energy = 0.15 + 0.5 * loudness + 0.35 * liveliness
    mood: dict[str, float] = {}
    notes = []
    if loudness < 0.3:
        notes.append("quiet voice")
    elif loudness > 0.75:
        notes.append("loud voice")
    if liveliness > 0.6:
        mood["happy"] = 0.5
        notes.append("lively voice")
    elif liveliness < 0.2:
        mood["calm"] = 0.3
        mood["sad"] = 0.2 if loudness < 0.3 else 0.0
        notes.append("flat voice")
    if loudness > 0.7 and liveliness < 0.35:
        mood["tense"] = 0.5
    return Signal("voice", energy=round(min(1.0, energy), 2), mood=mood, confidence=0.35, notes=notes)


def _pitch(frame: np.ndarray, rate: int) -> float | None:
    """Very small autocorrelation pitch finder for 70-400 Hz voices."""
    frame = frame - frame.mean()
    corr = np.correlate(frame, frame, mode="full")[len(frame) - 1:]
    lo, hi = int(rate / 400), int(rate / 70)
    if hi >= len(corr) or corr[0] <= 0:
        return None
    lag = lo + int(np.argmax(corr[lo:hi]))
    if corr[lag] / corr[0] < 0.3:
        return None
    return rate / lag
