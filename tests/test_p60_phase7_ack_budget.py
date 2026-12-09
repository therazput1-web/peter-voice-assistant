"""PETER 6.0 Phase 7 — ack-aware 1C.3 latency-budget decision.

Decision (recorded in ``peter/voice/latency.py`` and the tracker
1C.3 row): a slow-turn acknowledgement does NOT satisfy 1C.3.
1C.3 keeps measuring end-of-speech to the first audio of the REAL
reply; the acknowledgement is filler speech, not the response, and
counting it would turn the measured Phase 4 miss (2,641/4,094 ms)
into a pass by redefinition instead of by engineering. The
user-hears-something time is tracked separately as
``first_audible_ms`` (informational, no budget), so a turn can show
both numbers and neither hides the other. No real speaker or model;
fake clocks / fake speaker and answer.
"""

from __future__ import annotations

import time

import pytest

from peter.voice import latency as vlat
from peter.voice import pipeline as vpipe
from peter.voice.tts import TTSChunk


class _FakeMonotonic:
    """Controllable time.monotonic for VoiceStageTimer tests."""

    def __init__(self, now: float = 1000.0):
        self.now = now

    def __call__(self) -> float:
        return self.now


class _RecordingSpeaker:
    """Fake speaker recording every speak_streaming call."""

    def __init__(self):
        self.spoken: list[str] = []
        self.last_engine_used = "fake"

    def speak_streaming(self, text):
        self.spoken.append(text)
        yield TTSChunk(text, b"RIFF" + text.encode(), "fake", 1.0)


def _slow_answer(delay_s: float, reply: str = "Slow reply here."):
    """An answer callable that takes ``delay_s`` before replying."""

    def answer(_query):
        time.sleep(delay_s)
        return reply

    return answer


# ------------------------------------------------- timer level, fake clock

def test_ack_audio_does_not_satisfy_1c3(monkeypatch) -> None:
    clock = _FakeMonotonic(now=1000.0)
    monkeypatch.setattr("time.monotonic", clock)
    timer = vlat.VoiceStageTimer()
    clock.now = 1000.7  # acknowledgement audio at +700 ms
    timer.mark_ack_audio()
    clock.now = 1002.9
    timer.mark_reply_ready()
    clock.now = 1003.0  # real reply first audio at +3,000 ms
    timer.mark_first_audio()
    stages = timer.as_dict()
    assert stages["response_start_ms"] == pytest.approx(3000.0)
    assert stages["first_audible_ms"] == pytest.approx(700.0)
    assert stages["first_audio_ms"] == pytest.approx(100.0)
    # The user heard something quickly — but 1C.3 is still MISSED:
    # the acknowledgement is not the response.
    check = vlat.check_voice_budgets(stages, had_audio=True)
    assert check["response_start"] is False
    assert check["first_audio"] is True


def test_no_ack_first_audible_equals_response_start(monkeypatch) -> None:
    clock = _FakeMonotonic(now=500.0)
    monkeypatch.setattr("time.monotonic", clock)
    timer = vlat.VoiceStageTimer()
    clock.now = 500.4
    timer.mark_reply_ready()
    clock.now = 501.2  # real reply first audio at +1,200 ms
    timer.mark_first_audio()
    stages = timer.as_dict()
    assert stages["first_audible_ms"] == pytest.approx(1200.0)
    assert stages["first_audible_ms"] == stages["response_start_ms"]


def test_silent_turn_reports_zero_first_audible(monkeypatch) -> None:
    clock = _FakeMonotonic(now=1000.0)
    monkeypatch.setattr("time.monotonic", clock)
    timer = vlat.VoiceStageTimer()
    stages = timer.as_dict()
    assert stages["first_audible_ms"] == 0.0
    assert stages["response_start_ms"] == 0.0
    assert stages["first_audio_ms"] == 0.0


def test_ack_after_reply_audio_does_not_move_first_audible(
        monkeypatch) -> None:
    # Timer-level only (the pipeline never speaks the ack after the
    # reply): the earliest audio wins, whichever it was.
    clock = _FakeMonotonic(now=1000.0)
    monkeypatch.setattr("time.monotonic", clock)
    timer = vlat.VoiceStageTimer()
    clock.now = 1000.8
    timer.mark_first_audio()
    clock.now = 1000.9
    timer.mark_ack_audio()
    assert timer.first_audible_ms() == pytest.approx(800.0)


def test_mark_ack_audio_is_first_call_wins(monkeypatch) -> None:
    clock = _FakeMonotonic(now=1000.0)
    monkeypatch.setattr("time.monotonic", clock)
    timer = vlat.VoiceStageTimer()
    clock.now = 1000.7
    timer.mark_ack_audio()
    clock.now = 1000.9  # a second ack chunk must not move the mark
    timer.mark_ack_audio()
    clock.now = 1003.0
    timer.mark_first_audio()
    assert timer.first_audible_ms() == pytest.approx(700.0)


def test_first_audible_is_never_judged_by_check_voice_budgets() -> None:
    # first_audible_ms is informational: it must not leak into the
    # verdict, and it must not invent a budget of its own.
    check = vlat.check_voice_budgets(
        {"response_start_ms": 3000.0, "first_audio_ms": 100.0,
         "first_audible_ms": 700.0}, had_audio=True)
    assert check == {
        "response_start": False, "first_audio": True, "stages": [],
    }


def test_format_voice_latency_reports_first_audible_when_present() -> None:
    text = vlat.format_voice_latency(
        {"response_start_ms": 3000.0, "first_audio_ms": 100.0,
         "first_audible_ms": 700.0})
    assert "response_start=3000ms" in text
    assert "first_audible=700ms" in text
    assert "not 1C.3" in text
    # Old dicts without the key are unchanged (no invented 0 ms).
    old = vlat.format_voice_latency(
        {"response_start_ms": 800.0, "first_audio_ms": 200.0})
    assert "first_audible" not in old


def test_1c3_budget_threshold_unchanged() -> None:
    # The decision redefines nothing: the bar stays 1,000 ms.
    assert vlat.RESPONSE_START_MS == 1000.0
    assert vlat.FIRST_AUDIO_MS == 300.0


# ------------------------------------------------------- pipeline level

def test_slow_acknowledged_turn_still_misses_1c3() -> None:
    speaker = _RecordingSpeaker()
    pipeline = vpipe.VoicePipeline(
        answer=_slow_answer(1.5), speaker=speaker, lang="hi",
        ack_delay_s=0.05, clock=lambda: 100.0)
    turn = pipeline.handle_voice_text("kuch batao")
    assert turn.acknowledged is True
    # The user heard the acknowledgement quickly...
    assert 0.0 < turn.stages["first_audible_ms"] < 1000.0
    # ...but the real reply was slow, so 1C.3 is still MISSED:
    # the acknowledgement does not satisfy it.
    assert turn.stages["response_start_ms"] > 1200.0
    assert turn.budgets["response_start"] is False
    assert turn.stages["first_audible_ms"] < turn.stages["response_start_ms"]
    assert speaker.spoken[0] == turn.ack_phrase
    assert "first_audible_ms" in turn.to_dict()["stages_ms"]


def test_fast_unacknowledged_turn_first_audible_equals_response_start() -> None:
    speaker = _RecordingSpeaker()
    pipeline = vpipe.VoicePipeline(
        answer=lambda _q: "Samay subah ke nau baje hain.",
        speaker=speaker, lang="hi", ack_delay_s=0.05,
        clock=lambda: 100.0)
    turn = pipeline.handle_voice_text("समय क्या है")
    assert turn.acknowledged is False
    assert turn.stages["first_audible_ms"] == turn.stages["response_start_ms"]
    assert turn.stages["first_audible_ms"] > 0.0
