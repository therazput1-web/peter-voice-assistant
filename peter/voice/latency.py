"""Per-stage voice latency budgets (PETER 4.0, Phase 4, V3.3/V3.4).

Two different budgets from the brief — they are NOT the same number,
and confusing them was a flagged ambiguity (tracker, audit note (a)):

* **Response start (1C.3):** the user hears *something* — the first
  audible output — within **1,000 ms** of end-of-speech. This is the
  whole fast path: wake-word check + VAD endpointing + STT decode +
  agent reply + first TTS audio. A local-skill reply can meet it; an
  LLM reply usually cannot, and the measurement must say so instead
  of pretending otherwise.
* **First audio (2E.28):** once the reply text is ready, the first
  audio chunk must leave the speaker within **300 ms**. This is a
  TTS-only budget: synthesis of the first sentence must not block on
  synthesising the whole reply.

The per-stage engineering budgets below are *measurement* budgets,
not brief requirements: they exist so a missed top-level budget can
be blamed on a stage instead of on "voice is slow". They were set
from the Phase 4 measurements in ``docs/voice/phase4-eval.md``
(VM numbers — re-measure on the phone before treating any of them
as a ship gate).

Every voice turn records its stages through :class:`VoiceStageTimer`
and the result is written into the Phase 1 trace log
(:mod:`peter.trace`) by :mod:`peter.voice.pipeline`, so a slow turn
can be replayed stage by stage.
"""

from __future__ import annotations

import time

# --- Brief budgets (do not change without a tracker note) -------------
#: 1C.3: response starts within 1 s of end-of-speech.
RESPONSE_START_MS = 1000.0
#: 2E.28: first audio within 300 ms of the reply text being ready.
FIRST_AUDIO_MS = 300.0

# --- Per-stage engineering budgets (measurement aids, VM-tuned) -------
#: Wake-word score of one 2 s audio window (OpenWakeWord, VM).
WAKE_SCORE_MS = 500.0
#: VAD endpointing: time from last speech to the stop decision.
#: Bounded below by ``silence_after_speech`` in endpointing config;
#: the budget is the *extra* decision time on top of that wait.
ENDPOINT_DECISION_MS = 200.0
#: One STT decode of a VAD segment (IndicConformer int8, VM RTF 0.066).
STT_DECODE_MS = 500.0
#: Agent reply for a local skill (matches peter.latency.BUDGETS).
AGENT_LOCAL_MS = 2000.0
#: Synthesis of the first TTS sentence (Piper Hindi, VM).
TTS_FIRST_CHUNK_MS = 300.0

#: Stage name -> budget in ms. Stages with no entry are recorded but
#: not judged (e.g. ``llm`` — the model, not the voice path, owns it).
STAGE_BUDGETS_MS = {
    "wake_score": WAKE_SCORE_MS,
    "endpoint_decision": ENDPOINT_DECISION_MS,
    "stt_decode": STT_DECODE_MS,
    "agent_local": AGENT_LOCAL_MS,
    "tts_first_chunk": TTS_FIRST_CHUNK_MS,
}

#: The two brief budgets, as a dict for reports.
BRIEF_BUDGETS_MS = {
    "response_start_ms": RESPONSE_START_MS,
    "first_audio_ms": FIRST_AUDIO_MS,
}


class VoiceStageTimer:
    """Milliseconds per stage for one voice turn.

    Usage: create at end-of-speech, :meth:`mark` each stage as it
    starts, :meth:`stop` it when it ends. :meth:`response_start_ms`
    is the whole turn up to first audio; :meth:`first_audio_ms` is
    reply-ready to first-audio-out.
    """

    def __init__(self) -> None:
        self.stages: dict[str, float] = {}
        self._marks: dict[str, float] = {}
        self._started_at = time.monotonic()
        self._reply_ready_at: float | None = None
        self._first_audio_at: float | None = None

    def mark(self, stage: str) -> None:
        """Remember the current time under ``stage``."""
        self._marks[stage] = time.monotonic()

    def stop(self, stage: str) -> float:
        """Milliseconds since :meth:`mark` for ``stage`` (0 if unmarked)."""
        started = self._marks.get(stage)
        if started is None:
            return 0.0
        elapsed = (time.monotonic() - started) * 1000.0
        self.stages[stage] = elapsed
        return elapsed

    def mark_reply_ready(self) -> None:
        """The reply text is complete; the first-audio clock starts."""
        self._reply_ready_at = time.monotonic()

    def mark_first_audio(self) -> None:
        """The first audio chunk left the speaker."""
        self._first_audio_at = time.monotonic()

    def response_start_ms(self) -> float:
        """End-of-speech to first audio (the 1C.3 budget)."""
        if self._first_audio_at is None:
            return 0.0
        return (self._first_audio_at - self._started_at) * 1000.0

    def first_audio_ms(self) -> float:
        """Reply-ready to first audio (the 2E.28 budget)."""
        if self._reply_ready_at is None or self._first_audio_at is None:
            return 0.0
        return (self._first_audio_at - self._reply_ready_at) * 1000.0

    def as_dict(self) -> dict[str, float]:
        """All recorded stages plus the two brief-budget timings."""
        out = dict(self.stages)
        out["response_start_ms"] = self.response_start_ms()
        out["first_audio_ms"] = self.first_audio_ms()
        return out


def check_voice_budgets(stages: dict) -> dict:
    """Which voice budgets a turn's timings broke.

    Returns ``{"response_start": bool, "first_audio": bool,
    "stages": [names...]}`` — ``True`` means the budget was *met*.
    A turn with no first audio (nothing was spoken) reports both
    brief budgets as unmet with ``"no_audio"`` in ``stages``.
    """
    response = stages.get("response_start_ms", 0.0)
    first_audio = stages.get("first_audio_ms", 0.0)
    broken_stages = [
        name
        for name, budget in STAGE_BUDGETS_MS.items()
        if name in stages and stages[name] > budget
    ]
    if response <= 0.0 or first_audio <= 0.0:
        broken_stages.append("no_audio")
    return {
        "response_start": 0.0 < response <= RESPONSE_START_MS,
        "first_audio": 0.0 < first_audio <= FIRST_AUDIO_MS,
        "stages": sorted(set(broken_stages)),
    }


def format_voice_latency(stages: dict) -> str:
    """One-line human summary of a voice turn's timings."""
    check = check_voice_budgets(stages)
    parts = [
        f"response_start={stages.get('response_start_ms', 0.0):.0f}ms"
        f" (budget {RESPONSE_START_MS:.0f}ms, "
        f"{'met' if check['response_start'] else 'MISSED'})",
        f"first_audio={stages.get('first_audio_ms', 0.0):.0f}ms"
        f" (budget {FIRST_AUDIO_MS:.0f}ms, "
        f"{'met' if check['first_audio'] else 'MISSED'})",
    ]
    for name in sorted(stages):
        if name in ("response_start_ms", "first_audio_ms"):
            continue
        parts.append(f"{name}={stages[name]:.0f}ms")
    return "; ".join(parts)
