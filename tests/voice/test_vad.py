"""Tests for real voice-activity detection (v3.2.0).

Run:  python -m pytest tests/voice/test_vad.py -q
No microphone or internet needed. webrtcvad tests are skipped when the
package is not installed; the segmenter tests use a stub detector.
"""

import math
import struct

import pytest

from peter.vad import (
    SpeechSegmenter,
    VoiceActivityDetector,
    frame_bytes_ok,
    record_until_silence,
    rms_int16,
)

SAMPLE_RATE = 16000
FRAME_SAMPLES = 320  # 20 ms at 16 kHz


def _pcm(samples) -> bytes:
    return struct.pack(
        f"<{len(samples)}h",
        *[max(-32768, min(32767, int(s))) for s in samples],
    )


def _tone_frame(freq: float = 440.0, amplitude: float = 12000.0) -> bytes:
    return _pcm(
        [amplitude * math.sin(2 * math.pi * freq * i / SAMPLE_RATE) for i in range(FRAME_SAMPLES)]
    )


def _silence_frame() -> bytes:
    return _pcm([0] * FRAME_SAMPLES)


def _noise_frame(seed: int = 1, amplitude: float = 9000.0) -> bytes:
    import random

    rng = random.Random(seed)
    return _pcm([rng.gauss(0, amplitude) for _ in range(FRAME_SAMPLES)])


def test_frame_bytes_ok() -> None:
    assert frame_bytes_ok(_tone_frame(), 16000)
    assert frame_bytes_ok(_pcm([0] * 160), 16000)  # 10 ms
    assert not frame_bytes_ok(_pcm([0] * 100), 16000)  # not 10/20/30 ms
    assert not frame_bytes_ok(_tone_frame(), 44100)  # unsupported rate
    assert not frame_bytes_ok(b"\x00", 16000)


def test_rms_silence_vs_tone() -> None:
    assert rms_int16(_silence_frame()) == 0.0
    assert rms_int16(_tone_frame()) > 500
    assert rms_int16(b"") == 0.0


def test_webrtcvad_silence_is_not_speech() -> None:
    pytest.importorskip("webrtcvad")
    detector = VoiceActivityDetector(sample_rate=16000)
    assert detector.backend == "webrtcvad"
    assert detector.is_speech(_silence_frame()) is False


def test_webrtcvad_tone_is_speech() -> None:
    pytest.importorskip("webrtcvad")
    detector = VoiceActivityDetector(sample_rate=16000)
    assert detector.is_speech(_tone_frame()) is True


def test_energy_fallback_when_webrtcvad_missing(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "webrtcvad":
            raise ImportError("no webrtcvad here")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    detector = VoiceActivityDetector(sample_rate=16000)
    assert detector.backend == "energy"
    assert detector.is_speech(_silence_frame()) is False
    assert detector.is_speech(_tone_frame()) is True


class _StubDetector:
    """Detector driven by a fixed list of booleans (one per frame)."""

    def __init__(self, decisions):
        self.decisions = list(decisions)
        self.index = 0

    def is_speech(self, frame):
        decision = self.decisions[min(self.index, len(self.decisions) - 1)]
        self.index += 1
        return decision


def test_segmenter_no_speech_stops_after_wait() -> None:
    segmenter = SpeechSegmenter(max_seconds=30, wait_for_speech=5.0, silence_after_speech=1.5)
    assert segmenter.update(False, now=0.0) is None
    assert segmenter.update(False, now=4.9) is None
    assert segmenter.update(False, now=5.0) == "no-speech"


def test_segmenter_mid_sentence_pause_does_not_stop() -> None:
    segmenter = SpeechSegmenter(max_seconds=30, wait_for_speech=5.0, silence_after_speech=1.5)
    assert segmenter.update(True, now=0.0) is None
    # A 1-second pause inside a sentence must NOT stop the recording.
    assert segmenter.update(False, now=1.0) is None
    assert segmenter.update(True, now=1.2) is None
    # Sustained silence after speech ends stops it.
    assert segmenter.update(False, now=2.0) is None
    assert segmenter.update(False, now=2.7) == "silence"


def test_segmenter_max_cap_wins() -> None:
    segmenter = SpeechSegmenter(max_seconds=3, wait_for_speech=5.0, silence_after_speech=1.5)
    assert segmenter.update(True, now=0.0) is None
    assert segmenter.update(True, now=2.9) is None
    assert segmenter.update(True, now=3.0) == "max"


def test_record_until_silence_with_synthetic_frames():
    detector = _StubDetector([True, True, False, False, False, False])
    segmenter = SpeechSegmenter(max_seconds=30, wait_for_speech=5.0, silence_after_speech=1.5)
    frames = [_tone_frame(), _tone_frame()] + [_silence_frame()] * 10
    it = iter(frames)

    def read_frame():
        return next(it, b"")

    # The segmenter uses wall-clock time; with real time the 1.5 s of
    # silence never elapses in a fast test, so drive it with the stub
    # decisions only through record_until_silence's frame loop — the
    # stream ends first.
    collected, reason = record_until_silence(read_frame, detector, segmenter)
    assert reason == "stream-ended"
    assert len(collected) == len(frames)
