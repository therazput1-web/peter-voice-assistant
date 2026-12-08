"""Shape a text reply for spoken delivery (PETER 6.0 Phase 5, landscape).

The 2026 voice-assistant pattern is voice-first brevity: the big
assistants speak a short lead and put the detail on screen. Peter
replies can be long — LLM answers, lists, tool output — and speaking
all of it word-for-word is slow and hard to follow. This module
shapes a reply for speech *without changing what Peter says in text*:

* :func:`strip_for_speech` removes things a TTS engine reads badly:
  markdown formatting, code fences and inline code, URLs, headings,
  list markers, and emoji/symbols that have no spoken form.
* :func:`shape_for_speech` keeps the lead sentences up to a word
  budget and, when it cuts, appends a short "details on screen" note
  in the reply language so the user knows the full text is still
  available. Nothing is invented: the spoken form is always a prefix
  of the stripped reply, never a paraphrase.

Pure text, stdlib only, no model, no network, no PIN/confirmation
interaction — a spoken reply never performs an action, so no gate is
involved. Wiring into the voice pipeline (``peter/voice/pipeline.py``
/ ``peter/voice/tts.py``) is a coordinator decision; the proposed
call site is documented in ``docs/landscape-2026.md`` §6.
"""

from __future__ import annotations

import re

#: Default spoken budget: a reply longer than this many words is cut
#: to its lead sentences. ~60 words is roughly 20-25 seconds of Hindi
#: or English speech at Peter's default rate.
DEFAULT_MAX_WORDS = 60

#: Sentence terminators recognised, including the Devanagari danda.
_SENTENCE_END = re.compile(r"(?<=[.!?।])\s+")

_URL_RE = re.compile(r"https?://\S+|www\.\S+")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_MD_FMT_RE = re.compile(r"(\*\*|__|\*|_|`{1,3}|~~)")
_HEADING_RE = re.compile(r"^#{1,6}\s+", re.MULTILINE)
_LIST_MARKER_RE = re.compile(r"^(?:\s*(?:[-*+]|\d+[.)])\s+)", re.MULTILINE)
_CODE_FENCE_RE = re.compile(r"```.*?```", re.DOTALL)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U00002B00-\U00002BFF"
    "\U0000FE0F\U0000200D]"
)

#: "Details on screen" note, per language. English default; Hindi and
#: Bhojpuri (Roman) match Peter's reply languages.
_DETAILS_NOTE = {
    "en": "Details are on screen.",
    "hi": "विवरण स्क्रीन पर है।",
    "bho": "Details screen par ba.",
}


def strip_for_speech(text: str) -> str:
    """Remove markdown, code, URLs and symbols that read badly aloud.

    Returns plain speakable text. A code fence is dropped entirely
    (reading code aloud is noise); an inline code span keeps its
    words. A markdown link keeps its label and drops the URL; a bare
    URL is dropped. Empty result stays empty — never invent words.
    """
    if not text:
        return ""
    out = _CODE_FENCE_RE.sub(" ", text)
    out = _MD_LINK_RE.sub(r"\1", out)
    out = _URL_RE.sub(" ", out)
    out = _HTML_TAG_RE.sub(" ", out)
    out = _MD_FMT_RE.sub("", out)
    out = _HEADING_RE.sub("", out)
    out = _LIST_MARKER_RE.sub("", out)
    out = _EMOJI_RE.sub("", out)
    out = re.sub(r"[ \t]+", " ", out)
    out = re.sub(r"\n+", " ", out)
    out = re.sub(r" +", " ", out)
    return out.strip()


def _split_sentences(text: str) -> list[str]:
    """Split on . ! ? and the Devanagari danda, keeping terminators."""
    parts = [p.strip() for p in _SENTENCE_END.split(text.strip())]
    return [p for p in parts if p]


def _word_count(text: str) -> int:
    return len(text.split())


class ShapedReply:
    """A reply shaped for speech, with its truncation honestly flagged."""

    def __init__(self, spoken: str, full: str, truncated: bool,
                 words_spoken: int, words_full: int) -> None:
        self.spoken = spoken
        self.full = full
        self.truncated = truncated
        self.words_spoken = words_spoken
        self.words_full = words_full

    def to_dict(self) -> dict:
        return {
            "spoken": self.spoken,
            "full": self.full,
            "truncated": self.truncated,
            "words_spoken": self.words_spoken,
            "words_full": self.words_full,
        }


def shape_for_speech(text: str, max_words: int = DEFAULT_MAX_WORDS,
                     lang: str = "hi") -> ShapedReply:
    """Return the spoken form of ``text`` within ``max_words``.

    The spoken form is a prefix of the stripped reply (whole
    sentences only — never cut mid-sentence), plus the "details on
    screen" note when truncated. A reply already within budget is
    returned unchanged (``truncated=False``). A single sentence over
    budget is spoken whole: cutting it would garble it, and the
    overflow is reported in the counts.
    """
    stripped = strip_for_speech(text)
    full_words = _word_count(stripped)
    if full_words <= max_words:
        return ShapedReply(stripped, stripped, False, full_words, full_words)
    note = _DETAILS_NOTE.get(lang, _DETAILS_NOTE["en"])
    sentences = _split_sentences(stripped)
    if len(sentences) <= 1:
        spoken = f"{stripped} {note}"
        return ShapedReply(spoken, stripped, True,
                           _word_count(spoken), full_words)
    kept: list[str] = []
    words = 0
    for sentence in sentences:
        sw = _word_count(sentence)
        if kept and words + sw > max_words:
            break
        kept.append(sentence)
        words += sw
    spoken = " ".join(kept)
    if not kept:  # pragma: no cover - first sentence alone over budget
        spoken = sentences[0]
    spoken = f"{spoken} {note}"
    return ShapedReply(spoken, stripped, True,
                       _word_count(spoken), full_words)
