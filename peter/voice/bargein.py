"""Barge-in — the user interrupting mid-response (Phase 4, V3.5/3C.15).

True barge-in needs full-duplex audio: listening *while* speaking.
The laptop path cannot do that with one microphone stream, so Peter
has always had only the simplified version in :mod:`peter.speech` —
speak in sentence chunks, check a stop flag between chunks. This
module is the real interruption controller on top of that:

* While a reply is being spoken, a monitor watches the microphone
  (or, in tests, an injected frame stream). Sustained speech — VAD
  positive for at least ``min_speech_ms`` — is an interruption, not
  a cough: a single loud frame does not stop the reply. Brief gaps
  (up to ``max_gap_ms``, default 250 ms) inside an utterance do not
  reset the run — they are word boundaries, not the end of speech;
  natural Piper Hindi has 40–200 ms gaps between words, and
  resetting on any gap meant most real utterances never counted.
  A longer silence still resets the run, so a cough followed by
  silence is not an interruption.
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

PETER 4.1 adds the demonstrable middle step: :class:`WavMicAdapter`
(a WAV file standing in for the microphone, paced in real time) plus
``scripts/demo_bargein.py``, which runs the whole interruption path
— TTS speaking while the file-backed "mic" delivers an utterance —
end to end. That is still NOT a live microphone: no live-mic
demonstration exists anywhere in this VM, and this module says so
wherever the demo is reported.
"""

from __future__ import annotations

import logging
import math
import struct
import threading
import time
import wave

log = logging.getLogger(__name__)

#: Speech must persist this long to count as an interruption, not noise.
DEFAULT_MIN_SPEECH_MS = 400
#: A silence gap this short inside an utterance does not reset the run.
#: 250 ms covers the 40-200 ms word gaps of natural Piper Hindi
#: (measured 2 Dec 2026): at the old 150 ms a single 160 ms word gap
#: reset a 340 ms run just short of the 400 ms bar — twice in one
#: short utterance — so the interruption only completed ~2.3 s in.
#: A 500 ms silence still resets the run (see the gap tests).
DEFAULT_MAX_GAP_MS = 250.0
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
                 max_gap_ms: float = DEFAULT_MAX_GAP_MS,
                 on_interrupt=None):
        self.min_speech_ms = min_speech_ms
        self.max_gap_ms = max_gap_ms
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
        gap_ms = 0.0
        captured: list[bytes] = []
        capturing = False
        for is_speech, pcm in frames:
            if self._stop.is_set():
                return None
            if is_speech:
                if not capturing:
                    capturing = True
                    speech_run_ms = 0.0
                    gap_ms = 0.0
                gap_ms = 0.0
                speech_run_ms += frame_ms
                captured.append(pcm)
                if speech_run_ms >= self.min_speech_ms:
                    progress = 0.0
                    if reply_progress_fn is not None:
                        try:
                            progress = float(reply_progress_fn())
                        except Exception:  # noqa: BLE001 - DELIBERATE broad: the progress callback is injected; ANY callback failure reads as "no progress"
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
                # A short gap inside an utterance is a word boundary,
                # not the end of speech: keep the run (and keep the
                # gap frames — they belong to the new query's audio).
                # Only a longer silence resets the run, so a cough
                # followed by silence is still not an interruption.
                if not capturing:
                    continue
                gap_ms += frame_ms
                captured.append(pcm)
                if gap_ms > self.max_gap_ms:
                    speech_run_ms = 0.0
                    gap_ms = 0.0
                    capturing = False
                    captured = []
        return None


# ---------------------------------------------------------------------------
# File-backed microphone (PETER 4.1, item 98).
#
# There is no live microphone in this VM, and the laptop path cannot
# listen on one mic stream while speaking on it — so a live-mic
# barge-in demonstration is impossible here. What CAN be demonstrated
# honestly is the whole interruption path with a WAV file standing in
# for the microphone: :class:`WavMicAdapter` reads a WAV file and
# yields ``(is_speech, pcm)`` frames exactly like a mic stream would,
# paced in real time when asked, and the pipeline + controller run
# unchanged on top of it (see ``scripts/demo_bargein.py``). The audio
# is whatever the WAV contains — a Piper-synthesised utterance in the
# demo, a synthetic tone in the unit tests — and is always labelled
# as such; it is never presented as a live microphone recording.
# ---------------------------------------------------------------------------

#: RMS level (16-bit PCM scale) above which a frame counts as speech
#: for the file-backed mic's default VAD. Same value as
#: ``peter.vad.ENERGY_THRESHOLD``.
WAV_MIC_ENERGY_THRESHOLD = 500.0


def _rms_int16(data: bytes) -> float:
    """RMS level of little-endian 16-bit PCM bytes. 0.0 for empty data."""
    if not data or len(data) < 2:
        return 0.0
    count = len(data) // 2
    samples = struct.unpack(f"<{count}h", data[: count * 2])
    return math.sqrt(sum(s * s for s in samples) / count)


def iter_wav_frames(path: str, frame_ms: float = 20.0, vad=None,
                    pace: bool = False):
    """Yield ``(is_speech, pcm)`` frames from a WAV file, mic-style.

    The file must be 16-bit mono PCM (any sample rate — the frame
    size is derived from the file's own rate, so a 22,050 Hz Piper
    WAV works as-is). Stereo, 8-bit or other widths raise
    ``ValueError`` rather than being silently mangled. ``vad`` is a
    ``pcm -> bool`` callable; the default is an RMS-energy check
    (``threshold`` 500 on the 16-bit scale). With ``pace=True`` each
    frame is yielded in real time (``frame_ms`` apart), so a monitor
    consuming the stream sees the utterance when a listener would —
    without pacing the whole file is consumed instantly and any
    interruption would fire before the reply even started.
    """
    with wave.open(path, "rb") as wav:
        channels = wav.getnchannels()
        width = wav.getsampwidth()
        rate = wav.getframerate()
        if channels != 1:
            raise ValueError(
                f"WAV mic needs mono audio, got {channels} channels: {path}")
        if width != 2:
            raise ValueError(
                f"WAV mic needs 16-bit PCM, got {width * 8}-bit: {path}")
        samples_per_frame = max(1, int(rate * frame_ms / 1000.0))
        is_speech = vad
        if is_speech is None:
            def is_speech(frame, _t=WAV_MIC_ENERGY_THRESHOLD):
                return _rms_int16(frame) >= _t

        # Pace to a schedule, not a fixed sleep per frame. On a
        # loaded VM a 20 ms sleep can overshoot by 20+ ms, and a
        # fixed sleep after every frame accumulates that overshoot
        # once per frame (measured 2 Dec 2026: frame 40 of a tone
        # WAV arrived at 1.89 s instead of 0.80 s, so the
        # interruption fired during the last reply chunk instead
        # of ~0.8 s in — and in the demo the reply finished before
        # the interruption ever fired). Sleeping until the next
        # frame's scheduled time instead bounds the total lag to
        # roughly one overshoot: later sleeps shrink to catch up,
        # so the mic stream stays on its real-time schedule.
        started = time.monotonic()
        frame_index = 0
        while True:
            pcm = wav.readframes(samples_per_frame)
            if not pcm:
                return
            yield is_speech(pcm), pcm
            frame_index += 1
            if pace:
                target = started + frame_index * frame_ms / 1000.0
                remaining = target - time.monotonic()
                if remaining > 0:
                    time.sleep(remaining)


class WavMicAdapter:
    """A WAV file standing in for a microphone stream.

    ``frames(pace=True)`` yields ``(is_speech, pcm)`` pairs for
    :meth:`BargeInController.monitor`, in real time when paced.
    ``duration_s`` / ``sample_rate`` describe the file; the adapter
    never claims to be a live microphone — ``source`` says so.
    """

    def __init__(self, path: str, frame_ms: float = 20.0, vad=None):
        self.path = path
        self.frame_ms = frame_ms
        self.vad = vad
        with wave.open(path, "rb") as wav:
            self.channels = wav.getnchannels()
            self.sample_width = wav.getsampwidth()
            self.sample_rate = wav.getframerate()
            self.n_frames_total = wav.getnframes()
        self.duration_s = (
            self.n_frames_total / self.sample_rate if self.sample_rate else 0.0
        )
        self.source = f"wav-file (not a live microphone): {path}"

    def frames(self, pace: bool = False):
        """The mic-style frame stream for this file."""
        yield from iter_wav_frames(
            self.path, frame_ms=self.frame_ms, vad=self.vad, pace=pace)

    def __iter__(self):
        return self.frames(pace=False)


def write_bargein_demo_wav(path: str, silence_s: float = 1.0,
                           speech_s: float = 1.0,
                           sample_rate: int = 16000,
                           freq_hz: float = 440.0) -> dict:
    """Write a labelled synthetic barge-in WAV: silence, then a tone.

    This is a SYNTHETIC speech-like signal (an amplitude-modulated
    440 Hz tone), not real speech and not a recording — it exists so
    the interruption path can be exercised without any audio hardware
    or TTS model. Returns ``{"path", "sample_rate", "silence_s",
    "speech_s", "kind"}`` with ``kind == "synthetic-tone"`` so every
    consumer can label it honestly. For a real synthesised utterance
    use :class:`peter.piper_tts.PiperSpeaker` instead (the demo script
    does that when Piper is available).
    """
    silence_n = int(sample_rate * silence_s)
    speech_n = int(sample_rate * speech_s)
    samples = [0] * silence_n
    for i in range(speech_n):
        t = i / sample_rate
        # 440 Hz tone, amplitude-modulated at 4 Hz like syllables.
        envelope = 0.6 + 0.4 * math.sin(2.0 * math.pi * 4.0 * t)
        samples.append(int(12000 * envelope * math.sin(2.0 * math.pi * freq_hz * t)))
    with wave.open(path, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return {
        "path": path,
        "sample_rate": sample_rate,
        "silence_s": silence_s,
        "speech_s": speech_s,
        "kind": "synthetic-tone",
    }
