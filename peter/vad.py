"""Real voice-activity detection for continuous listening.

The v3.1.0 phone build used plain RMS loudness to decide when speech
started and stopped — a long pause mid-sentence could cut a command
short, and steady background noise could hold the microphone open until
the 30-second cap. This module replaces that with a real VAD:

* :class:`VoiceActivityDetector` wraps ``webrtcvad`` (free, on-device,
  no key, no cloud) when it is installed. The ``webrtcvad`` module
  comes from the maintained ``webrtcvad-wheels`` fork (Phase 5,
  8 Dec 2026 — same detector, no ``pkg_resources``, so no setuptools
  cap); it is a hard dependency in ``requirements.txt`` /
  ``android/requirements.txt``.
* When ``webrtcvad`` is missing (e.g. a fresh Termux install before
  ``pip install -r requirements.txt``), it falls back to the old RMS
  energy check and says so in ``backend`` — the caller can warn the
  user instead of silently pretending the real VAD is running.
* :class:`SpeechSegmenter` turns a stream of per-frame speech decisions
  into a stop decision with the same semantics as the old monitor:
  stop at the time cap, after ``wait_for_speech`` seconds with no speech
  at all, or after ``silence_after_speech`` seconds of silence once
  speech was heard. A short pause inside a sentence does not stop the
  recording — only sustained silence after speech does.

Frames are 10/20/30 ms of 16-bit mono PCM at 8000/16000/32000/48000 Hz
— the only sizes ``webrtcvad`` accepts.
"""

from __future__ import annotations

import logging
import math
import struct
import time

log = logging.getLogger(__name__)

# webrtcvad only accepts these frame lengths and sample rates.
FRAME_DURATIONS_MS = (10, 20, 30)
SAMPLE_RATES = (8000, 16000, 32000, 48000)

# RMS level (16-bit PCM scale) used only by the energy fallback.
ENERGY_THRESHOLD = 500


def rms_int16(data: bytes) -> float:
    """RMS level of little-endian 16-bit PCM bytes. 0.0 for empty data."""
    if not data or len(data) < 2:
        return 0.0
    count = len(data) // 2
    samples = struct.unpack(f"<{count}h", data[: count * 2])
    return math.sqrt(sum(s * s for s in samples) / count)


def frame_bytes_ok(frame: bytes, sample_rate: int) -> bool:
    """True when ``frame`` is a valid webrtcvad frame at ``sample_rate``."""
    if sample_rate not in SAMPLE_RATES:
        return False
    if len(frame) % 2:
        return False
    samples = len(frame) // 2
    duration_ms = samples * 1000 // sample_rate
    return duration_ms in FRAME_DURATIONS_MS


class VoiceActivityDetector:
    """Per-frame speech / non-speech decisions.

    ``backend`` is ``"webrtcvad"`` when the real detector is in use and
    ``"energy"`` when it fell back to the RMS loudness check.
    """

    def __init__(
        self,
        aggressiveness: int = 2,
        sample_rate: int = 16000,
        energy_threshold: float = ENERGY_THRESHOLD,
    ):
        self.sample_rate = sample_rate
        self.energy_threshold = energy_threshold
        self._vad = None
        self.backend = "energy"
        try:
            import webrtcvad

            self._vad = webrtcvad.Vad(int(aggressiveness))
            self.backend = "webrtcvad"
        except (ImportError, OSError, RuntimeError, ValueError, AttributeError, TypeError):
            log.warning(
                "webrtcvad is not installed — using the RMS energy fallback "
                "for speech detection (pip install webrtcvad-wheels for real VAD)."
            )

    def is_speech(self, frame: bytes) -> bool:
        """True when this 10/20/30 ms PCM frame contains speech."""
        if self._vad is not None:
            if not frame_bytes_ok(frame, self.sample_rate):
                return False
            try:
                return bool(self._vad.is_speech(frame, self.sample_rate))
            except Exception:  # noqa: BLE001 - DELIBERATE broad (verified by probe): is_speech raises webrtcvad.Error, which the public webrtcvad package does not export (only _webrtcvad.Error)
                log.warning("webrtcvad rejected a frame; falling back to RMS.")
                self._vad = None
                self.backend = "energy"
        return rms_int16(frame) >= self.energy_threshold


class SpeechSegmenter:
    """Decide when a continuous recording should stop.

    Feed it one boolean per frame (``True`` = speech) together with the
    current time; :meth:`update` returns True when recording should stop.
    """

    def __init__(
        self,
        max_seconds: float = 30.0,
        wait_for_speech: float = 5.0,
        silence_after_speech: float = 1.5,
    ):
        self.max_seconds = max_seconds
        self.wait_for_speech = wait_for_speech
        self.silence_after_speech = silence_after_speech
        self.started_at: float | None = None
        self.speech_started = False
        self.last_speech_at: float | None = None

    def update(self, is_speech: bool, now: float | None = None) -> str | None:
        """Record one frame's decision.

        Returns ``None`` to keep recording, or the stop reason:
        ``"max"`` (time cap), ``"no-speech"`` (nothing said in time) or
        ``"silence"`` (speech ended, then sustained silence).
        """
        now = time.monotonic() if now is None else now
        if self.started_at is None:
            self.started_at = now
            self.last_speech_at = now
        if is_speech:
            self.speech_started = True
            self.last_speech_at = now
        elapsed = now - self.started_at
        if elapsed >= self.max_seconds:
            return "max"
        if not self.speech_started:
            return "no-speech" if elapsed >= self.wait_for_speech else None
        silence_for = now - (self.last_speech_at or now)
        return "silence" if silence_for >= self.silence_after_speech else None

    def reset(self) -> None:
        """Start a fresh segment (same limits)."""
        self.started_at = None
        self.speech_started = False
        self.last_speech_at = None


def record_until_silence(read_frame, detector, segmenter, max_frames: int = 10000):
    """Collect frames until the segmenter says stop.

    ``read_frame`` is a zero-argument callable returning the next PCM
    frame (bytes), or ``b""`` when the stream ends. Returns
    ``(frames, stopped_reason)`` where ``stopped_reason`` is one of
    ``"silence"``, ``"no-speech"``, ``"max"`` or ``"stream-ended"``.
    Pure enough to test with synthetic frames — the microphone code in
    ``speech.py`` just wires a real audio source into it.
    """
    frames: list[bytes] = []
    reason = "stream-ended"
    while len(frames) < max_frames:
        frame = read_frame()
        if not frame:
            break
        frames.append(frame)
        stop_reason = segmenter.update(detector.is_speech(frame))
        if stop_reason is not None:
            reason = stop_reason
            break
    return frames, reason
