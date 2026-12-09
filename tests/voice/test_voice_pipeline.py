"""Phase 4 voice tests: Bhojpuri honesty, voice auth (G12), languages, pipeline.

The honesty rules are pinned here: the Bhojpuri fallback must never
be labelled real Bhojpuri, and voice alone must never authorise a
sensitive action, however high the voice score.
"""

from __future__ import annotations

import pytest

from peter.voice import auth as vauth
from peter.voice import bhojpuri as vbho
from peter.voice import languages as vlang
from peter.voice import pipeline as vpipe


# --------------------------------------------------------------- bhojpuri
def test_bhojpuri_status_says_no_real_voice() -> None:
    status = vbho.bhojpuri_tts_status()
    assert status["real_bhojpuri_voice"] is False
    assert status["piper_bhojpuri_voice"] is False
    assert "401" in status["mms_tts_bho"]
    assert status["fallback"] == "hindi-voice (labelled)"
    assert "Hindi pronunciation" in status["fallback_disclosure"]


def test_bhojpuri_fallback_is_labelled_as_what_it_is() -> None:
    speaker = vbho.BhojpuriSpeaker(
        synthesize_fn=lambda text: b"RIFF" + text.encode("utf-8"))
    wav, label = speaker.speak("रउरा कइसे बानी")
    assert wav is not None
    assert label == "fallback-hindi-voice"
    assert label != "real-bhojpuri"


def test_bhojpuri_fallback_reports_none_when_no_voice(monkeypatch) -> None:
    monkeypatch.setenv("PETER_BHOJPURI_CLOUD", "")
    speaker = vbho.BhojpuriSpeaker(synthesize_fn=lambda text: None)
    wav, label = speaker.speak("रउरा कइसे बानी")
    assert wav is None
    assert label == "none"


def test_bhojpuri_cloud_needs_explicit_opt_in_plus_key(monkeypatch) -> None:
    # Opt-in without a key: no cloud, falls back honestly.
    monkeypatch.setenv("PETER_BHOJPURI_CLOUD", "panini")
    monkeypatch.delenv("PETER_BHOJPURI_CLOUD_KEY", raising=False)
    speaker = vbho.BhojpuriSpeaker(
        synthesize_fn=lambda text: b"RIFF" + text.encode("utf-8"))
    _, label = speaker.speak("रउरा कइसे बानी")
    assert label == "fallback-hindi-voice"
    status = vbho.bhojpuri_tts_status()
    assert status["cloud_opt_in"] is False


def test_bhojpuri_real_voice_label_is_unreachable_without_a_file() -> None:
    # The "fallback-hindi-voice" label requires the Hindi Piper voice
    # to actually synthesise; without piper-tts the fallback produces
    # nothing and the label is "none". Skip honestly when piper-tts
    # is absent — do not fake a Piper voice.
    pytest.importorskip(
        "piper_tts", reason="piper-tts not installed; no Hindi voice to fall back to"
    )
    speaker = vbho.BhojpuriSpeaker(real_voice_path="/nonexistent/bho.onnx")
    wav, label = speaker.speak("रउरा कइसे बानी")
    assert label == "fallback-hindi-voice"


# -------------------------------------------------------------------- auth
def test_voice_alone_never_authorizes_even_with_perfect_score() -> None:
    allowed, reason = vauth.authorize_sensitive(
        pin_verified=False, voice_score=0.99, action="UPI payment")
    assert allowed is False
    assert "PIN required" in reason
    assert "0.99" in reason  # the score is recorded, it changes nothing


def test_pin_authorizes_and_voice_is_only_a_hint() -> None:
    allowed, reason = vauth.authorize_sensitive(
        pin_verified=True, voice_score=0.85, action="UPI payment")
    assert allowed is True
    assert "PIN" in reason
    assert "identification only" in reason


def test_pin_authorizes_without_any_voice_score() -> None:
    allowed, _ = vauth.authorize_sensitive(pin_verified=True)
    assert allowed is True


def test_voice_alone_refused_without_a_score_too() -> None:
    allowed, _ = vauth.authorize_sensitive(pin_verified=False)
    assert allowed is False


def test_sensitive_action_gate_names_the_pin() -> None:
    assert "PIN" in vauth.sensitive_action_gate("UPI payment")


def test_identify_returns_none_without_enrollment(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    name, score = vauth.identify_speaker(
        b"\x00\x00" * 16000,
        voiceprint_path=str(tmp_path / "voiceprint.json"),
    )
    assert name is None
    assert score == 0.0


# --------------------------------------------------------------- languages
#: Measured 2 Dec 2026 (docs/multilingual.md §6, 12 everyday
#: commands per language): Marathi WER 0.042, Tamil 0.222,
#: Bengali 0.097 — Sherpa IndicConformer STT + Piper TTS, 12/12
#: synthesised each. PETER 5.0 Phase 3, task 3.9/3.10: mr/ta/bn
#: are "full" (measured), not "groundwork".
MEASURED_VOICE = {
    "mr": {"tts_voice": "mr_IN-google-medium"},
    "ta": {"tts_voice": "ta_IN-rasa_female-medium"},
    "bn": {"tts_voice": "bn_BD-google-medium"},
}


def test_language_registry_statuses() -> None:
    assert vlang.LANGUAGES["hi"]["stt_status"] == "full"
    assert vlang.LANGUAGES["en"]["stt_status"] == "partial"
    assert vlang.LANGUAGES["bho"]["stt_status"] == "partial"
    assert vlang.LANGUAGES["bho"]["stt_model"] is None
    for code in ("mr", "ta", "bn"):
        assert vlang.LANGUAGES[code]["stt_status"] == "full"
        assert vlang.LANGUAGES[code]["tts"] is not None
        assert vlang.LANGUAGES[code]["tts_voice"] == MEASURED_VOICE[code]["tts_voice"]


def test_detect_language_by_script_and_markers() -> None:
    assert vlang.detect_language("समय क्या है") == "hi"
    assert vlang.detect_language("रउरा कइसे बानी") == "bho"
    assert vlang.detect_language("আমি ভালো আছি") == "bn"
    assert vlang.detect_language("நான் நன்றாக இருக்கிறேன்") == "ta"
    assert vlang.detect_language("what time is it") == "en"
    assert vlang.detect_language("raur ka haal ba") == "bho"


def test_stt_language_for_bhojpuri_is_hindi() -> None:
    assert vlang.stt_language_for("bho") == "hi"
    assert vlang.stt_language_for("hi") == "hi"
    assert vlang.stt_language_for("mr") == "mr"


def test_detect_script() -> None:
    assert vlang.detect_script("समय") == "devanagari"
    assert vlang.detect_script("hello") == "latin"
    assert vlang.detect_script("") == "latin"


# ---------------------------------------------------------------- pipeline
class _FakeSTT:
    def __init__(self, text):
        self.text = text
        self.backend = "fake-stt"
        self.error = None

    def available(self):
        return True

    def transcribe_pcm(self, pcm):
        from peter.voice.stt import STTResult

        return STTResult(self.text, self.backend, "hi", decode_ms=1.0)


class _FakeSpeaker:
    def __init__(self):
        self.spoken: list[str] = []
        self.last_engine_used = "fake"

    def speak_streaming(self, text):
        from peter.voice.tts import TTSChunk

        for sentence in text.split(". "):
            sentence = sentence.strip()
            if not sentence:
                continue
            if not sentence.endswith("."):
                sentence += "."
            self.spoken.append(sentence)
            yield TTSChunk(sentence, b"RIFF" + sentence.encode(), "fake", 1.0)


class _FakeTracer:
    def __init__(self):
        self.records: list[dict] = []

    def record(self, turn):
        self.records.append(turn)
        return "trace-test-1"


def test_pipeline_voice_text_to_spoken_answer() -> None:
    tracer = _FakeTracer()
    pipeline = vpipe.VoicePipeline(
        answer=lambda q: "Samay subah ke nau baje hain.",
        speaker=_FakeSpeaker(), tracer=tracer, lang="hi",
    )
    turn = pipeline.handle_voice_text("समय क्या है")
    assert turn.reply == "Samay subah ke nau baje hain."
    assert turn.language == "hi"
    assert turn.trace_id == "trace-test-1"
    assert turn.stages["response_start_ms"] >= 0.0
    assert turn.stages["first_audio_ms"] >= 0.0
    assert len(tracer.records) == 1
    assert tracer.records[0]["voice"] is True
    assert tracer.records[0]["chunks"] == 1
    assert tracer.records[0]["language"] == "hi"


def test_pipeline_voice_pcm_uses_stt_then_agent() -> None:
    tracer = _FakeTracer()
    pipeline = vpipe.VoicePipeline(
        answer=lambda q: f"Reply to {q}.",
        stt=_FakeSTT("समय क्या है"),
        speaker=_FakeSpeaker(), tracer=tracer, lang="hi",
    )
    turn = pipeline.handle_voice_pcm(b"\x00\x00" * 16000)
    assert turn.query == "समय क्या है"
    assert turn.reply == "Reply to समय क्या है."
    assert tracer.records[0]["stt_backend"] == "fake-stt"


def test_pipeline_records_budgets_in_trace() -> None:
    tracer = _FakeTracer()
    pipeline = vpipe.VoicePipeline(
        answer=lambda q: "Reply.", speaker=_FakeSpeaker(),
        tracer=tracer, lang="hi",
    )
    turn = pipeline.handle_voice_text("hello")
    assert "response_start" in turn.budgets
    assert "first_audio" in turn.budgets
    assert tracer.records[0]["budgets"] == turn.budgets


def test_continuation_is_opt_in_only() -> None:
    off = vpipe.ContinuationSession(enabled=False)
    off.open()
    assert off.should_listen_again() is False
    on = vpipe.ContinuationSession(enabled=True, window_s=8.0)
    assert on.should_listen_again() is False  # not opened yet
    on.open()
    assert on.should_listen_again() is True
    on.close()
    assert on.should_listen_again() is False


def test_continuation_window_expires(monkeypatch) -> None:
    import time as _time

    session = vpipe.ContinuationSession(enabled=True, window_s=8.0)
    session.open()
    assert session.should_listen_again() is True
    real_monotonic = _time.monotonic
    monkeypatch.setattr(_time, "monotonic", lambda: real_monotonic() + 9.0)
    assert session.should_listen_again() is False


def test_pipeline_marks_continuation_turns() -> None:
    tracer = _FakeTracer()
    pipeline = vpipe.VoicePipeline(
        answer=lambda q: "Reply.", speaker=_FakeSpeaker(),
        tracer=tracer, lang="hi",
    )
    turn = pipeline.handle_voice_text("hello", continuation=True)
    assert turn.continuation is True
    assert tracer.records[0]["continuation"] is True


def test_answer_via_agent_speaks_proposal_note_not_dict(tmp_path) -> None:
    # A write tool (set a timer) is proposed, not executed: the voice
    # reply must be the human-readable note, never a dict repr.
    from peter.assistant import Assistant
    from peter.config import Config

    assistant = Assistant(Config.load(None), str(tmp_path), text_mode=True)
    reply = assistant._answer_via_agent("set a timer for 5 minutes")
    assert "Say yes to confirm" in reply
    assert "{'tool'" not in reply
    assert "timer" in reply.lower()


class _UnavailableSTT:
    backend = "sherpa-indicconformer"
    error = "no-model"

    def available(self):
        return False

    def transcribe_pcm(self, pcm):
        from peter.voice.stt import STTResult

        return STTResult("", self.backend, "hi")


def test_pipeline_says_so_when_stt_is_unavailable() -> None:
    tracer = _FakeTracer()
    pipeline = vpipe.VoicePipeline(
        answer=lambda q: "Reply.", stt=_UnavailableSTT(),
        speaker=_FakeSpeaker(), tracer=tracer, lang="hi",
    )
    turn = pipeline.handle_voice_pcm(b"\x00\x00" * 16000)
    assert "unavailable" in turn.reply
    assert "no-model" in turn.reply
    assert turn.query == ""
    assert tracer.records[0]["stt_backend"] == "sherpa-indicconformer"
