"""Phase 4 voice tests: endpointing, streaming TTS, barge-in, verifier.

All pure-logic tests: synthetic frames/audio, injected fakes. No
microphone, no model, no network.
"""

import struct

import pytest

from peter.voice import bargein as vbarge
from peter.voice import endpointing as vep
from peter.voice import tts as vtts
from peter.voice import verifier as vver


def _frames(n_speech: int, n_silence: int, frame_ms: float = 20.0):
    """Decision list: n_speech speech frames then n_silence silent frames."""
    return [True] * n_speech + [False] * n_silence


# -------------------------------------------------------------- endpointing
def test_tuned_segmenter_ignores_short_noise_blip() -> None:
    config = vep.EndpointConfig(min_speech_ms=300, silence_after_speech=1.2)
    # 100 ms of "speech" (a door slam) then silence: never a segment.
    result = vep.measure_endpointing(_frames(5, 300), config=config)
    assert result["speech_detected"] is False
    assert result["stop_reason"] == "no-speech"


def test_tuned_segmenter_does_not_cut_mid_sentence_pause() -> None:
    config = vep.EndpointConfig(min_speech_ms=300, silence_after_speech=1.2,
                                hangover_ms=300)
    # 2 s speech, 0.8 s pause (mid-sentence), 2 s speech, 2 s silence.
    decisions = _frames(100, 40) + _frames(100, 100)
    result = vep.measure_endpointing(decisions, config=config)
    assert result["speech_detected"] is True
    assert result["stop_reason"] == "silence"
    # The segment must end AFTER the second speech burst, not at the
    # mid-sentence pause: consumed frames > 100 + 40 + 100.
    assert result["frames_consumed"] > 240


def test_tuned_segmenter_ends_after_sustained_silence() -> None:
    config = vep.EndpointConfig(min_speech_ms=300, silence_after_speech=1.2,
                                hangover_ms=300)
    # 2 s speech then 3 s silence: ends on silence, ~1.5 s after speech.
    result = vep.measure_endpointing(_frames(100, 150), config=config)
    assert result["stop_reason"] == "silence"
    # hangover (0.3 s) + silence_after_speech (1.2 s) = 1.5 s of silence
    # after the last speech frame: 100 + 75 frames, give or take one.
    assert 170 <= result["frames_consumed"] <= 180


def test_tuned_segmenter_respects_max_seconds() -> None:
    config = vep.EndpointConfig(max_seconds=5.0, min_speech_ms=300)
    result = vep.measure_endpointing([True] * 1000, config=config)
    assert result["stop_reason"] == "max"


def test_adaptive_energy_detector_calibrates_from_ambient() -> None:
    config = vep.EndpointConfig(ambient_ms=200, ambient_multiple=4.0,
                                energy_floor=500.0)
    detector = vep.AdaptiveEnergyDetector(config=config)
    # 200 ms of quiet room noise (RMS ~100).
    quiet = struct.pack("<1600h", *([100] * 1600))
    detector.calibrate(quiet)
    detector.calibrate(quiet)
    assert detector.calibrated is True
    assert detector.ambient_rms == pytest.approx(100.0, abs=1.0)
    # Threshold is max(500, 100*4) = 500.
    assert detector.threshold == pytest.approx(500.0)
    # Loud room (RMS ~1000): threshold becomes 4000.
    detector2 = vep.AdaptiveEnergyDetector(config=config)
    loud = struct.pack("<1600h", *([1000] * 1600))
    detector2.calibrate(loud)
    detector2.calibrate(loud)
    assert detector2.threshold == pytest.approx(4000.0)
    # The ambient noise itself is NOT speech (threshold is 4x ambient).
    assert detector2.is_speech(loud) is False
    # But clearly louder audio is.
    speech = struct.pack("<1600h", *([8000] * 1600))
    assert detector2.is_speech(speech) is True
    assert detector2.is_speech(quiet) is False


def test_make_detector_reports_backend() -> None:
    detector, adaptive = vep.make_detector()
    # webrtcvad is installed in this venv: the real backend.
    assert detector.backend == "webrtcvad"
    assert adaptive is None


def test_endpoint_config_defaults_are_the_measured_values() -> None:
    config = vep.EndpointConfig()
    assert config.silence_after_speech == 1.2
    assert config.hangover_ms == 300
    assert config.min_speech_ms == 300
    assert config.to_dict()["silence_after_speech_s"] == 1.2


# ------------------------------------------------------------------- TTS
def _fake_synth_factory(calls):
    def synth(sentence):
        calls.append(sentence)
        return b"RIFF" + sentence.encode("utf-8")

    return synth


def test_streaming_tts_yields_one_chunk_per_sentence() -> None:
    calls: list[str] = []
    speaker = vtts.StreamingSpeaker(lang="hi",
                                    synthesize_fn=_fake_synth_factory(calls))
    chunks = list(speaker.speak_streaming("Pehla vakya. Dusra vakya!"))
    assert len(chunks) == 2
    assert [c.sentence for c in chunks] == ["Pehla vakya.", "Dusra vakya!"]
    assert all(c.has_audio for c in chunks)
    assert speaker.first_audio_ms is not None
    assert speaker.first_audio_ms >= 0.0


def test_streaming_tts_first_audio_is_fast_for_first_sentence() -> None:
    calls: list[str] = []
    speaker = vtts.StreamingSpeaker(lang="hi",
                                    synthesize_fn=_fake_synth_factory(calls))
    summary = speaker.speak("Ek. Do. Teen. Chaar.")
    assert summary["first_audio_ms"] is not None
    assert summary["first_audio_ms"] < 300.0  # 2E.28 budget, fake synth
    assert len(summary["chunks"]) == 4


def test_streaming_tts_reports_none_when_no_audio() -> None:
    speaker = vtts.StreamingSpeaker(lang="hi", synthesize_fn=lambda _: None)
    summary = speaker.speak("Kuch bhi.")
    assert summary["first_audio_ms"] is None
    assert summary["engine"] == "none"
    assert summary["chunks"][0]["has_audio"] is False


def test_streaming_tts_calls_on_audio_per_chunk_in_order() -> None:
    seen: list[str] = []
    speaker = vtts.StreamingSpeaker(
        lang="hi", synthesize_fn=_fake_synth_factory([]))
    list(speaker.speak_streaming("Ek. Do.", on_audio=lambda c: seen.append(c.sentence)))
    assert seen == ["Ek.", "Do."]


def test_streaming_tts_warmup_loads_the_voice_when_present() -> None:
    import os

    if not os.path.isfile("/home/hatch/.peter/piper/hi_IN-pratham-medium.onnx"):
        pytest.skip("Piper Hindi voice not present")
    # Warmup needs the piper-tts module, not just the voice file: a
    # checkout with the voice file but no piper-tts would run, then
    # fail loading the voice. Skip honestly when it is absent.
    pytest.importorskip(
        "piper_tts", reason="piper-tts not installed; cannot warm up the Piper voice"
    )
    speaker = vtts.StreamingSpeaker(lang="hi")
    assert speaker.warmup() is True
    # After warmup the voice is loaded: a short sentence synthesises
    # without paying the model load again (first audio well under
    # the ~1.5 s load cost).
    summary = speaker.speak("नमस्ते।")
    assert summary["engine"] == "piper"
    assert summary["first_audio_ms"] is not None
    assert summary["first_audio_ms"] < 1500.0


def test_streaming_tts_warmup_is_false_without_a_voice() -> None:
    speaker = vtts.StreamingSpeaker(lang="hi",
                                    synthesize_fn=lambda _: b"RIFF")
    assert speaker.warmup() is False


# ---------------------------------------------------------------- barge-in
def _speech_frames(n, frame_ms=20.0):
    return [(True, b"\x00\x01" * 320) for _ in range(n)]


def _silence_frames(n):
    return [(False, b"\x00\x00" * 320) for _ in range(n)]


def test_bargein_triggers_on_sustained_speech() -> None:
    stopped: list = []
    controller = vbarge.BargeInController(
        min_speech_ms=400, on_interrupt=lambda i: stopped.append(i))
    frames = _speech_frames(25)  # 500 ms of speech
    interruption = controller.monitor(frames)
    assert interruption is not None
    assert len(stopped) == 1
    assert interruption.reply_progress == 0.0
    assert len(interruption.captured_pcm) > 0


def test_bargein_ignores_a_cough() -> None:
    stopped: list = []
    controller = vbarge.BargeInController(
        min_speech_ms=400, on_interrupt=lambda i: stopped.append(i))
    frames = _speech_frames(5) + _silence_frames(50)  # 100 ms blip
    assert controller.monitor(frames) is None
    assert stopped == []


def test_bargein_default_handler_sets_the_shared_stop_flag() -> None:
    from peter.speech import STOP_SPEAKING

    STOP_SPEAKING.clear()
    controller = vbarge.BargeInController(min_speech_ms=400)
    controller.monitor(_speech_frames(25))
    assert STOP_SPEAKING.is_set()
    STOP_SPEAKING.clear()


def test_bargein_reports_reply_progress() -> None:
    controller = vbarge.BargeInController(min_speech_ms=400,
                                          on_interrupt=lambda i: None)
    interruption = controller.monitor(
        _speech_frames(25), reply_progress_fn=lambda: 0.6)
    assert interruption is not None
    assert interruption.reply_progress == pytest.approx(0.6)


def test_bargein_stops_monitoring_when_asked():
    controller = vbarge.BargeInController(min_speech_ms=400,
                                          on_interrupt=lambda i: None)

    def frames():
        for frame in _speech_frames(5):
            yield frame
        controller.stop()  # the reply finished mid-stream
        yield from _speech_frames(100)

    assert controller.monitor(frames()) is None


# ---------------------------------------------------------------- verifier
def test_verifier_confirms_wake_when_speech_follows() -> None:
    verifier = vver.SecondStageVerifier()
    confirmed, reason = verifier.verify_frames([False] * 10 + [True] * 40)
    assert confirmed is True
    assert "speech followed" in reason


def test_verifier_refuses_wake_on_silence() -> None:
    verifier = vver.SecondStageVerifier()
    confirmed, reason = verifier.verify_frames([False] * 100)
    assert confirmed is False
    assert "no speech" in reason


def test_verifier_refuses_a_window_too_short_to_judge() -> None:
    verifier = vver.SecondStageVerifier()
    confirmed, _ = verifier.verify_frames([True] * 10)  # 200 ms
    assert confirmed is False


def test_verifier_needs_300ms_of_speech() -> None:
    verifier = vver.SecondStageVerifier()
    confirmed, _ = verifier.verify_frames([True] * 10 + [False] * 90)
    assert confirmed is False  # only 200 ms of speech
    confirmed, _ = verifier.verify_frames([True] * 20 + [False] * 80)
    assert confirmed is True  # 400 ms of speech


def test_verifier_on_silence_pcm() -> None:
    verifier = vver.SecondStageVerifier()
    confirmed, _ = verifier.verify_pcm(b"\x00\x00" * 32000)  # 2 s silence
    assert confirmed is False


def test_verifier_on_voice_like_pcm() -> None:
    import numpy as np

    verifier = vver.SecondStageVerifier()
    # Vowel-like signal (harmonics of 120 Hz, slow envelope): webrtcvad
    # reads it as speech on 100/100 frames, unlike a pure tone or a
    # square wave, which it correctly rejects as non-speech.
    sr = 16000
    t = np.arange(2 * sr) / sr
    signal = sum(
        np.sin(2 * np.pi * f * t) / (i + 1)
        for i, f in enumerate([120, 240, 360, 720, 1200])
    ) * (0.5 + 0.5 * np.sin(2 * np.pi * 3 * t))
    pcm = (np.clip(signal, -1, 1) * 32767).astype("<i2").tobytes()
    confirmed, _ = verifier.verify_pcm(pcm)
    assert confirmed is True
