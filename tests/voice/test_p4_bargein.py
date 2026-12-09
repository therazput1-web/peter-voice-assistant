"""PETER 4.1 P4 tests: barge-in on a file-backed microphone (item 98).

No live microphone exists in this VM, so every test here says what
its audio is: a synthetic tone WAV (labelled synthetic, not speech)
or, where marked, a real Piper-synthesised utterance. The tests prove
the interruption path — WAV frames -> BargeInController -> pipeline
stops the reply early — without ever claiming a live-mic result.
"""

from __future__ import annotations

import io
import time
import wave

import pytest

from peter.voice import bargein as vbarge
from peter.voice.latency import VoiceStageTimer
from peter.voice.pipeline import VoicePipeline
from peter.voice.tts import TTSChunk


# ------------------------------------------------------------------ helpers

def _tone_wav(path, silence_s=0.5, speech_s=1.0, sample_rate=16000):
    """Silence then a loud tone — labelled synthetic, not speech."""
    return vbarge.write_bargein_demo_wav(
        str(path), silence_s=silence_s, speech_s=speech_s,
        sample_rate=sample_rate)


def _silence_wav(path, seconds=2.0, sample_rate=16000):
    n = int(sample_rate * seconds)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(b"\x00\x00" * n)
    return str(path)


def _stereo_wav(path, seconds=0.5):
    n = int(16000 * seconds)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00\x00\x00" * n)
    return str(path)


def _piper_utterance_wav(path, text="रुको, रुको, बस करो"):
    """A real Piper-synthesised utterance WAV (skips without Piper)."""
    pytest.importorskip("piper_tts", reason="piper-tts not installed")
    from peter.piper_tts import PiperSpeaker

    piper = PiperSpeaker(lang="hi")
    if not piper.available():
        pytest.skip("no Piper voice model here")
    wav_bytes = piper.synthesize_wav(text)
    assert wav_bytes, "Piper produced no audio"
    with wave.open(io.BytesIO(wav_bytes), "rb") as src:
        rate = src.getframerate()
        frames = src.readframes(src.getnframes())
    silence = b"\x00\x00" * int(rate * 0.5)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(silence + frames)
    return str(path), rate


class _DandaSpeaker:
    """Fake TTS: one chunk per danda-sentence, ``sentence_s`` apart."""

    def __init__(self, sentence_s=0.5):
        import re

        self._split = re.compile(r"(?<=[।.!?])\s+")
        self.sentence_s = sentence_s
        self.last_engine_used = "fake"
        self.spoken: list[str] = []

    def speak_streaming(self, text):
        # Simulated playback that honours the shared stop flag,
        # like a real interruptible player: STOP_SPEAKING.wait
        # returns True the moment barge-in fires, so the sentence
        # in flight is cut short and never counted as spoken.
        # Without this the fake always finished the in-flight
        # sentence (appending it before yielding), and the last
        # sentence had no later chunk boundary to stop at — so an
        # interruption landing mid-sentence still counted all 4
        # sentences as spoken.
        from peter.speech import STOP_SPEAKING

        for sentence in [
                s.strip() for s in self._split.split((text or "").strip())
                if s.strip()]:
            if STOP_SPEAKING.wait(timeout=self.sentence_s):
                return
            self.spoken.append(sentence)
            yield TTSChunk(sentence, b"RIFF" + sentence.encode(),
                           "fake", self.sentence_s * 1000.0)


REPLY_4 = ("पहला वाक्य है। दूसरा वाक्य है। "
           "तीसरा वाक्य है। चौथा वाक्य है।")


# ------------------------------------------------------------- the adapter

def test_wav_adapter_yields_silence_then_speech_frames(tmp_path) -> None:
    info = _tone_wav(tmp_path / "mic.wav", silence_s=0.5, speech_s=1.0)
    assert info["kind"] == "synthetic-tone"
    adapter = vbarge.WavMicAdapter(str(tmp_path / "mic.wav"))
    assert adapter.sample_rate == 16000
    assert adapter.duration_s == pytest.approx(1.5, abs=0.05)
    assert "not a live microphone" in adapter.source
    frames = list(adapter.frames())
    # 1.5 s at 20 ms frames = 75 frames.
    assert len(frames) == 75
    assert all(is_speech is False for is_speech, _ in frames[:25])
    assert all(is_speech is True for is_speech, _ in frames[25:])
    assert all(len(pcm) == 640 for _, pcm in frames)  # 320 samples x 2 B


def test_wav_adapter_rejects_stereo_and_8bit(tmp_path) -> None:
    _stereo_wav(tmp_path / "stereo.wav")
    with pytest.raises(ValueError, match="mono"):
        list(vbarge.iter_wav_frames(str(tmp_path / "stereo.wav")))
    path8 = str(tmp_path / "eight.wav")
    with wave.open(path8, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(1)
        wav.setframerate(16000)
        wav.writeframes(b"\x80" * 1600)
    with pytest.raises(ValueError, match="16-bit"):
        list(vbarge.iter_wav_frames(path8))


def test_wav_adapter_paces_frames_in_real_time(tmp_path) -> None:
    _tone_wav(tmp_path / "mic.wav", silence_s=0.2, speech_s=0.2)
    adapter = vbarge.WavMicAdapter(str(tmp_path / "mic.wav"))
    started = time.monotonic()
    list(adapter.frames(pace=True))
    assert time.monotonic() - started >= 0.35  # 0.4 s of audio, paced


def test_wav_adapter_classifies_real_piper_speech(tmp_path) -> None:
    path, rate = _piper_utterance_wav(tmp_path / "piper.wav")
    adapter = vbarge.WavMicAdapter(path)
    assert adapter.sample_rate == rate  # Piper rate, not forced to 16 kHz
    frames = list(adapter.frames())
    assert len(frames) > 0
    # The 0.5 s of leading silence is not speech; the utterance is.
    assert all(is_speech is False for is_speech, _ in frames[:10])
    assert any(is_speech for is_speech, _ in frames[25:])


# ------------------------------------------------------- gap tolerance (4.1)

def _speech(n):
    return [(True, b"\x00\x01" * 320) for _ in range(n)]


def _silence(n):
    return [(False, b"\x00\x00" * 320) for _ in range(n)]


def test_bargein_bridges_short_word_gaps() -> None:
    # 200 ms speech, a 100 ms word gap, 250 ms more speech: the gap
    # is inside the 150 ms tolerance, so the run reaches 450 ms.
    stopped: list = []
    controller = vbarge.BargeInController(
        min_speech_ms=400, on_interrupt=lambda i: stopped.append(i))
    assert controller.monitor(_speech(10) + _silence(5) + _speech(13)) is not None
    assert len(stopped) == 1


def test_bargein_resets_on_a_long_gap() -> None:
    # 200 ms speech, a 500 ms silence, 200 ms speech: the long gap
    # resets the run, so neither burst reaches 400 ms.
    stopped: list = []
    controller = vbarge.BargeInController(
        min_speech_ms=400, on_interrupt=lambda i: stopped.append(i))
    assert controller.monitor(
        _speech(10) + _silence(25) + _speech(10) + _silence(10)) is None
    assert stopped == []


# ------------------------------------------------------- pipeline end to end

def test_pipeline_stops_reply_on_file_backed_barge_in(tmp_path) -> None:
    _tone_wav(tmp_path / "mic.wav", silence_s=0.4, speech_s=1.2)
    mic = vbarge.WavMicAdapter(str(tmp_path / "mic.wav"))
    controller = vbarge.BargeInController(min_speech_ms=400)
    speaker = _DandaSpeaker(sentence_s=0.5)
    pipeline = VoicePipeline(answer=lambda _q: REPLY_4, speaker=speaker,
                             barge_in=controller, lang="hi",
                             cache_first_chunk=False)
    turn = pipeline.handle_voice_text(
        "demo", timer=VoiceStageTimer(),
        barge_in_frames=mic.frames(pace=True))
    assert turn.interrupted is True
    assert controller.last_interruption is not None
    # 4 sentences at 0.5 s each; the interruption lands ~0.8 s in,
    # so the reply must stop before the 4th sentence.
    assert len(speaker.spoken) < 4
    assert len(speaker.spoken) >= 1
    assert controller.last_interruption.reply_progress > 0.0
    assert len(controller.last_interruption.captured_pcm) > 0


def test_pipeline_speaks_full_reply_when_mic_is_silent(tmp_path) -> None:
    _silence_wav(tmp_path / "quiet.wav", seconds=2.0)
    mic = vbarge.WavMicAdapter(str(tmp_path / "quiet.wav"))
    controller = vbarge.BargeInController(min_speech_ms=400)
    speaker = _DandaSpeaker(sentence_s=0.2)
    pipeline = VoicePipeline(answer=lambda _q: REPLY_4, speaker=speaker,
                             barge_in=controller, lang="hi",
                             cache_first_chunk=False)
    turn = pipeline.handle_voice_text(
        "demo", timer=VoiceStageTimer(),
        barge_in_frames=mic.frames(pace=True))
    assert turn.interrupted is False
    assert controller.last_interruption is None
    assert len(speaker.spoken) == 4


def test_pipeline_ignores_a_short_blip_on_the_file_mic(tmp_path) -> None:
    # 0.1 s of tone (a cough) then silence: below the 400 ms bar.
    _tone_wav(tmp_path / "cough.wav", silence_s=0.2, speech_s=0.1)
    mic = vbarge.WavMicAdapter(str(tmp_path / "cough.wav"))
    controller = vbarge.BargeInController(min_speech_ms=400)
    speaker = _DandaSpeaker(sentence_s=0.2)
    pipeline = VoicePipeline(answer=lambda _q: REPLY_4, speaker=speaker,
                             barge_in=controller, lang="hi",
                             cache_first_chunk=False)
    turn = pipeline.handle_voice_text(
        "demo", timer=VoiceStageTimer(),
        barge_in_frames=mic.frames(pace=True))
    assert turn.interrupted is False
    assert len(speaker.spoken) == 4


def test_pipeline_barge_in_with_real_piper_utterance(tmp_path) -> None:
    path, _rate = _piper_utterance_wav(tmp_path / "piper.wav")
    mic = vbarge.WavMicAdapter(path)
    controller = vbarge.BargeInController(min_speech_ms=400)
    # 0.9 s per sentence (as in the demo): Piper's utterance has
    # word gaps, so the 400 ms sustained-speech run only completes
    # ~2 s in — a 2 s speaking window would end first.
    speaker = _DandaSpeaker(sentence_s=0.9)
    pipeline = VoicePipeline(answer=lambda _q: REPLY_4, speaker=speaker,
                             barge_in=controller, lang="hi",
                             cache_first_chunk=False)
    turn = pipeline.handle_voice_text(
        "demo", timer=VoiceStageTimer(),
        barge_in_frames=mic.frames(pace=True))
    assert turn.interrupted is True
    assert len(speaker.spoken) < 4


# ------------------------------------------------------------------- demo

def test_demo_script_demonstrates_barge_in_with_tone(tmp_path, capsys) -> None:
    import sys

    sys.path.insert(0, "scripts")
    from demo_bargein import main

    rc = main(["--tone", "--sentence-s", "0.3", "--silence-s", "0.3"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "BARGE-IN DEMONSTRATED" in out
    assert "NOT a live microphone" in out


def test_demo_script_reports_no_interruption_for_silence(tmp_path, capsys) -> None:
    import sys

    quiet = _silence_wav(tmp_path / "quiet.wav", seconds=2.0)
    sys.path.insert(0, "scripts")
    from demo_bargein import main

    rc = main(["--wav", quiet, "--sentence-s", "0.3"])
    assert rc == 1
    out = capsys.readouterr().out
    assert "BARGE-IN NOT DEMONSTRATED" in out
    assert "NOT a live microphone" in out
