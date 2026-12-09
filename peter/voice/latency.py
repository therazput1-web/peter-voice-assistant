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

Ack-budget decision (PETER 6.0 Phase 7, 9 Dec 2026): a slow-turn
acknowledgement (see :mod:`peter.voice.acknowledge`) does NOT
satisfy 1C.3. 1C.3 measures end-of-speech to the first audio of
the *real reply*; the acknowledgement is filler speech, not the
response, and counting it would turn a measured miss (Phase 4:
2,641/4,094 ms, ``docs/voice/phase4-eval.md`` §5) into a pass by
redefinition instead of by engineering. The acknowledgement's own
first audio is recorded separately as ``first_audible_ms`` (see
:class:`VoiceStageTimer`): the user-heard-something time, with no
budget threshold and never judged by :func:`check_voice_budgets`.
A turn can therefore show both "the user heard something at
700 ms" and "the real reply started at 3,000 ms — 1C.3 MISSED",
and neither number hides the other. Tracker: ``docs/v40-tracker.md``
1C.3 row.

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

import hashlib
import os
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
    is the whole turn up to first audio of the real reply;
    :meth:`first_audio_ms` is reply-ready to first-audio-out;
    :meth:`first_audible_ms` is end-of-speech to the first audio of
    any kind (acknowledgement included) — informational only.
    """

    def __init__(self) -> None:
        self.stages: dict[str, float] = {}
        self._marks: dict[str, float] = {}
        self._started_at = time.monotonic()
        self._reply_ready_at: float | None = None
        self._first_audio_at: float | None = None
        self._ack_audio_at: float | None = None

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
        """The first audio chunk of the real reply left the speaker."""
        self._first_audio_at = time.monotonic()

    def mark_ack_audio(self) -> None:
        """The first acknowledgement audio left the speaker.

        First call wins: only the earliest acknowledgement audio
        counts. This feeds :meth:`first_audible_ms` only — it never
        touches :meth:`response_start_ms` (1C.3), which measures
        the real reply.
        """
        if self._ack_audio_at is None:
            self._ack_audio_at = time.monotonic()

    def response_start_ms(self) -> float:
        """End-of-speech to first audio of the REAL reply (1C.3).

        An acknowledgement spoken while the reply is generated does
        NOT count here: 1C.3 is about the response starting, and the
        acknowledgement is filler speech, not the response (PETER
        6.0 Phase 7 ack-budget decision). See
        :meth:`first_audible_ms` for the ack-inclusive timing.
        """
        if self._first_audio_at is None:
            return 0.0
        return (self._first_audio_at - self._started_at) * 1000.0

    def first_audible_ms(self) -> float:
        """End-of-speech to the first audio of any kind (informational).

        The earliest of acknowledgement audio and real-reply audio,
        or 0.0 when nothing was spoken. This is the user-experience
        number — when the user first heard *something* — and it is
        deliberately NOT a budget: no threshold, never judged by
        :func:`check_voice_budgets`. A turn can have a fast
        ``first_audible_ms`` and still MISS 1C.3 when the real reply
        is slow; both numbers are reported so neither hides the other.
        """
        times = [t for t in (self._ack_audio_at, self._first_audio_at)
                 if t is not None]
        if not times:
            return 0.0
        return (min(times) - self._started_at) * 1000.0

    def first_audio_ms(self) -> float:
        """Reply-ready to first audio (the 2E.28 budget)."""
        if self._reply_ready_at is None or self._first_audio_at is None:
            return 0.0
        return (self._first_audio_at - self._reply_ready_at) * 1000.0

    def as_dict(self) -> dict[str, float]:
        """All recorded stages plus the brief-budget timings.

        ``first_audible_ms`` is included alongside them; it is an
        informational measurement, not a budget, and
        :func:`check_voice_budgets` ignores it.
        """
        out = dict(self.stages)
        out["response_start_ms"] = self.response_start_ms()
        out["first_audio_ms"] = self.first_audio_ms()
        out["first_audible_ms"] = self.first_audible_ms()
        return out


def check_voice_budgets(stages: dict, had_audio: bool = False) -> dict:
    """Which voice budgets a turn's timings broke.

    Returns ``{"response_start": bool, "first_audio": bool,
    "stages": [names...]}`` — ``True`` means the budget was *met*.
    A turn with no first audio (nothing was spoken) reports both
    brief budgets as unmet with ``"no_audio"`` in ``stages``.
    ``had_audio`` is True when the turn actually produced audio: a
    cache-hit first chunk is available at reply-ready time, so its
    measured 0.0 ms is genuinely instant, not "no audio".
    """
    response = stages.get("response_start_ms", 0.0)
    first_audio = stages.get("first_audio_ms", 0.0)
    broken_stages = [
        name
        for name, budget in STAGE_BUDGETS_MS.items()
        if name in stages and stages[name] > budget
    ]
    if had_audio:
        response_met = 0.0 <= response <= RESPONSE_START_MS
        first_audio_met = 0.0 <= first_audio <= FIRST_AUDIO_MS
    else:
        response_met = 0.0 < response <= RESPONSE_START_MS
        first_audio_met = 0.0 < first_audio <= FIRST_AUDIO_MS
        if response <= 0.0 or first_audio <= 0.0:
            broken_stages.append("no_audio")
    return {
        "response_start": response_met,
        "first_audio": first_audio_met,
        "stages": sorted(set(broken_stages)),
    }


def format_voice_latency(stages: dict) -> str:
    """One-line human summary of a voice turn's timings.

    ``first_audible_ms`` is reported only when the turn recorded
    it, and labelled informational: it is the ack-inclusive
    user-heard-something time, not the 1C.3 response start.
    """
    check = check_voice_budgets(stages)
    parts = [
        f"response_start={stages.get('response_start_ms', 0.0):.0f}ms"
        f" (budget {RESPONSE_START_MS:.0f}ms, "
        f"{'met' if check['response_start'] else 'MISSED'})",
        f"first_audio={stages.get('first_audio_ms', 0.0):.0f}ms"
        f" (budget {FIRST_AUDIO_MS:.0f}ms, "
        f"{'met' if check['first_audio'] else 'MISSED'})",
    ]
    if "first_audible_ms" in stages:
        parts.append(
            f"first_audible={stages['first_audible_ms']:.0f}ms"
            " (ack-inclusive, informational — not 1C.3)",
        )
    for name in sorted(stages):
        if name in ("response_start_ms", "first_audio_ms",
                    "first_audible_ms"):
            continue
        parts.append(f"{name}={stages[name]:.0f}ms")
    return "; ".join(parts)


# ---------------------------------------------------------------------------
# First-chunk fast path (PETER 4.1, item 105).
#
# Measured 1 Dec 2026 on this VM (Piper hi_IN-pratham-medium, warm
# speaker, medians of 5 runs): synthesising a whole multi-sentence
# Hindi reply as one chunk costs ~2,270 ms before the first audio,
# while the first danda-sentence alone costs ~800–1,000 ms. The
# reason is in the splitter, not the synthesiser:
# ``peter.features.split_sentences`` splits only on ``.!?`` and does
# NOT recognise the Devanagari danda ("।"), so a Hindi reply such as
# "आज का मौसम अच्छा है। हल्की धूप निकली है।" reaches the speaker as
# ONE chunk and the user waits for the whole reply to synthesise.
# Splitting the first danda-sentence out first cuts first-audio
# latency by roughly half on multi-sentence Hindi replies — still
# above the 300 ms budget on this VM (Piper synthesis alone is
# ~400–1,000 ms here), so the budget stays unmet; the gain is real
# but partial. See ``split_first_chunk`` and ``FirstChunkCache``.
# ---------------------------------------------------------------------------

#: Sentence terminators recognised by :func:`split_first_chunk`.
#: The danda (U+0964) is the Hindi sentence end; ``.!?`` cover
#: English/Hinglish. Commas are deliberately NOT terminators: cutting
#: a sentence mid-clause would change its prosody and meaning.
FIRST_CHUNK_TERMINATORS = ("।", ".", "!", "?")


def split_first_chunk(reply: str) -> tuple[str, str]:
    """Split ``reply`` into (first sentence, rest).

    The split is at the first sentence terminator (danda or ``.!?``),
    terminator included in the first part. ``("whole reply", "")`` when
    there is no terminator. Empty/blank replies give ``("", "")``.
    The split never invents words: ``first + rest`` rejoined with the
    original spacing is the original reply up to stripped whitespace.
    """
    text = (reply or "").strip()
    if not text:
        return "", ""
    for i, ch in enumerate(text):
        if ch in FIRST_CHUNK_TERMINATORS:
            return text[: i + 1], text[i + 1:].strip()
    return text, ""


#: Maximum first-chunk audio entries kept in memory.
FIRST_CHUNK_CACHE_MAX_ENTRIES = 200


class FirstChunkCache:
    """Cache of synthesised first-chunk audio, keyed by exact sentence.

    A repeated first sentence (greetings, confirmations, "samay ...")
    is served from the cache instead of re-synthesised: the first
    audio is then available immediately instead of after a ~0.4–1 s
    Piper synthesis. Only audio for the *exact* sentence text (and
    language) is ever returned — a cache hit can never speak different
    words than the reply's first sentence. Entries are genuine Piper
    output stored by the pipeline after a real synthesis; nothing is
    synthesised or invented here.

    ``cache_dir`` (optional) persists entries as ``<sha256>.wav`` so
    repeats survive a restart. The cache never blocks a turn: a disk
    read/write failure is swallowed and treated as a miss.
    """

    def __init__(self, cache_dir: str | None = None,
                 max_entries: int = FIRST_CHUNK_CACHE_MAX_ENTRIES):
        self.cache_dir = cache_dir
        self.max_entries = max_entries
        self._memory: dict[str, bytes] = {}
        self.hits = 0
        self.misses = 0

    @staticmethod
    def _key(sentence: str, lang: str) -> str:
        return hashlib.sha256(
            f"{lang}\0{sentence}".encode("utf-8")).hexdigest()

    def get(self, sentence: str, lang: str = "hi") -> bytes | None:
        """Cached WAV bytes for ``sentence``, or None (a miss)."""
        if not (sentence or "").strip():
            self.misses += 1
            return None
        key = self._key(sentence, lang)
        wav = self._memory.get(key)
        if wav is None and self.cache_dir is not None:
            path = os.path.join(self.cache_dir, f"{key}.wav")
            try:
                with open(path, "rb") as f:
                    wav = f.read()
                if wav:
                    self._memory[key] = wav
            except OSError:
                wav = None
        if wav:
            self.hits += 1
            return wav
        self.misses += 1
        return None

    def put(self, sentence: str, lang: str, wav: bytes) -> bool:
        """Store ``wav`` for ``sentence``. False when nothing stored."""
        if not (sentence or "").strip() or not wav:
            return False
        key = self._key(sentence, lang)
        if key not in self._memory and len(self._memory) >= self.max_entries:
            # FIFO eviction: drop the oldest-inserted entry.
            self._memory.pop(next(iter(self._memory)))
        self._memory[key] = wav
        if self.cache_dir is not None:
            try:
                os.makedirs(self.cache_dir, exist_ok=True)
                if len(os.listdir(self.cache_dir)) < self.max_entries:
                    path = os.path.join(self.cache_dir, f"{key}.wav")
                    if not os.path.exists(path):
                        with open(path, "wb") as f:
                            f.write(wav)
            except OSError:
                pass
        return True

    def stats(self) -> dict:
        """Cache size and hit/miss counts (for traces and reports)."""
        return {
            "entries": len(self._memory),
            "hits": self.hits,
            "misses": self.misses,
        }
