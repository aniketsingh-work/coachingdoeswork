"""Non-blocking offline audio coach (TTS + synthesized chimes) with cooldown gating."""

from __future__ import annotations

import queue
import sys
import threading
import time
from dataclasses import dataclass
from typing import Any


FLAG_MESSAGES: dict[str, str] = {
    "HIP_SAG": "Keep your core tight, don't let your hips sag",
    "HIP_PIKE": "Lower your hips into a straight plank",
    "ASYMMETRY": "Push evenly with both arms",
    "SHALLOW_DEPTH": "Go lower, bend elbows to ninety degrees",
    "NO_LOCKOUT": "Lock out fully at the top",
    "KIPPING_SWAY": "Control the swing, keep your legs still",
    "INCOMPLETE_PULL": "Pull higher until your shoulders clear the bar",
}


@dataclass
class TranscriptEntry:
    timestamp_sec: float
    text: str


class AudioCoach:
    """Runs offline TTS (pyttsx3) and chimes in a background thread."""

    def __init__(self, enabled: bool = True, flag_cooldown_sec: float = 3.0) -> None:
        self.enabled = enabled
        self.flag_cooldown_sec = flag_cooldown_sec
        self._queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._last_flag_ts: dict[str, float] = {}
        self._stop_event = threading.Event()
        self._worker: threading.Thread | None = None
        self.transcript_log: list[TranscriptEntry] = []
        self._session_start: float = time.monotonic()

    def start(self) -> None:
        self._session_start = time.monotonic()
        if not self.enabled or self._worker is not None:
            return
        self._stop_event.clear()
        self._worker = threading.Thread(target=self._run_worker, daemon=True)
        self._worker.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._worker is not None:
            self._queue.put(("STOP", None))
            self._worker.join(timeout=1.0)
            self._worker = None

    def play_chime(self, kind: str) -> None:
        """Queue a non-blocking audio chime: 'valid', 'reject', 'lock', 'tick', 'warn'."""
        if not self.enabled:
            return
        self._queue.put(("CHIME", kind))

    def speak(self, text: str, elapsed_sec: float | None = None) -> None:
        ts = elapsed_sec if elapsed_sec is not None else (time.monotonic() - self._session_start)
        self.transcript_log.append(TranscriptEntry(timestamp_sec=round(ts, 1), text=text))
        if self.enabled:
            self._queue.put(("TTS", text))

    def warn_flag(self, flag: str, now: float | None = None) -> bool:
        """Speak a form warning if its cooldown has elapsed; returns True if spoken."""
        ts = now if now is not None else time.monotonic()
        last = self._last_flag_ts.get(flag, -1e9)
        if (ts - last) < self.flag_cooldown_sec:
            return False
        self._last_flag_ts[flag] = ts
        self.play_chime("warn")
        msg = FLAG_MESSAGES.get(flag, flag.replace("_", " ").lower())
        self.speak(msg, elapsed_sec=ts - self._session_start)
        return True

    def _run_worker(self) -> None:
        tts_engine: Any = None
        try:
            import pyttsx3  # type: ignore

            tts_engine = pyttsx3.init()
            tts_engine.setProperty("rate", 175)
        except Exception:
            tts_engine = None

        while not self._stop_event.is_set():
            try:
                kind, payload = self._queue.get(timeout=0.2)
            except queue.Empty:
                continue

            if kind == "STOP":
                break
            if kind == "CHIME":
                self._emit_chime(str(payload))
            elif kind == "TTS" and tts_engine is not None:
                try:
                    tts_engine.say(str(payload))
                    tts_engine.runAndWait()
                except Exception:
                    pass

    @staticmethod
    def _emit_chime(kind: str) -> None:
        if sys.platform != "win32":
            return
        try:
            import winsound

            tones = {
                "valid": (880, 90),
                "reject": (260, 180),
                "lock": (660, 120),
                "tick": (520, 70),
                "warn": (440, 140),
            }
            freq, dur = tones.get(kind, (600, 80))
            winsound.Beep(freq, dur)
        except Exception:
            pass
