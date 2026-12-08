"""Webcam signal: face, smile, open eyes, and how much you move.

Privacy: frames live in memory for a few seconds, get turned into a few numbers,
and are thrown away. Nothing is written to disk or sent anywhere.

Uses OpenCV's built-in face/smile/eye detectors (no downloads, no cloud).
If DeepFace is installed and `use_deepface = true`, it also asks DeepFace for
a facial expression (runs on this machine; first run downloads its model weights).
"""

from __future__ import annotations

import time

import cv2  # pip install '.[camera]'
import numpy as np

from ..models import Arrival, Signal

_DEEPFACE_TO_MOOD = {
    "happy": "happy", "surprise": "happy", "neutral": "calm",
    "sad": "sad", "angry": "tense", "fear": "tense", "disgust": "tense",
}


class CameraReader:
    name = "camera"

    def __init__(self, device: int = 0, seconds: float = 3.0, use_deepface: bool = False):
        self.device = device
        self.seconds = seconds
        self.use_deepface = use_deepface
        base = cv2.data.haarcascades
        self.face = cv2.CascadeClassifier(base + "haarcascade_frontalface_default.xml")
        self.smile = cv2.CascadeClassifier(base + "haarcascade_smile.xml")
        self.eyes = cv2.CascadeClassifier(base + "haarcascade_eye.xml")

    def read(self, arrival: Arrival) -> Signal | None:
        cap = cv2.VideoCapture(self.device)
        if not cap.isOpened():
            return None
        stats = FrameStats()
        expressions: list[str] = []
        try:
            end = time.time() + self.seconds
            n = 0
            while time.time() < end:
                ok, frame = cap.read()
                if not ok:
                    break
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                stats.add(gray, self._faces(gray))
                if self.use_deepface and n % 10 == 0:
                    expr = _deepface_expression(frame)
                    if expr:
                        expressions.append(expr)
                n += 1
                del frame, gray  # never kept
        finally:
            cap.release()
        return stats.to_signal(expressions)

    def _faces(self, gray) -> list[dict]:
        out = []
        for (x, y, w, h) in self.face.detectMultiScale(gray, 1.2, 5, minSize=(60, 60)):
            roi = gray[y:y + h, x:x + w]
            lower = roi[h // 2:, :]
            upper = roi[: h // 2, :]
            smiling = len(self.smile.detectMultiScale(lower, 1.7, 20)) > 0
            eyes_open = len(self.eyes.detectMultiScale(upper, 1.1, 8)) >= 1
            out.append({"box": (int(x), int(y), int(w), int(h)), "smiling": smiling, "eyes_open": eyes_open})
        return out


class FrameStats:
    """Turns a stream of frames into a handful of numbers. Kept separate so it can be tested."""

    def __init__(self):
        self.frames = 0
        self.with_face = 0
        self.smiles = 0
        self.eyes_open = 0
        self.motion: list[float] = []
        self._prev = None

    def add(self, gray, faces: list[dict]):
        self.frames += 1
        small = cv2.resize(gray, (64, 48)).astype(np.float32)
        if self._prev is not None:
            self.motion.append(float(np.mean(np.abs(small - self._prev))) / 255.0)
        self._prev = small
        if faces:
            f = max(faces, key=lambda f: f["box"][2] * f["box"][3])
            self.with_face += 1
            self.smiles += f["smiling"]
            self.eyes_open += f["eyes_open"]

    def to_signal(self, expressions: list[str] | None = None) -> Signal | None:
        if self.frames == 0 or self.with_face < max(2, self.frames * 0.2):
            return None  # nobody in view; say nothing rather than guess
        smile_rate = self.smiles / self.with_face
        eyes_rate = self.eyes_open / self.with_face
        motion = float(np.mean(self.motion)) if self.motion else 0.0
        movement = min(1.0, motion * 25)  # ~0.04 average pixel change = lots of movement

        energy = 0.25 + 0.4 * movement + 0.35 * eyes_rate * 0.8 + 0.1 * smile_rate
        mood = {"calm": 0.4}
        notes = []
        if smile_rate > 0.35:
            mood["happy"] = 0.5 + 0.5 * smile_rate
            notes.append("smiling")
        if eyes_rate < 0.4:
            energy -= 0.15
            notes.append("heavy eyes")
        if movement > 0.6:
            notes.append("moving a lot")
        elif movement < 0.15:
            notes.append("very still")
        if expressions:
            for e in expressions:
                m = _DEEPFACE_TO_MOOD.get(e)
                if m:
                    mood[m] = mood.get(m, 0) + 1.0 / len(expressions)
            notes.append(f"face looks {max(set(expressions), key=expressions.count)}")
        conf = 0.35 + 0.25 * (self.with_face / self.frames) + (0.2 if expressions else 0.0)
        return Signal("camera", energy=max(0.0, min(1.0, energy)), mood=mood,
                      confidence=round(conf, 2), notes=notes)


def _deepface_expression(frame) -> str | None:
    try:
        from deepface import DeepFace  # optional, heavy
    except ImportError:
        return None
    try:
        res = DeepFace.analyze(frame, actions=["emotion"], enforce_detection=False, silent=True)
        res = res[0] if isinstance(res, list) else res
        return res.get("dominant_emotion")
    except Exception:
        return None
