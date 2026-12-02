"""Time-aware retrieval (PETER 5.0, Section 10, item 10.12).

Two things plain keyword search cannot do:

1. Honour time-qualified questions — "what did I do last week?",
   "my most recent note about piano", "what did I do yesterday?".
   :func:`parse_time_window` turns the words into a date range
   (or a recency request with no range), and the search functions
   restrict / order by it.
2. Weight recency — a note from yesterday is usually more relevant
   than the same words from a year ago. :func:`recency_weight` is
   exponential decay with a configurable half-life (default 7
   days), blended with the keyword score so an old exact match can
   still beat a recent weak one.

Everything is computed from the timestamps already stored
(``memories.created_at``, ``episodes.occurred_at``); no new data is
collected. A query with no time words behaves exactly like the old
lexical search — time-awareness adds to retrieval, it never takes
away results for an untimed question.
"""

from __future__ import annotations

import datetime as _dt
import re

_TS_FORMAT = "%Y-%m-%d %H:%M:%S"

#: Words that ask for the newest item rather than a date range.
_RECENCY_WORDS = ("most recent", "latest", "last note", "newest",
                  "most recent note")

_TODAY_RE = re.compile(r"\btoday\b", re.IGNORECASE)
_YESTERDAY_RE = re.compile(r"\byesterday\b", re.IGNORECASE)
_LAST_WEEK_RE = re.compile(r"\blast week\b", re.IGNORECASE)
_THIS_WEEK_RE = re.compile(r"\bthis week\b", re.IGNORECASE)
_LAST_MONTH_RE = re.compile(r"\blast month\b", re.IGNORECASE)
_THIS_MONTH_RE = re.compile(r"\bthis month\b", re.IGNORECASE)
_LAST_YEAR_RE = re.compile(r"\blast year\b", re.IGNORECASE)
_LAST_N_DAYS_RE = re.compile(r"\blast\s+(\d+)\s+days?\b", re.IGNORECASE)
_ON_DATE_RE = re.compile(r"\bon\s+(\d{4}-\d{2}-\d{2})\b")
_ON_DATE_WORDS_RE = re.compile(
    r"\bon\s+(\d{1,2})\s+"
    r"(january|february|march|april|may|june|july|august|september|"
    r"october|november|december)\s+(\d{4})\b", re.IGNORECASE)

_MONTHS = {name: i + 1 for i, name in enumerate(
    ("january", "february", "march", "april", "may", "june", "july",
     "august", "september", "october", "november", "december"))}


class TimeWindow:
    """A parsed time qualification: ``[start, end)`` plus a label.

    ``recency_only`` is True for "most recent / latest" queries,
    which carry no date range — they only ask for newest-first
    ordering. ``start``/``end`` are datetimes (``end`` exclusive).
    """

    def __init__(self, start: _dt.datetime | None,
                 end: _dt.datetime | None, label: str,
                 recency_only: bool = False) -> None:
        self.start = start
        self.end = end
        self.label = label
        self.recency_only = recency_only

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return (f"TimeWindow({self.label!r}, start={self.start}, "
                f"end={self.end}, recency_only={self.recency_only})")


def _day_start(day: _dt.date) -> _dt.datetime:
    return _dt.datetime(day.year, day.month, day.day)


def parse_time_window(query: str,
                      now: _dt.datetime | None = None) -> TimeWindow | None:
    """Parse the time qualification in ``query``, or None.

    Recognised (case-insensitive): "today", "yesterday", "last
    week", "this week", "last month", "this month", "last year",
    "last N days", "on 2026-12-01", "on 1 December 2026", and the
    recency words "most recent" / "latest" / "newest". Anything else
    returns None — an unrecognised time word is never guessed at.
    """
    now = now or _dt.datetime.now()
    today = now.date()
    text = query or ""
    lowered = text.lower()
    if any(word in lowered for word in _RECENCY_WORDS):
        return TimeWindow(None, None, "most_recent", recency_only=True)
    if _TODAY_RE.search(text):
        start = _day_start(today)
        return TimeWindow(start, start + _dt.timedelta(days=1), "today")
    if _YESTERDAY_RE.search(text):
        start = _day_start(today - _dt.timedelta(days=1))
        return TimeWindow(start, start + _dt.timedelta(days=1), "yesterday")
    if _LAST_WEEK_RE.search(text):
        # The 7 days before today (not the calendar week).
        end = _day_start(today)
        return TimeWindow(end - _dt.timedelta(days=7), end, "last_week")
    if _THIS_WEEK_RE.search(text):
        start = _day_start(today - _dt.timedelta(days=today.weekday()))
        return TimeWindow(start, _day_start(today) + _dt.timedelta(days=1),
                          "this_week")
    if _LAST_MONTH_RE.search(text):
        first_this = today.replace(day=1)
        first_last = (first_this - _dt.timedelta(days=1)).replace(day=1)
        return TimeWindow(_day_start(first_last), _day_start(first_this),
                          "last_month")
    if _THIS_MONTH_RE.search(text):
        start = _day_start(today.replace(day=1))
        return TimeWindow(start, _day_start(today) + _dt.timedelta(days=1),
                          "this_month")
    if _LAST_YEAR_RE.search(text):
        start = _dt.datetime(today.year - 1, 1, 1)
        end = _dt.datetime(today.year, 1, 1)
        return TimeWindow(start, end, "last_year")
    match = _LAST_N_DAYS_RE.search(text)
    if match:
        days = int(match.group(1))
        end = _day_start(today)
        return TimeWindow(end - _dt.timedelta(days=days), end,
                          f"last_{days}_days")
    match = _ON_DATE_RE.search(text)
    if match:
        day = _dt.date.fromisoformat(match.group(1))
        start = _day_start(day)
        return TimeWindow(start, start + _dt.timedelta(days=1),
                          f"on_{day.isoformat()}")
    match = _ON_DATE_WORDS_RE.search(text)
    if match:
        day = _dt.date(int(match.group(3)),
                       _MONTHS[match.group(2).lower()],
                       int(match.group(1)))
        start = _day_start(day)
        return TimeWindow(start, start + _dt.timedelta(days=1),
                          f"on_{day.isoformat()}")
    return None


def recency_weight(age: _dt.timedelta,
                   half_life_days: float = 7.0) -> float:
    """Exponential-decay weight for ``age`` (1.0 = just now).

    Halves every ``half_life_days``: an item one half-life old
    scores 0.5, two half-lives 0.25. Future timestamps (clock skew)
    clamp to 1.0; a non-positive half-life raises ValueError.
    """
    if half_life_days <= 0:
        raise ValueError("half_life_days must be positive")
    age_days = max(0.0, age.total_seconds() / 86400.0)
    return 0.5 ** (age_days / half_life_days)


def _parse_created(value: str) -> _dt.datetime | None:
    for fmt in (_TS_FORMAT, "%Y-%m-%d"):
        try:
            return _dt.datetime.strptime(value, fmt)
        except (TypeError, ValueError):
            continue
    return None


def _keyword_score(text: str, tokens: list[str]) -> float:
    """Fraction of query tokens present in ``text`` (0.0–1.0)."""
    if not tokens:
        return 0.0
    lowered = (text or "").lower()
    hits = sum(1 for token in tokens if token in lowered)
    return hits / len(tokens)


def _strip_time_words(query: str) -> str:
    """Remove the time qualification so it does not pollute matching."""
    text = query or ""
    for pattern in (_TODAY_RE, _YESTERDAY_RE, _LAST_WEEK_RE,
                    _THIS_WEEK_RE, _LAST_MONTH_RE, _THIS_MONTH_RE,
                    _LAST_YEAR_RE, _LAST_N_DAYS_RE, _ON_DATE_RE,
                    _ON_DATE_WORDS_RE):
        text = pattern.sub(" ", text)
    lowered = text.lower()
    for word in _RECENCY_WORDS:
        lowered = re.sub(r"\b" + re.escape(word) + r"\b", " ", lowered)
    # Drop the question scaffolding around the topic. Word
    # boundaries matter: a plain replace would eat "my" out of
    # "mystery" and "about" out of "about" substrings.
    for filler in ("what did i do", "what did i", "my", "about",
                   "note", "notes", "most recent"):
        lowered = re.sub(r"\b" + re.escape(filler) + r"\b", " ", lowered)
    lowered = lowered.replace("?", " ")
    return " ".join(lowered.split())


def time_aware_search_memories(store, query: str, top_k: int = 5,
                               now: _dt.datetime | None = None,
                               half_life_days: float = 7.0,
                               keyword_weight: float = 0.5) -> list[dict]:
    """Search live memories, honouring time words and recency.

    Score = ``keyword_weight`` * keyword overlap + (1 -
    ``keyword_weight``) * recency weight. A time window restricts
    the candidates to that range (a query about last week never
    returns a note from last year); a recency-only query returns
    the newest matches first. Each row carries ``time_score``,
    ``keyword_score``, ``recency_weight`` and ``time_window``
    (the parsed label, or None) so the caller can say how the
    answer was chosen.
    """
    now = now or _dt.datetime.now()
    window = parse_time_window(query, now=now)
    topic = _strip_time_words(query)
    tokens = [t for t in re.findall(r"[a-z0-9]+", topic.lower()) if t]
    rows = store.list_memories(limit=10000)
    scored = []
    for row in rows:
        created = _parse_created(row.get("created_at", ""))
        if created is None:
            continue
        if window is not None and not window.recency_only:
            if window.start is not None and created < window.start:
                continue
            if window.end is not None and created >= window.end:
                continue
        keyword = _keyword_score(row.get("text", ""), tokens)
        recency = recency_weight(now - created, half_life_days)
        if tokens and keyword == 0.0:
            continue
        score = keyword_weight * keyword + (1.0 - keyword_weight) * recency
        scored.append({**row, "keyword_score": round(keyword, 4),
                       "recency_weight": round(recency, 4),
                       "time_score": round(score, 4),
                       "time_window": window.label if window else None})
    scored.sort(key=lambda r: (r["time_score"], r["created_at"]),
                reverse=True)
    return scored[:top_k]


def time_aware_search_episodes(episodic, query: str, top_k: int = 5,
                               now: _dt.datetime | None = None,
                               half_life_days: float = 7.0,
                               keyword_weight: float = 0.5) -> list[dict]:
    """Same as :func:`time_aware_search_memories`, over episodes.

    Episodes are dated by ``occurred_at`` (when it happened), not
    by when they were recorded — "what did I do last week?" is
    about the event date.
    """
    from .episodic import EpisodicMemory

    if not isinstance(episodic, EpisodicMemory):
        raise TypeError("episodic must be an EpisodicMemory")
    now = now or _dt.datetime.now()
    window = parse_time_window(query, now=now)
    topic = _strip_time_words(query)
    tokens = [t for t in re.findall(r"[a-z0-9]+", topic.lower()) if t]
    rows = episodic.list_events(limit=10000)
    scored = []
    for row in rows:
        occurred = _parse_created(row.get("occurred_at", ""))
        if occurred is None:
            continue
        if window is not None and not window.recency_only:
            if window.start is not None and occurred < window.start:
                continue
            if window.end is not None and occurred >= window.end:
                continue
        text = " ".join(str(row[c]) for c in
                        ("what", "who", "where_text", "context"))
        keyword = _keyword_score(text, tokens)
        recency = recency_weight(now - occurred, half_life_days)
        if tokens and keyword == 0.0:
            continue
        score = keyword_weight * keyword + (1.0 - keyword_weight) * recency
        scored.append({**row, "keyword_score": round(keyword, 4),
                       "recency_weight": round(recency, 4),
                       "time_score": round(score, 4),
                       "time_window": window.label if window else None})
    scored.sort(key=lambda r: (r["time_score"], r["occurred_at"]),
                reverse=True)
    return scored[:top_k]


__all__ = [
    "TimeWindow",
    "parse_time_window",
    "recency_weight",
    "time_aware_search_episodes",
    "time_aware_search_memories",
]
