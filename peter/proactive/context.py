"""Context Awareness + Predictive Suggestions (PETER 4.0, Phase 6,
items 3E.32 and 3E.33).

Given recent activity records passed in as data, this module
surfaces the most relevant next action with a reason. It reads no
live state (no current app, no location, no microphone) — the caller
supplies the records, and every suggestion must cite the record it
came from: :class:`Suggestion` always carries ``source_record_id``,
and the functions here never emit an uncited suggestion. With no
records, the answer is an empty list, not a guess.

Rules, in priority order (each cites its source record):
  1. ``resume`` — the most recent record marked ``in_progress``
     (e.g. an unfinished task): suggest resuming it.
  2. ``routine`` — an activity that recurs at a similar time of day
     (3+ occurrences, most within one hour of ``now``): suggest it
     is usually done around now.
  3. ``follow_up`` — the most recent record tagged ``follow_up``
     (e.g. a reply owed): suggest following it up.

Only the single best suggestion per rule is returned, at most one
per rule, so Peter never interrupts with a pile of guesses. Nothing
here sends a notification or speaks: the caller decides whether —
and how — to present a suggestion, and the user can opt out.
"""

from __future__ import annotations

import datetime as _dt
from collections import Counter
from dataclasses import dataclass

__all__ = [
    "ActivityRecord",
    "Suggestion",
    "suggest_next_actions",
    "current_context_summary",
]

_ROUTINE_MIN_OCCURRENCES = 3
_ROUTINE_HOUR_WINDOW = 1


@dataclass(frozen=True)
class ActivityRecord:
    """One recent activity, supplied by the caller as data.

    ``kind`` is a short label (e.g. "study", "call", "exercise");
    ``status`` is ``"done"`` or ``"in_progress"``; ``tags`` are
    free labels such as ``"follow_up"``. ``record_id`` must be
    non-empty: it is what suggestions cite.
    """

    record_id: str
    kind: str
    title: str
    occurred_at: _dt.datetime
    status: str = "done"
    detail: str = ""
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not (self.record_id or "").strip():
            raise ValueError("record_id must not be empty")
        if not (self.title or "").strip():
            raise ValueError("title must not be empty")
        if self.status not in ("done", "in_progress"):
            raise ValueError(
                f"status must be 'done' or 'in_progress', "
                f"got {self.status!r}")


@dataclass(frozen=True)
class Suggestion:
    """One next action, always citing the record it came from."""

    text: str
    reason: str
    source_record_id: str
    kind: str  # "resume" | "routine" | "follow_up"
    confidence: float

    def __post_init__(self) -> None:
        if not (self.source_record_id or "").strip():
            raise ValueError(
                "a suggestion must cite its source_record_id")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be between 0.0 and 1.0")


def _resume_suggestion(records: list[ActivityRecord],
                       now: _dt.datetime) -> Suggestion | None:
    """Most recent unfinished activity, if any."""
    open_items = [r for r in records if r.status == "in_progress"]
    if not open_items:
        return None
    latest = max(open_items, key=lambda r: r.occurred_at)
    started = latest.occurred_at.strftime("%a %H:%M")
    return Suggestion(
        text=f"Resume: {latest.title}",
        reason=(f"Left in progress since {started}; "
                "it is the most recent unfinished activity."),
        source_record_id=latest.record_id,
        kind="resume",
        confidence=0.9,
    )


def _routine_suggestion(records: list[ActivityRecord],
                        now: _dt.datetime) -> Suggestion | None:
    """An activity usually done around this time of day."""
    by_kind: dict[str, list[ActivityRecord]] = {}
    for record in records:
        by_kind.setdefault(record.kind, []).append(record)
    best: Suggestion | None = None
    for kind, items in by_kind.items():
        if len(items) < _ROUTINE_MIN_OCCURRENCES:
            continue
        near = [r for r in items
                if abs(r.occurred_at.hour - now.hour)
                <= _ROUTINE_HOUR_WINDOW]
        if len(near) < _ROUTINE_MIN_OCCURRENCES:
            continue
        # Confidence grows with how many of the occurrences are near
        # this hour; the cited record is the most recent near one.
        confidence = round(0.5 + 0.4 * len(near) / len(items), 2)
        latest = max(near, key=lambda r: r.occurred_at)
        candidate = Suggestion(
            text=f"Usually now: {latest.title}",
            reason=(f"{kind} happened {len(near)} times around "
                    f"{now.hour:02d}:00 (out of {len(items)} total)."),
            source_record_id=latest.record_id,
            kind="routine",
            confidence=min(confidence, 0.9),
        )
        if best is None or candidate.confidence > best.confidence:
            best = candidate
    return best


def _follow_up_suggestion(records: list[ActivityRecord],
                          now: _dt.datetime) -> Suggestion | None:
    """Most recent record tagged ``follow_up``."""
    tagged = [r for r in records if "follow_up" in r.tags]
    if not tagged:
        return None
    latest = max(tagged, key=lambda r: r.occurred_at)
    return Suggestion(
        text=f"Follow up: {latest.title}",
        reason="Marked as needing a follow-up.",
        source_record_id=latest.record_id,
        kind="follow_up",
        confidence=0.7,
    )


def suggest_next_actions(records: list[ActivityRecord],
                         now: _dt.datetime) -> list[Suggestion]:
    """Best next actions from ``records``, highest priority first.

    Returns at most one suggestion per rule (resume, routine,
    follow-up), each citing its source record. Empty input returns
    an empty list — never a guess.
    """
    suggestions: list[Suggestion] = []
    for builder in (_resume_suggestion, _routine_suggestion,
                    _follow_up_suggestion):
        suggestion = builder(records, now)
        if suggestion is not None:
            suggestions.append(suggestion)
    return suggestions


def current_context_summary(records: list[ActivityRecord],
                            now: _dt.datetime) -> str:
    """Short summary of the recent context, grounded in ``records``."""
    if not records:
        return "No recent activity to base context on."
    recent = sorted(records, key=lambda r: r.occurred_at,
                    reverse=True)[:3]
    kinds = Counter(r.kind for r in records)
    top_kind, top_count = kinds.most_common(1)[0]
    lines = [
        f"As of {now.strftime('%a %d %b %H:%M')}: "
        f"{len(records)} recent activities; most common: "
        f"{top_kind} ({top_count}).",
    ]
    for record in recent:
        lines.append(
            f"- {record.occurred_at.strftime('%a %H:%M')} "
            f"{record.title} [{record.kind}, {record.status}]"
        )
    return "\n".join(lines)
