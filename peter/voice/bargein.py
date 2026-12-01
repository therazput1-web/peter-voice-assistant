"""Barge-in — the user interrupting mid-response (Phase 4, V3.5/3C.15).

True barge-in needs full-duplex audio: listening *while* speaking.
The laptop path cannot do that with one microphone stream, so Peter
has always had only the simplified version in :mod:`peter.speech` —
speak in sentence chunks, check a stop flag between chunks. This
module is the real interruption controller on top of that:

* While a reply is being spoken, a monitor watches the microphone
  (or, in tests, an injected frame stream). Sustained speech — VAD
  positive for at least ``min_speech_ms`` — is an interruption, not
  a cough: a single loud frame does not stop the reply.
* On interruption the controller sets the shared stop flag
  (:func:`peter.speech.request_stop_speaking`), so the speaker stops
  at the next sentence boundary, records what was interrupted and
  how far through the reply it got, and returns the audio captured
  *after* the interruption started — that audio is the new query,
  handed to STT by :mod:`peter.voice.pipeline`.
* The new query is handled as a fresh turn (context-aware: the
  pipeline keeps the conversation state, so "no, wait — ..." works).
  Nothing about the interrupted turn is retried silently.

The monitor itself is injectable: ``monitor(frames)`` takes any
iterable of ``(is_speech, pcm_bytes)`` pairs, so the logic is fully
testable without a microphone. The live wiring (mic frames while
speaking) is phone/laptop work listed in ``docs/voice/phase4.md``.
"""

from __future__ import annotations

import logging
import threading
import time

log = logging.getLogger(__name__)

#: Speech must persist this long to count as an interruption, not noise.
DEFAULT_MIN_SPEECH_MS = 400
#: How long the monitor watches for an interruption (0 = until stopped).
DEFAULT_MAX_WAIT_MS = 0


class Interruption:
    """A detected interruption: when, how far, and the new audio."""

    def __init__(self, at_ms: float, reply_progress: float,
                 captured_pcm: bytes):
        self.at_ms = at_ms
        self.reply_progress = reply_progress
        self.captured_pcm = captured_pcm

    def to_dict(self) -> dict:
        return {
            "at_ms": round(self.at_ms, 1),
            "reply_progress": round(self.reply_progress, 3),
            "captured_bytes": len(self.captured_pcm),
        }


class BargeInController:
    """Watch for speech while a reply is playing; stop cleanly on it.

    ``is_speaking`` is a zero-argument callable returning True while
    a reply is being spoken (the speaker sets it); the monitor stops
    watching when it returns False. ``on_interrupt`` is called with
    the :class:`Interruption` (default: set the shared stop flag).
    """

    def __init__(self, min_speech_ms: float = DEFAULT_MIN_SPEECH_MS,
                 on_interrupt=None):
        self.min_speech_ms = min_speech_ms
        self._on_interrupt = on_interrupt or self._default_on_interrupt
        self.last_interruption: Interruption | None = None
        self._stop = threading.Event()

    @staticmethod
    def _default_on_interrupt(_interruption: Interruption) -> None:
        from ..speech import request_stop_speaking

        request_stop_speaking()

    def stop(self) -> None:
        """Stop monitoring (the reply finished)."""
        self._stop.set()

    def monitor(self, frames, frame_ms: float = 20.0,
                reply_progress_fn=None) -> Interruption | None:
        """Watch ``frames`` for an interruption.

        ``frames`` yields ``(is_speech, pcm_bytes)`` pairs. Returns
        the :class:`Interruption` when sustained speech is seen, or
        None when the frames run out / :meth:`stop` was called. All
        frames from the first speech frame onward are captured as the
        new query's audio.
        """
        self._stop.clear()
        started = time.monotonic()
        speech_run_ms = 0.0
        captured: list[bytes] = []
        capturing = False
        for is_speech, pcm in frames:
            if self._stop.is_set():
                return None
            if is_speech:
                if not capturing:
                    capturing = True
                    speech_run_ms = 0.0
                speech_run_ms += frame_ms
                captured.append(pcm)
                if speech_run_ms >= self.min_speech_ms:
                    progress = 0.0
                    if reply_progress_fn is not None:
                        try:
                            progress = float(reply_progress_fn())
                        except Exception:
                            progress = 0.0
                    interruption = Interruption(
                        at_ms=(time.monotonic() - started) * 1000.0,
                        reply_progress=progress,
                        captured_pcm=b"".join(captured),
                    )
                    self.last_interruption = interruption
                    self._on_interrupt(interruption)
                    return interruption
            else:
                # A gap before the threshold resets the run: a cough
                # followed by silence is not an interruption.
                if not capturing:
                    continue
                speech_run_ms = 0.0
                capturing = False
                captured = []
        return None
