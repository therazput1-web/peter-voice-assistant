"""Voice-brevity helpers (v3.6.0, A7).

Spoken answers must stay short: a voice assistant that reads out a
wall of markdown is unusable. :func:`shorten_for_voice` turns a model
or web answer into something fit to speak — markdown stripped, URLs
never read out, capped at ~3 sentences — and asks whether the user wants
more, instead of truncating silently.
"""

from __future__ import annotations

import re

MAX_SPOKEN_SENTENCES = 3

_URL_RE = re.compile(r"https?://\S+|www\.\S+")
_MD_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")
_MD_ITALIC_RE = re.compile(r"(?<!\w)\*([^*]+)\*(?!\w)")
#: __bold__ and _italic_ (single underscores): the lookarounds keep
#: identifiers like my_file_name untouched.
_MD_BOLD_US_RE = re.compile(r"__([^_]+)__")
_MD_ITALIC_US_RE = re.compile(r"(?<!\w)_([^_]+)_(?!\w)")
_MD_CODE_RE = re.compile(r"`([^`]*)`")
_MD_HEADER_RE = re.compile(r"^#{1,6}\s+", re.MULTILINE)
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_MD_LIST_RE = re.compile(r"^\s*[-*•]\s+", re.MULTILINE)
_SENTENCE_RE = re.compile(r"[^.!?]+[.!?]")


def strip_markdown(text: str) -> str:
    """Remove markdown formatting; keep the words."""
    text = _MD_LINK_RE.sub(r"\1", text or "")
    text = _MD_BOLD_RE.sub(r"\1", text)
    text = _MD_BOLD_US_RE.sub(r"\1", text)
    text = _MD_ITALIC_RE.sub(r"\1", text)
    text = _MD_ITALIC_US_RE.sub(r"\1", text)
    text = _MD_CODE_RE.sub(r"\1", text)
    text = _MD_HEADER_RE.sub("", text)
    text = _MD_LIST_RE.sub("", text)
    return " ".join(text.split())


def shorten_for_voice(text: str, max_sentences: int = MAX_SPOKEN_SENTENCES) -> str:
    """Make ``text`` speakable: no markdown, no URLs, ~3 sentences.

    URLs are never spoken — they are replaced by the word "link".
    When the text is longer than ``max_sentences`` sentences, the
    rest is cut and the reply ends with an offer to hear more, so
    the cut is never silent.
    """
    text = strip_markdown(text or "")
    text = _URL_RE.sub("link", text)
    text = " ".join(text.split())
    if not text:
        return ""
    sentences = [s.strip() for s in _SENTENCE_RE.findall(text)]
    remainder = _SENTENCE_RE.sub("", text, count=len(sentences)).strip()
    if remainder:
        sentences.append(remainder)
    if len(sentences) <= max_sentences:
        return text
    short = " ".join(sentences[:max_sentences])
    if not short.endswith((".", "!", "?")):
        short += "."
    return short + " Should I tell you more?"
