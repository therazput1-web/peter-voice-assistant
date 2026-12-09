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
  or None (no interruption monitoring). Pass ``barge_in_frames`` to
  :meth:`VoicePipeline.handle_voice_text` to watch a frame stream
  (live mic, or a file-backed one from
  :class:`peter.voice.bargein.WavMicAdapter`) while the reply is
  spoken; an interruption stops the reply after the current chunk.

* First-chunk fast path (PETER 4.1, item 105): the reply's first
  sentence is split out danda-aware (``split_sentences`` does not
  recognise "।") and synthesised on its own, so first audio does not
  wait for the whole reply; identical first sentences are served
  from a :class:`peter.voice.latency.FirstChunkCache` instead of
  being re-synthesised.

* Slow-turn acknowledgement (PETER 6.0 Phase 6): when the agent
  reply has not arrived within ``ack_delay_s`` (default 0.7 s,
  inside the 1,000 ms response-start budget), one short fixed
  phrase ("Checking…", "Ek minute…") is spoken while the reply is
  still being generated, so the user is never left in silence.
  The acknowledgement is filler speech only: it performs no action
  and touches no gate. See :meth:`VoicePipeline._answer_with_ack`
  for the threading and race reasoning.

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
import threading
import time

from .acknowledge import DEFAULT_COOLDOWN_S, pick_acknowledgement
from .bargein import BargeInController
from .latency import (
    FirstChunkCache,
    VoiceStageTimer,
    check_voice_budgets,
    split_first_chunk,
)
from .languages import detect_language
from .spoken_reply import shape_for_speech
from .tts import StreamingSpeaker, TTSChunk

log = logging.getLogger(__name__)

#: Default continuation window (seconds) — same as --conversation.
DEFAULT_CONTINUATION_WINDOW_S = 8.0


#: Default delay before a slow-turn acknowledgement is spoken:
#: inside the 1,000 ms response-start budget, with margin left for
#: the acknowledgement's own synthesis to start.
DEFAULT_ACK_DELAY_S = 0.7


class VoiceTurn:
    """Everything about one voice turn, for the trace log and reports."""

    def __init__(self, query: str, reply: str, stages: dict,
                 language: str, interrupted: bool = False,
                 continuation: bool = False, trace_id: str | None = None,
                 first_chunk_cache: str = "disabled",
                 had_audio: bool = False,
                 acknowledged: bool = False,
                 ack_phrase: str | None = None):
        self.query = query
        self.reply = reply
        self.stages = stages
        self.language = language
        self.interrupted = interrupted
        self.continuation = continuation
        self.trace_id = trace_id
        self.first_chunk_cache = first_chunk_cache
        self.budgets = check_voice_budgets(stages, had_audio=had_audio)
        #: True when a slow-turn acknowledgement was spoken on this
        #: turn (filler speech while the reply was generated).
        self.acknowledged = acknowledged
        #: The acknowledgement phrase spoken, or None.
        self.ack_phrase = ack_phrase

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
            "first_chunk_cache": self.first_chunk_cache,
            "acknowledged": self.acknowledged,
            "ack_phrase": self.ack_phrase,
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
                 lang: str = "hi",
                 first_chunk_cache: FirstChunkCache | None = None,
                 cache_first_chunk: bool = True,
                 ack_enabled: bool = True,
                 ack_delay_s: float = DEFAULT_ACK_DELAY_S,
                 ack_cooldown_s: float = DEFAULT_COOLDOWN_S,
                 clock=None, confirmation_pending=None):
        self.answer = answer or (lambda query: query)
        self._stt = stt
        self._speaker = speaker
        self.tracer = tracer
        self.barge_in = barge_in
        self.continuation = continuation or ContinuationSession(enabled=False)
        self.lang = lang
        # First-chunk fast path (item 105): ``first_chunk_cache`` is a
        # shared / disk-backed cache when given, else a fresh in-memory
        # one; ``cache_first_chunk=False`` disables the fast path.
        self.first_chunk_cache = (
            None if not cache_first_chunk
            else (first_chunk_cache or FirstChunkCache())
        )
        self.last_first_chunk_cache = "disabled"
        self.last_turn: VoiceTurn | None = None
        # Slow-turn acknowledgement (PETER 6.0 Phase 6): ``ack_delay_s``
        # is how long the reply may take before one filler phrase is
        # spoken; ``ack_cooldown_s`` is the minimum gap between two
        # acknowledgements in one session. ``clock`` is ``() -> float``
        # (default :func:`time.monotonic`) and exists so tests can
        # drive the cooldown deterministically. ``confirmation_pending``
        # is an optional ``() -> bool`` hook: when it returns True the
        # turn is a pending PIN/confirmation turn and is never
        # acknowledged. The pipeline itself cannot tell a
        # PIN/confirmation turn from any other turn before the agent
        # answers (``answer`` is opaque), so without the hook the only
        # protection is the delay: a PIN turn is a fast local turn and
        # finishes before the acknowledgement fires. The production
        # caller (``Assistant.voice_pipeline``) must wire the hook to
        # its confirm manager for the hard guarantee.
        self.ack_enabled = ack_enabled
        self.ack_delay_s = ack_delay_s
        self.ack_cooldown_s = ack_cooldown_s
        self._clock = clock or time.monotonic
        self.confirmation_pending = confirmation_pending
        #: Last acknowledgement phrase spoken, and when (``clock()``).
        #: Instance state, so the cooldown is honoured across turns.
        self.last_ack: str | None = None
        self.last_ack_at: float | None = None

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
                had_audio=any(chunk.has_audio for chunk in chunks),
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
                     tts_engine: str | None = None,
                     first_chunk_cache: str = "disabled",
                     had_audio: bool = False,
                     acknowledged: bool = False,
                     ack_phrase: str | None = None) -> VoiceTurn:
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
                "budgets": check_voice_budgets(stages, had_audio=had_audio),
                "interrupted": interrupted,
                "continuation": continuation,
                "first_chunk_cache": first_chunk_cache,
                "acknowledged": acknowledged,
                "ack_phrase": ack_phrase,
            }
            if chunks is not None:
                entry["chunks"] = chunks
            if tts_engine is not None:
                entry["tts_engine"] = tts_engine
            trace_id = self.tracer.record(entry)
        turn = VoiceTurn(
            query=query, reply=reply, stages=stages, language=language,
            interrupted=interrupted, continuation=continuation,
            trace_id=trace_id, first_chunk_cache=first_chunk_cache,
            had_audio=had_audio, acknowledged=acknowledged,
            ack_phrase=ack_phrase,
        )
        self.last_turn = turn
        if self.continuation.enabled:
            self.continuation.open()
        return turn

    def _speak_with_fast_first_chunk(
            self, reply: str, timer: VoiceStageTimer,
            barge_in_frames=None) -> tuple[list, str]:
        """Speak ``reply`` with the first-chunk fast path (item 105).

        The first sentence (danda-aware split) is synthesised on its
        own, so first audio does not wait for the whole reply — and
        when its audio is already cached from an earlier identical
        sentence it is available immediately. Returns ``(chunks,
        cache_status)`` where ``cache_status`` is ``"hit"``, ``"miss"``
        or ``"disabled"``.

        With ``barge_in_frames`` (an iterable of ``(is_speech, pcm)``
        pairs — a live mic stream, or a file-backed one from
        :class:`peter.voice.bargein.WavMicAdapter`) and a configured
        :attr:`barge_in` controller, the monitor runs in a background
        thread while the reply is spoken, and speaking stops after the
        current chunk as soon as an interruption is detected.
        """
        from ..speech import STOP_SPEAKING  # shared stop flag

        first, rest = split_first_chunk(reply)
        if not first and not rest:
            return [], "disabled"
        # A stale stop flag from an earlier turn must not cut this
        # reply short before it starts (Speaker.speak does the same).
        STOP_SPEAKING.clear()
        total_chars = max(1, len(first) + len(rest))
        spoken_chars = {"n": 0}
        monitor_thread = None
        if barge_in_frames is not None and self.barge_in is not None:
            def _progress():
                return spoken_chars["n"] / total_chars

            def _monitor():
                self.barge_in.monitor(
                    barge_in_frames, reply_progress_fn=_progress)

            monitor_thread = threading.Thread(target=_monitor, daemon=True)
            monitor_thread.start()

        def _interrupted() -> bool:
            return (
                self.barge_in is not None
                and self.barge_in.last_interruption is not None
            ) or STOP_SPEAKING.is_set()

        chunks: list = []
        cache_status = "disabled"
        first_audio_marked = False

        def _note_chunk(chunk) -> None:
            nonlocal first_audio_marked
            chunks.append(chunk)
            spoken_chars["n"] += len(chunk.sentence or "")
            if chunk.has_audio and not first_audio_marked:
                timer.mark_first_audio()
                first_audio_marked = True

        try:
            cache = self.first_chunk_cache
            if cache is not None and first:
                cached = cache.get(first, self.lang)
                if cached is not None:
                    cache_status = "hit"
                    _note_chunk(TTSChunk(first, cached, "piper-cached", 0.0))
                else:
                    cache_status = "miss"
                    for chunk in self.speaker.speak_streaming(first):
                        _note_chunk(chunk)
                        if (
                            chunk.has_audio and chunk.engine == "piper"
                            and chunk.wav and chunk.sentence == first
                        ):
                            cache.put(first, self.lang, chunk.wav)
                        if _interrupted():
                            break
            elif first:
                for chunk in self.speaker.speak_streaming(first):
                    _note_chunk(chunk)
                    if _interrupted():
                        break
            if rest and not _interrupted():
                for chunk in self.speaker.speak_streaming(rest):
                    _note_chunk(chunk)
                    if _interrupted():
                        break
        finally:
            if monitor_thread is not None:
                if self.barge_in is not None:
                    self.barge_in.stop()
                monitor_thread.join(timeout=2.0)
        self.last_first_chunk_cache = cache_status
        return chunks, cache_status

    def _speak_acknowledgement(self, phrase: str,
                               timer: VoiceStageTimer) -> bool:
        """Speak one acknowledgement phrase; True when it was spoken.

        The phrase is filler speech, spoken straight through the
        speaker (no first-chunk cache, no barge-in monitor — it is
        one short phrase). It never raises: a missing or failing
        speaker means silence, not a failed turn. The acknowledgement
        is timed as its own ``acknowledgement`` stage, and the moment
        its first audio leaves the speaker is recorded on the timer
        (``first_audible_ms``) — but the response-start / first-audio
        budgets keep measuring the reply path exactly as before, so
        no budget semantics change. In particular an acknowledgement
        does NOT satisfy 1C.3 (PETER 6.0 Phase 7 ack-budget
        decision): 1C.3 still measures end-of-speech to the first
        audio of the real reply.
        """
        from ..speech import STOP_SPEAKING  # shared stop flag

        if STOP_SPEAKING.is_set():
            return False
        timer.mark("acknowledgement")
        try:
            for chunk in self.speaker.speak_streaming(phrase):
                if chunk.has_audio:
                    timer.mark_ack_audio()
                if STOP_SPEAKING.is_set():
                    break
        except Exception:  # noqa: BLE001 - DELIBERATE broad: the ack is best-effort filler; ANY speaker failure means "stay silent", never fail the turn
            log.exception("Acknowledgement failed; continuing silently.")
            return False
        finally:
            timer.stop("acknowledgement")
        return True

    def _answer_with_ack(self, query: str, language: str,
                         timer: VoiceStageTimer) -> tuple[str, str | None]:
        """Run ``answer`` and acknowledge it when it is slow.

        Returns ``(reply, ack_phrase)`` where ``ack_phrase`` is the
        phrase spoken while waiting, or None.

        Threading / race reasoning — why this cannot speak over the
        reply, race the speaker, or acknowledge a fast reply:

        * The reply is generated in a worker thread; the main thread
          only waits. The acknowledgement fires only after
          ``ack_delay_s`` has elapsed *without* a reply, so a fast
          local-skill reply (which returns inside the delay) is
          never acknowledged — proven by construction, whatever the
          route was. The pipeline cannot know the route before
          calling the opaque ``answer`` callable, so measured
          slowness, not a route guess, is the trigger.
        * The acknowledgement is spoken synchronously on the main
          thread while the worker keeps generating, so it cannot
          delay reply generation; and the reply is spoken only after
          the worker is joined, so acknowledgement audio and reply
          audio are strictly sequential — the speaker is ever used
          from one thread at a time.
        * An exception in the worker is captured and re-raised on
          the main thread, so a failing ``answer`` behaves exactly
          as it did when called synchronously.
        * The acknowledgement touches no gate: it is a fixed phrase,
          it cannot confirm, authorise, or enter a PIN. When the
          optional ``confirmation_pending`` hook reports a pending
          PIN/confirmation turn, no acknowledgement fires at all.
        * Cooldown state (``last_ack`` / ``last_ack_at``) is updated
          only after a phrase was actually spoken, so a suppressed
          or failed acknowledgement does not consume the cooldown.
        """
        box: dict[str, object] = {}
        done = threading.Event()

        def _work() -> None:
            try:
                box["reply"] = self.answer(query)
            except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: re-raised on the main thread below
                box["error"] = exc
            finally:
                done.set()

        worker = threading.Thread(target=_work, daemon=True)
        worker.start()
        ack_phrase: str | None = None
        if not done.wait(timeout=self.ack_delay_s):
            # Slow turn: acknowledge once, while the reply is still
            # being generated — unless this is a pending
            # PIN/confirmation turn, which is never acknowledged.
            pending = False
            if self.confirmation_pending is not None:
                try:
                    pending = bool(self.confirmation_pending())
                except Exception:  # noqa: BLE001 - DELIBERATE broad: a broken hook must not crash the turn; fail closed (do not acknowledge)
                    log.exception("confirmation_pending hook failed.")
                    pending = True
            if not pending:
                phrase = pick_acknowledgement(
                    language, last_ack=self.last_ack,
                    last_ack_at=self.last_ack_at, now=self._clock(),
                    cooldown_s=self.ack_cooldown_s,
                )
                if phrase is not None and self._speak_acknowledgement(
                        phrase, timer):
                    self.last_ack = phrase
                    self.last_ack_at = self._clock()
                    ack_phrase = phrase
            done.wait()
        worker.join()
        if "error" in box:
            raise box["error"]  # type: ignore[misc]
        # The box holds the answer contract (str); typed as object.
        return box["reply"], ack_phrase  # type: ignore[return-value]

    def handle_voice_text(self, query: str, timer: VoiceStageTimer | None = None,
                          continuation: bool = False,
                          stt_backend: str | None = None,
                          barge_in_frames=None) -> VoiceTurn:
        """Voice turn from recognised text: agent, then spoken reply.

        The agent reply is timed, the reply is spoken sentence by
        sentence (streaming TTS, first-chunk fast path — see
        :meth:`_speak_with_fast_first_chunk`), and the whole turn —
        stages, budgets, language, interruption, continuation — is
        recorded in the trace log when a tracer is configured.

        ``barge_in_frames`` is an optional iterable of ``(is_speech,
        pcm)`` pairs watched while the reply is spoken (a live mic
        stream, or a file-backed one from
        :class:`peter.voice.bargein.WavMicAdapter`); an interruption
        stops the reply after the current chunk.
        """
        timer = timer or VoiceStageTimer()
        language = detect_language(query) if query else self.lang
        timer.mark("agent_local")
        if self.ack_enabled:
            # Slow-turn acknowledgement (PETER 6.0 Phase 6): the reply
            # is generated in a worker thread and one filler phrase is
            # spoken when it is slow — see _answer_with_ack. With acks
            # disabled the answer runs synchronously, exactly as before.
            reply, ack_phrase = self._answer_with_ack(
                query, language, timer)
        else:
            reply = self.answer(query)
            ack_phrase = None
        timer.stop("agent_local")
        timer.mark_reply_ready()
        # PETER 6.0 Phase 5 (landscape): shape the reply for speech —
        # strip markdown/URLs and cut long replies to a whole-sentence
        # lead with a "details on screen" note. The text reply in the
        # VoiceTurn stays the full text; only what is spoken changes.
        # A short plain reply is spoken byte-identically.
        shaped = shape_for_speech(reply, lang=language)
        chunks, cache_status = self._speak_with_fast_first_chunk(
            shaped.spoken, timer, barge_in_frames=barge_in_frames)
        interrupted = (
            self.barge_in is not None
            and self.barge_in.last_interruption is not None
        )
        tts_engine = (
            self.speaker.last_engine_used
            if hasattr(self.speaker, "last_engine_used") else "unknown"
        )
        if cache_status == "hit" and chunks and all(
                chunk.engine == "piper-cached" for chunk in chunks):
            tts_engine = "piper-cached"
        turn = self._finish_turn(
            query=query, reply=reply, timer=timer, language=language,
            continuation=continuation, stt_backend=stt_backend,
            interrupted=interrupted, chunks=len(chunks),
            tts_engine=tts_engine, first_chunk_cache=cache_status,
            had_audio=any(chunk.has_audio for chunk in chunks),
            acknowledged=ack_phrase is not None, ack_phrase=ack_phrase,
        )
        return turn
