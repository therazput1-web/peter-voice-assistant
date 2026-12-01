"""PETER 4.1 P4 tests: streaming-latency first-chunk fast path (item 105).

Budgets are pinned, not weakened: FIRST_AUDIO_MS stays 300 ms and
RESPONSE_START_MS stays 1,000 ms. The fast path (danda-aware first
sentence split + first-chunk cache) is tested with injected fake
speakers; the real-Piper numbers are measured by hand and reported
to the coordinator, not asserted here (VM load makes them noisy).
"""

from __future__ import annotations

import time

from peter.voice.latency import (
    FIRST_AUDIO_MS,
    RESPONSE_START_MS,
    FirstChunkCache,
    check_voice_budgets,
    split_first_chunk,
)
from peter.voice.pipeline import VoicePipeline
from peter.voice.tts import TTSChunk


# ------------------------------------------------------------- the splitter

def test_split_first_chunk_handles_danda() -> None:
    first, rest = split_first_chunk(
        "आज का मौसम अच्छा है। हल्की धूप निकली है।")
    assert first == "आज का मौसम अच्छा है।"
    assert rest == "हल्की धूप निकली है।"


def test_split_first_chunk_handles_period_and_marks() -> None:
    assert split_first_chunk("First one. Second one.") == (
        "First one.", "Second one.")
    assert split_first_chunk("Really? Yes!") == ("Really?", "Yes!")


def test_split_first_chunk_without_terminator_is_whole_reply() -> None:
    assert split_first_chunk("बस यही है") == ("बस यही है", "")
    assert split_first_chunk("") == ("", "")
    assert split_first_chunk("   ") == ("", "")


def test_split_first_chunk_never_invents_or_loses_words() -> None:
    reply = "आज का मौसम अच्छा है। हल्की धूप निकली है।"
    first, rest = split_first_chunk(reply)
    assert (first + " " + rest).strip() == reply


# ------------------------------------------------------------------- cache

def test_first_chunk_cache_miss_then_hit() -> None:
    cache = FirstChunkCache()
    assert cache.get("नमस्ते।", "hi") is None
    assert cache.put("नमस्ते।", "hi", b"RIFF-hello") is True
    assert cache.get("नमस्ते।", "hi") == b"RIFF-hello"
    assert cache.stats()["hits"] == 1
    assert cache.stats()["misses"] == 1


def test_first_chunk_cache_keys_include_language() -> None:
    cache = FirstChunkCache()
    cache.put("Hello.", "en", b"RIFF-en")
    assert cache.get("Hello.", "hi") is None  # same words, other language
    assert cache.get("Hello.", "en") == b"RIFF-en"


def test_first_chunk_cache_evicts_oldest_when_full() -> None:
    cache = FirstChunkCache(max_entries=2)
    cache.put("One.", "en", b"1")
    cache.put("Two.", "en", b"2")
    cache.put("Three.", "en", b"3")
    assert cache.get("One.", "en") is None  # evicted
    assert cache.get("Two.", "en") == b"2"
    assert cache.get("Three.", "en") == b"3"


def test_first_chunk_cache_persists_to_disk(tmp_path) -> None:
    cache = FirstChunkCache(cache_dir=str(tmp_path))
    cache.put("नमस्ते।", "hi", b"RIFF-hello")
    fresh = FirstChunkCache(cache_dir=str(tmp_path))
    assert fresh.get("नमस्ते।", "hi") == b"RIFF-hello"
    assert fresh.get("अलविदा।", "hi") is None


def test_first_chunk_cache_refuses_empty() -> None:
    cache = FirstChunkCache()
    assert cache.put("", "hi", b"RIFF") is False
    assert cache.put("Hi.", "hi", b"") is False
    assert cache.get("", "hi") is None


# ------------------------------------------------------- pipeline fast path

class _SlowFakeSpeaker:
    """Fake TTS: sleep per sentence, record calls, engine 'injected'."""

    def __init__(self, sleep_s=0.4):
        self.sleep_s = sleep_s
        self.calls: list[str] = []
        self.last_engine_used = "injected"

    def speak_streaming(self, text):
        from peter.features import split_sentences

        for sentence in split_sentences(text or ""):
            time.sleep(self.sleep_s)
            self.calls.append(sentence)
            yield TTSChunk(sentence, b"RIFF" + sentence.encode(),
                           "injected", self.sleep_s * 1000.0)


class _PiperLikeSpeaker:
    """Fake TTS whose chunks claim engine 'piper' (cacheable audio)."""

    def __init__(self):
        self.calls: list[str] = []
        self.last_engine_used = "piper"

    def speak_streaming(self, text):
        from peter.features import split_sentences

        for sentence in split_sentences(text or ""):
            self.calls.append(sentence)
            yield TTSChunk(sentence, b"RIFF" + sentence.encode(),
                           "piper", 1.0)


def test_pipeline_cache_hit_serves_first_chunk_instantly() -> None:
    speaker = _SlowFakeSpeaker(sleep_s=0.4)
    pipeline = VoicePipeline(
        answer=lambda _q: "First sentence here. Second sentence here.",
        speaker=speaker, lang="en")
    pipeline.first_chunk_cache.put(
        "First sentence here.", "en", b"RIFF-cached-first")
    started = time.monotonic()
    turn = pipeline.handle_voice_text("hello")
    first_audio_ms = turn.stages["first_audio_ms"]
    assert turn.first_chunk_cache == "hit"
    assert first_audio_ms < 200.0  # no 400 ms synthesis for chunk 1
    assert speaker.calls == ["Second sentence here."]  # first not re-spoken
    assert time.monotonic() - started < 0.8  # only the 2nd chunk slept


def test_pipeline_cache_miss_stores_only_real_piper_audio() -> None:
    # A non-Piper engine is never cached: cached audio must be genuine
    # Piper output for the exact sentence, never fake audio.
    speaker = _SlowFakeSpeaker(sleep_s=0.0)
    pipeline = VoicePipeline(
        answer=lambda _q: "First sentence here. Second sentence here.",
        speaker=speaker, lang="en")
    turn = pipeline.handle_voice_text("hello")
    assert turn.first_chunk_cache == "miss"
    assert pipeline.first_chunk_cache.get(
        "First sentence here.", "en") is None


def test_pipeline_cache_miss_populates_cache_for_piper_audio() -> None:
    speaker = _PiperLikeSpeaker()
    pipeline = VoicePipeline(
        answer=lambda _q: "First sentence here. Second sentence here.",
        speaker=speaker, lang="en")
    turn = pipeline.handle_voice_text("hello")
    assert turn.first_chunk_cache == "miss"
    assert pipeline.first_chunk_cache.get(
        "First sentence here.", "en") == b"RIFFFirst sentence here."
    # The next identical turn is a hit and skips the first synthesis.
    turn2 = pipeline.handle_voice_text("hello")
    assert turn2.first_chunk_cache == "hit"
    assert speaker.calls.count("First sentence here.") == 1


def test_pipeline_fast_path_speaks_whole_reply_when_one_sentence() -> None:
    speaker = _PiperLikeSpeaker()
    pipeline = VoicePipeline(
        answer=lambda _q: "Samay subah ke nau baje hain.",
        speaker=speaker, lang="hi")
    turn = pipeline.handle_voice_text("समय क्या है")
    assert turn.reply == "Samay subah ke nau baje hain."
    assert speaker.calls == ["Samay subah ke nau baje hain."]


# ------------------------------------------------------------------ budgets

def test_latency_budgets_are_not_weakened() -> None:
    assert FIRST_AUDIO_MS == 300.0
    assert RESPONSE_START_MS == 1000.0


def test_budgets_still_flag_the_measured_warm_numbers() -> None:
    # The Phase 4 measured warm numbers (533 ms first audio,
    # 2,641 ms response start) must still read as MISSED — the
    # fast path improves them, it does not redefine the bar.
    missed = check_voice_budgets(
        {"response_start_ms": 2641.0, "first_audio_ms": 533.0})
    assert missed["response_start"] is False
    assert missed["first_audio"] is False
    met = check_voice_budgets(
        {"response_start_ms": 950.0, "first_audio_ms": 250.0})
    assert met["response_start"] is True
    assert met["first_audio"] is True


def test_cache_hit_instant_audio_counts_as_met_not_no_audio() -> None:
    # A 0.0 ms first audio with real audio behind it (cache hit) is
    # instant, not "no audio" — the budgets must read met.
    assert check_voice_budgets(
        {"response_start_ms": 0.0, "first_audio_ms": 0.0},
        had_audio=True)["first_audio"] is True
    assert "no_audio" not in check_voice_budgets(
        {"response_start_ms": 0.0, "first_audio_ms": 0.0},
        had_audio=True)["stages"]
    # ... while a genuinely silent turn still reports no_audio.
    assert "no_audio" in check_voice_budgets(
        {"response_start_ms": 0.0, "first_audio_ms": 0.0})["stages"]


def test_pipeline_cache_hit_turn_reports_budgets_met() -> None:
    speaker = _SlowFakeSpeaker(sleep_s=0.4)
    pipeline = VoicePipeline(
        answer=lambda _q: "First sentence here. Second sentence here.",
        speaker=speaker, lang="en")
    pipeline.first_chunk_cache.put(
        "First sentence here.", "en", b"RIFF-cached-first")
    turn = pipeline.handle_voice_text("hello")
    assert turn.first_chunk_cache == "hit"
    assert turn.budgets["first_audio"] is True
    assert "no_audio" not in turn.budgets["stages"]
