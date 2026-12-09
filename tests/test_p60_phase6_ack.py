"""PETER 6.0 Phase 6 — slow-turn acknowledgement wiring.

The acknowledgement is filler speech spoken while a slow reply is
generated: it fires only when the answer has not arrived within
``ack_delay_s``, never for a fast local-skill reply, honours a 30 s
cooldown across turns, never repeats the same phrase twice in a row,
never blocks reply generation (threaded), and never crashes the turn
when the speaker fails. No real model, no network; fake speaker /
answer and a deterministic clock for the cooldown.
"""

from __future__ import annotations

import threading
import time

from peter.voice import acknowledge as ack
from peter.voice import pipeline as vpipe
from peter.voice.tts import TTSChunk


class _FakeClock:
    """Deterministic clock for the acknowledgement cooldown."""

    def __init__(self, now: float = 100.0):
        self.now = now

    def __call__(self) -> float:
        return self.now


class _RecordingSpeaker:
    """Fake speaker recording every speak_streaming call + time."""

    def __init__(self):
        self.calls: list[tuple[str, float]] = []
        self.spoken: list[str] = []
        self.last_engine_used = "fake"

    def speak_streaming(self, text):
        self.calls.append((text, time.monotonic()))
        self.spoken.append(text)
        yield TTSChunk(text, b"RIFF" + text.encode(), "fake", 1.0)


class _RaisingSpeaker(_RecordingSpeaker):
    """Fails on acknowledgement phrases, works for real replies."""

    def speak_streaming(self, text):
        if text in ack.acknowledgements("hi") + ack.acknowledgements("en"):
            raise RuntimeError("speaker blew up on the ack")
        yield from super().speak_streaming(text)


def _slow_answer(delay_s: float, reply: str = "Slow reply here."):
    """An answer callable that takes ``delay_s`` before replying."""
    started = threading.Event()
    finished: dict[str, float] = {}

    def answer(_query):
        started.set()
        time.sleep(delay_s)
        finished["at"] = time.monotonic()
        return reply

    answer.started = started  # type: ignore[attr-defined]
    answer.finished = finished  # type: ignore[attr-defined]
    return answer


def _pipeline(answer, speaker, clock=None, **kwargs):
    return vpipe.VoicePipeline(
        answer=answer, speaker=speaker, lang="hi",
        ack_delay_s=0.05, clock=clock or _FakeClock(), **kwargs,
    )


# ------------------------------------------------------------ ack fires
def test_ack_fires_on_slow_llm_path_turn() -> None:
    speaker = _RecordingSpeaker()
    pipeline = _pipeline(_slow_answer(0.3), speaker)
    turn = pipeline.handle_voice_text("कुछ बताओ")
    assert turn.acknowledged is True
    assert turn.ack_phrase in ack.acknowledgements("hi")
    # The acknowledgement is spoken before the reply.
    assert speaker.spoken[0] == turn.ack_phrase
    assert speaker.spoken[-1] == "Slow reply here."
    assert turn.reply == "Slow reply here."


def test_no_ack_on_fast_local_skill_turn() -> None:
    speaker = _RecordingSpeaker()
    pipeline = _pipeline(lambda q: "Samay subah ke nau baje hain.", speaker)
    turn = pipeline.handle_voice_text("समय क्या है")
    assert turn.acknowledged is False
    assert turn.ack_phrase is None
    assert speaker.spoken == ["Samay subah ke nau baje hain."]
    assert pipeline.last_ack is None
    assert pipeline.last_ack_at is None


def test_ack_disabled_is_byte_identical_to_before() -> None:
    speaker = _RecordingSpeaker()
    pipeline = _pipeline(
        _slow_answer(0.3), speaker, ack_enabled=False)
    turn = pipeline.handle_voice_text("kuch batao")
    assert turn.acknowledged is False
    assert speaker.spoken == ["Slow reply here."]


# ------------------------------------------------------------- cooldown
def test_cooldown_suppresses_repeat_within_30_seconds() -> None:
    clock = _FakeClock(now=100.0)
    speaker = _RecordingSpeaker()
    pipeline = _pipeline(_slow_answer(0.3), speaker, clock=clock)
    first = pipeline.handle_voice_text("पहला सवाल")
    assert first.acknowledged is True
    assert pipeline.last_ack == first.ack_phrase
    assert pipeline.last_ack_at == 100.0

    clock.now = 110.0  # 10 s later: inside the 30 s cooldown.
    second = pipeline.handle_voice_text("दूसरा सवाल")
    assert second.acknowledged is False
    assert second.ack_phrase is None
    # Cooldown state is untouched by the suppressed turn.
    assert pipeline.last_ack == first.ack_phrase
    assert pipeline.last_ack_at == 100.0
    # Only one acknowledgement was ever spoken.
    acks = [s for s in speaker.spoken
            if s in ack.acknowledgements("hi")]
    assert len(acks) == 1


def test_different_phrase_after_cooldown_expires() -> None:
    clock = _FakeClock(now=100.0)
    speaker = _RecordingSpeaker()
    pipeline = _pipeline(_slow_answer(0.3), speaker, clock=clock)
    first = pipeline.handle_voice_text("पहला सवाल")
    clock.now = 131.0  # 31 s later: cooldown expired.
    second = pipeline.handle_voice_text("दूसरा सवाल")
    assert second.acknowledged is True
    assert second.ack_phrase is not None
    assert second.ack_phrase != first.ack_phrase
    assert pipeline.last_ack == second.ack_phrase
    assert pipeline.last_ack_at == 131.0


# ------------------------------------------------- threading / no block
def test_ack_does_not_delay_or_block_reply_generation() -> None:
    speaker = _RecordingSpeaker()
    answer = _slow_answer(0.6)
    pipeline = _pipeline(answer, speaker)
    started = time.monotonic()
    turn = pipeline.handle_voice_text("kuch batao")
    elapsed = time.monotonic() - started
    assert turn.reply == "Slow reply here."
    # The acknowledgement was spoken WHILE the answer was still
    # running — before the answer thread finished.
    ack_at = speaker.calls[0][1]
    assert ack_at < answer.finished["at"]
    # Total wall time is the slow answer, not answer + ack serially:
    # the ack ran concurrently with generation.
    assert elapsed < 1.2


def test_answer_exception_still_propagates() -> None:
    def broken(_query):
        raise ValueError("agent exploded")

    speaker = _RecordingSpeaker()
    pipeline = _pipeline(broken, speaker)
    try:
        pipeline.handle_voice_text("kuch batao")
    except ValueError as exc:
        assert "agent exploded" in str(exc)
    else:
        raise AssertionError("expected ValueError to propagate")


# ------------------------------------------------------- speaker faults
def test_ack_failure_never_crashes_the_turn() -> None:
    speaker = _RaisingSpeaker()
    pipeline = _pipeline(_slow_answer(0.3), speaker)
    turn = pipeline.handle_voice_text("kuch batao")
    # The ack raised, the turn still completed with its reply.
    assert turn.reply == "Slow reply here."
    assert speaker.spoken == ["Slow reply here."]
    # A failed ack does not consume the cooldown.
    assert turn.acknowledged is False
    assert pipeline.last_ack is None


def test_ack_skipped_when_speaker_is_absent() -> None:
    # No speaker injected: the lazy real speaker has no model here,
    # so speak_streaming yields no-audio chunks — the turn must still
    # complete and the ack must not crash it.
    pipeline = vpipe.VoicePipeline(
        answer=_slow_answer(0.2), lang="hi", ack_delay_s=0.05,
        clock=_FakeClock(),
    )
    turn = pipeline.handle_voice_text("kuch batao")
    assert turn.reply == "Slow reply here."


# ------------------------------------------- PIN / confirmation safety
def test_ack_never_fires_on_pending_confirmation_turn() -> None:
    speaker = _RecordingSpeaker()
    pipeline = _pipeline(
        _slow_answer(0.3), speaker,
        confirmation_pending=lambda: True,
    )
    turn = pipeline.handle_voice_text("haan, confirm karo")
    assert turn.acknowledged is False
    assert speaker.spoken == ["Slow reply here."]
    assert pipeline.last_ack is None


def test_broken_confirmation_hook_fails_closed_without_crashing() -> None:
    def broken_hook():
        raise RuntimeError("hook blew up")

    speaker = _RecordingSpeaker()
    pipeline = _pipeline(
        _slow_answer(0.3), speaker, confirmation_pending=broken_hook)
    turn = pipeline.handle_voice_text("kuch batao")
    assert turn.acknowledged is False
    assert turn.reply == "Slow reply here."


# ------------------------------------------------------------- tracing
def test_ack_is_recorded_in_turn_and_trace() -> None:
    class _Tracer:
        def __init__(self):
            self.records: list[dict] = []

        def record(self, entry):
            self.records.append(entry)
            return "trace-ack-1"

    tracer = _Tracer()
    speaker = _RecordingSpeaker()
    pipeline = _pipeline(_slow_answer(0.3), speaker)
    pipeline.tracer = tracer
    turn = pipeline.handle_voice_text("kuch batao")
    assert turn.acknowledged is True
    assert turn.to_dict()["acknowledged"] is True
    assert turn.to_dict()["ack_phrase"] == turn.ack_phrase
    assert tracer.records[0]["acknowledged"] is True
    assert tracer.records[0]["ack_phrase"] == turn.ack_phrase
    assert "acknowledgement" in turn.stages
