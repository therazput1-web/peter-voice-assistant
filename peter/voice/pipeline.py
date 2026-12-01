"""Voice pipeline — voice query to spoken answer (Phase 4, V3.9).

This is where the voice path meets the Phase 2 agent loop instead
of living beside it. One voice turn, end to end:

    wake (optional) -> VAD endpointing -> STT -> agent -> streaming TTS

with every stage timed by :class:`peter.voice.latency.VoiceStageTimer`
and recorded into the Phase 1 trace log (:mod:`peter.trace`), so a
voice turn is replayable stage by stage exactly like a text turn.

The pipeline is built from injectable parts so it is testable
without a microphone, a model or a speaker:

* ``stt`` — anything with ``transcribe_pcm(pcm) -> STTResult``
  (default: :func:`peter.voice.stt.make_stt_engine`).
* ``answer`` — ``query -> reply text``. The real one is the agent
  loop (:class:`peter.agent.AgentLoop`); tests pass a fake.
* ``speaker`` — :class:`peter.voice.tts.StreamingSpeaker` or a fake
  with ``speak_streaming(text)`` yielding chunks with ``.sentence``,
  ``.wav`` and ``.engine``.
* ``barge_in`` — a :class:`peter.voice.bargein.BargeInController`,
  or None (no interruption monitoring).

**Continuation mode (3C.14) is opt-in only.** After a reply, the
pipeline listens for a follow-up *without* the wake word only when
``continuation=True`` was explicitly passed (``--conversation`` on
the command line, or ``voice_continuation`` in config). Default off,
window 8 s, one follow-up per turn unless the caller loops. The
microphone is never left open indefinitely, and the mode is recorded
in the trace so a turn can show it was a continuation.

The text path is untouched by this module: ``Assistant.handle``
works exactly as before, and :meth:`VoicePipeline.handle_voice_text`
is the voice entry point that calls it (via the agent) and speaks
the reply.
"""

from __future__ import annotations

import logging
import time

from .bargein import BargeInController
from .latency import VoiceStageTimer, check_voice_budgets
from .languages import detect_language
from .tts import StreamingSpeaker

log = logging.getLogger(__name__)

#: Default continuation window (seconds) — same as --conversation.
DEFAULT_CONTINUATION_WINDOW_S = 8.0


class VoiceTurn:
    """Everything about one voice turn, for the trace log and reports."""

    def __init__(self, query: str, reply: str, stages: dict,
                 language: str, interrupted: bool = False,
                 continuation: bool = False, trace_id: str | None = None):
        self.query = query
        self.reply = reply
        self.stages = stages
        self.language = language
        self.interrupted = interrupted
        self.continuation = continuation
        self.trace_id = trace_id
        self.budgets = check_voice_budgets(stages)

    def to_dict(self) -> dict:
        return {
            "query": self.query,
            "reply": self.reply,
            "stages_ms": {k: round(v, 1) for k, v in self.stages.items()},
            "budgets": self.budgets,
            "language": self.language,
            "interrupted": self.interrupted,
            "continuation": self.continuation,
            "trace_id": self.trace_id,
            "voice": True,
        }


class ContinuationSession:
    """Opt-in no-wake-word continuation (3C.14).

    Created per turn when the caller opts in. ``should_listen_again``
    is True only inside the window and only when the session was
    explicitly enabled — default off, never indefinite.
    """

    def __init__(self, enabled: bool = False,
                 window_s: float = DEFAULT_CONTINUATION_WINDOW_S):
        self.enabled = enabled
        self.window_s = window_s
        self._opened_at: float | None = None

    def open(self) -> None:
        """Open the continuation window (call after a reply)."""
        if self.enabled:
            self._opened_at = time.monotonic()

    def should_listen_again(self) -> bool:
        """True only when opted in and inside the window."""
        if not self.enabled or self._opened_at is None:
            return False
        return (time.monotonic() - self._opened_at) <= self.window_s

    def close(self) -> None:
        """Close the window (a follow-up arrived, or it expired)."""
        self._opened_at = None


class VoicePipeline:
    """STT -> agent -> streaming TTS, timed and traced.

    ``answer`` defaults to a plain echo (never used in production —
    the caller passes the agent loop); ``stt``/``speaker`` default
    to the real on-device engines when their models are present and
    to honest "unavailable" objects otherwise.
    """

    def __init__(self, answer=None, stt=None, speaker=None,
                 tracer=None, barge_in: BargeInController | None = None,
                 continuation: ContinuationSession | None = None,
                 lang: str = "hi"):
        self.answer = answer or (lambda query: query)
        self._stt = stt
        self._speaker = speaker
        self.tracer = tracer
        self.barge_in = barge_in
        self.continuation = continuation or ContinuationSession(enabled=False)
        self.lang = lang
        self.last_turn: VoiceTurn | None = None

    @property
    def stt(self):
        """The STT engine (built lazily so import needs no model)."""
        if self._stt is None:
            from .stt import make_stt_engine

            self._stt = make_stt_engine(lang=self.lang)
        return self._stt

    @property
    def speaker(self):
        """The streaming TTS speaker (built lazily)."""
        if self._speaker is None:
            self._speaker = StreamingSpeaker(lang=self.lang)
        return self._speaker

    def handle_voice_pcm(self, pcm: bytes) -> VoiceTurn:
        """Full voice turn from raw audio: STT, then the text path."""
        timer = VoiceStageTimer()
        if not self.stt.available():
            # Never fake a transcription: say plainly that STT is
            # unavailable and why, and trace the turn as such.
            error = getattr(self.stt, "error", "no-model") or "no-model"
            reply = (
                "Speech recognition is unavailable here "
                f"({self.stt.backend}: {error})."
            )
            timer.mark_reply_ready()
            chunks = list(self.speaker.speak_streaming(reply))
            if any(chunk.has_audio for chunk in chunks):
                timer.mark_first_audio()
            return self._finish_turn(
                query="", reply=reply, timer=timer, language=self.lang,
                stt_backend=self.stt.backend,
            )
        timer.mark("stt_decode")
        result = self.stt.transcribe_pcm(pcm)
        timer.stop("stt_decode")
        return self.handle_voice_text(
            result.text, timer=timer, stt_backend=result.backend,
        )

    def _finish_turn(self, query: str, reply: str, timer: VoiceStageTimer,
                     language: str, continuation: bool = False,
                     stt_backend: str | None = None,
                     interrupted: bool = False,
                     chunks: int | None = None,
                     tts_engine: str | None = None) -> VoiceTurn:
        """Build the VoiceTurn and record it in the trace log."""
        stages = timer.as_dict()
        trace_id = None
        if self.tracer is not None:
            entry = {
                "query": query,
                "voice": True,
                "route": {"tool": "voice-pipeline", "confidence": None},
                "language": language,
                "stt_backend": stt_backend,
                "stages_ms": {k: round(v, 1) for k, v in stages.items()},
                "budgets": check_voice_budgets(stages),
                "interrupted": interrupted,
                "continuation": continuation,
            }
            if chunks is not None:
                entry["chunks"] = chunks
            if tts_engine is not None:
                entry["tts_engine"] = tts_engine
            trace_id = self.tracer.record(entry)
        turn = VoiceTurn(
            query=query, reply=reply, stages=stages, language=language,
            interrupted=interrupted, continuation=continuation,
            trace_id=trace_id,
        )
        self.last_turn = turn
        if self.continuation.enabled:
            self.continuation.open()
        return turn

    def handle_voice_text(self, query: str, timer: VoiceStageTimer | None = None,
                          continuation: bool = False,
                          stt_backend: str | None = None) -> VoiceTurn:
        """Voice turn from recognised text: agent, then spoken reply.

        The agent reply is timed, the reply is spoken sentence by
        sentence (streaming TTS), and the whole turn — stages,
        budgets, language, interruption, continuation — is recorded
        in the trace log when a tracer is configured.
        """
        timer = timer or VoiceStageTimer()
        language = detect_language(query) if query else self.lang
        timer.mark("agent_local")
        reply = self.answer(query)
        timer.stop("agent_local")
        timer.mark_reply_ready()
        chunks = list(self.speaker.speak_streaming(reply))
        if any(chunk.has_audio for chunk in chunks):
            timer.mark_first_audio()
        interrupted = (
            self.barge_in is not None
            and self.barge_in.last_interruption is not None
        )
        turn = self._finish_turn(
            query=query, reply=reply, timer=timer, language=language,
            continuation=continuation, stt_backend=stt_backend,
            interrupted=interrupted, chunks=len(chunks),
            tts_engine=(
                self.speaker.last_engine_used
                if hasattr(self.speaker, "last_engine_used") else "unknown"
            ),
        )
        return turn
