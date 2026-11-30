"""Routine Learning (PETER 4.0, Phase 6, item 3E.31).

Pattern detection from routine records passed in as data. Nothing
is invented: a pattern is only reported for an action that actually
appears in the records, and only when it meets ``min_occurrences``.
No live activity feed is read here — the caller supplies the
records (for example from the user's own history, with opt-in).

For each action the module reports:
  * ``occurrences`` — how many times it was seen;
  * ``typical_hour`` — the modal hour of day, with ``hour_spread``
    (how many distinct hours it spans) as a consistency measure;
  * ``typical_weekdays`` — weekdays it occurs on most often;
  * ``streak`` — the longest run of consecutive days it occurred;
  * ``confidence`` — 0.0-1.0, from occurrence count and time
    consistency (see :func:`_confidence`).

A pattern with fewer than ``min_occurrences`` records is not a
pattern yet; it is reported in ``too_few`` so the caller can say
honestly "not enough data" instead of guessing.
"""

from __future__ import annotations

import datetime as _dt
from collections import Counter
from dataclasses import dataclass, field

__all__ = [
    "RoutineRecord",
    "LearnedPattern",
    "detect_patterns",
    "pattern_summary",
]

_DEFAULT_MIN_OCCURRENCES = 3


@dataclass(frozen=True)
class RoutineRecord:
    """One observed occurrence of a routine action.

    ``action`` is a short label supplied by the caller (e.g.
    "morning walk"); ``occurred_at`` is a local datetime;
    ``context`` is free-form extra detail (e.g. "with a friend")
    and is never used to invent a new action.
    """

    action: str
    occurred_at: _dt.datetime
    context: str = ""

    def __post_init__(self) -> None:
        if not (self.action or "").strip():
            raise ValueError("action must not be empty")


@dataclass
class LearnedPattern:
    """A detected routine, with the evidence behind it."""

    action: str
    occurrences: int
    typical_hour: int
    hour_spread: int
    typical_weekdays: list[int] = field(default_factory=list)
    streak: int = 0
    confidence: float = 0.0
    first_seen: _dt.date | None = None
    last_seen: _dt.date | None = None

    @property
    def time_label(self) -> str:
        """Human label for the typical hour, e.g. "07:00"."""
        return f"{self.typical_hour:02d}:00"


def _longest_streak(days: set[_dt.date]) -> int:
    """Longest run of consecutive calendar days in ``days``."""
    if not days:
        return 0
    best = run = 1
    ordered = sorted(days)
    for prev, today in zip(ordered, ordered[1:]):
        if (today - prev).days == 1:
            run += 1
            best = max(best, run)
        else:
            run = 1
    return best


def _confidence(occurrences: int, hour_spread: int,
                total_hours: int = 24) -> float:
    """Confidence 0.0-1.0 from count and time consistency.

    More occurrences raise confidence (saturating around 10); a
    narrow hour spread raises it, a wide spread lowers it. The
    value is a heuristic score for ranking, not a probability.
    """
    count_part = min(occurrences, 10) / 10.0
    spread_part = 1.0 - (hour_spread - 1) / max(total_hours - 1, 1)
    return round(0.6 * count_part + 0.4 * spread_part, 2)


def detect_patterns(
    records: list[RoutineRecord],
    min_occurrences: int = _DEFAULT_MIN_OCCURRENCES,
) -> dict:
    """Detect routine patterns in ``records``.

    Returns ``{"patterns": [...], "too_few": [...]}`` where
    ``patterns`` holds :class:`LearnedPattern` objects (sorted by
    confidence, then occurrences, then action name) and ``too_few``
    holds the action names seen fewer than ``min_occurrences``
    times. Actions are grouped case-insensitively by their stripped
    label; the label reported is the most common original spelling.
    """
    if min_occurrences < 1:
        raise ValueError("min_occurrences must be at least 1")

    grouped: dict[str, list[RoutineRecord]] = {}
    spellings: dict[str, Counter] = {}
    for record in records:
        key = record.action.strip().lower()
        grouped.setdefault(key, []).append(record)
        spellings.setdefault(key, Counter())[record.action.strip()] += 1

    patterns: list[LearnedPattern] = []
    too_few: list[str] = []
    for key, items in grouped.items():
        label = spellings[key].most_common(1)[0][0]
        if len(items) < min_occurrences:
            too_few.append(label)
            continue
        hours = Counter(r.occurred_at.hour for r in items)
        typical_hour = hours.most_common(1)[0][0]
        weekdays = Counter(r.occurred_at.weekday() for r in items)
        top_weekday_count = weekdays.most_common(1)[0][1]
        typical_weekdays = sorted(
            day for day, count in weekdays.items()
            if count == top_weekday_count)
        days = {r.occurred_at.date() for r in items}
        patterns.append(LearnedPattern(
            action=label,
            occurrences=len(items),
            typical_hour=typical_hour,
            hour_spread=len(hours),
            typical_weekdays=typical_weekdays,
            streak=_longest_streak(days),
            confidence=_confidence(len(items), len(hours)),
            first_seen=min(days),
            last_seen=max(days),
        ))

    patterns.sort(key=lambda p: (-p.confidence, -p.occurrences, p.action))
    return {"patterns": patterns, "too_few": sorted(too_few)}


def pattern_summary(result: dict) -> str:
    """One human-readable summary of a :func:`detect_patterns` result."""
    patterns: list[LearnedPattern] = result.get("patterns", [])
    too_few: list[str] = result.get("too_few", [])
    if not patterns and not too_few:
        return "No routine records to learn from."
    lines = []
    for pattern in patterns:
        weekday_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        days = ", ".join(weekday_names[d] for d in pattern.typical_weekdays)
        lines.append(
            f"{pattern.action}: usually around {pattern.time_label} "
            f"({days}), {pattern.occurrences} times, "
            f"streak {pattern.streak} day"
            f"{'s' if pattern.streak != 1 else ''}, "
            f"confidence {pattern.confidence:.2f}."
        )
    if too_few:
        lines.append(
            "Not enough data yet for: " + ", ".join(too_few) + "."
        )
    return "\n".join(lines)
