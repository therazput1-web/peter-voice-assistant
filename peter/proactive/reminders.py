"""Smart Reminder Engine (PETER 4.0, Phase 6, item 3E.30).

The reminder *model* plus due/overdue computation and a natural
language summary. This module never fires a reminder itself:
scheduling execution belongs to the existing durable scheduler
(``peter.scheduler.DurableScheduler`` / the ``jobs`` table in
``peter.db``). Use :func:`to_job_payload` to build the payload that
the durable scheduler stores, then hand it to
``DurableScheduler.schedule(...)`` — do not re-implement scheduling
here.

Reminders are location-free by design: Peter has no live location
source in this phase, so no location-based trigger is claimed.
Recurrence is limited to what the model can compute exactly from
the data given: ``"none"``, ``"daily"`` and ``"weekly"``.
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass

__all__ = [
    "Reminder",
    "RECURRENCES",
    "due_reminders",
    "overdue_reminders",
    "next_occurrence",
    "summarize_reminder",
    "summarize_all",
    "to_job_payload",
]

RECURRENCES = ("none", "daily", "weekly")


@dataclass(frozen=True)
class Reminder:
    """One reminder.

    ``due`` is a timezone-naive local datetime (Peter stores local
    time, like the durable scheduler's "YYYY-MM-DD HH:MM:SS").
    ``recurrence`` is one of :data:`RECURRENCES`. ``snoozed_until``
    postpones the reminder without changing its original ``due``.
    """

    title: str
    due: _dt.datetime
    recurrence: str = "none"
    reminder_id: str = ""
    snoozed_until: _dt.datetime | None = None
    done: bool = False

    def __post_init__(self) -> None:
        if not (self.title or "").strip():
            raise ValueError("reminder title must not be empty")
        if self.recurrence not in RECURRENCES:
            raise ValueError(
                f"recurrence must be one of {RECURRENCES}, "
                f"got {self.recurrence!r}")

    @property
    def effective_due(self) -> _dt.datetime:
        """The time that actually triggers: the snooze wins over due."""
        if self.snoozed_until is not None:
            return max(self.due, self.snoozed_until)
        return self.due

    def snooze(self, minutes: int) -> "Reminder":
        """Return a copy snoozed ``minutes`` from its effective due."""
        if minutes <= 0:
            raise ValueError("snooze minutes must be positive")
        return Reminder(
            title=self.title, due=self.due, recurrence=self.recurrence,
            reminder_id=self.reminder_id, done=self.done,
            snoozed_until=self.effective_due + _dt.timedelta(minutes=minutes),
        )

    def mark_done(self) -> "Reminder":
        """Return a copy marked done."""
        return Reminder(
            title=self.title, due=self.due, recurrence=self.recurrence,
            reminder_id=self.reminder_id, snoozed_until=self.snoozed_until,
            done=True,
        )


def _active(reminders: list[Reminder]) -> list[Reminder]:
    return [r for r in reminders if not r.done]


def due_reminders(reminders: list[Reminder],
                   now: _dt.datetime) -> list[Reminder]:
    """Reminders whose effective due time is at or before ``now``.

    Sorted by effective due time (earliest first). Done reminders
    are never due.
    """
    return sorted(
        (r for r in _active(reminders) if r.effective_due <= now),
        key=lambda r: (r.effective_due, r.title.lower()),
    )


def overdue_reminders(reminders: list[Reminder],
                       now: _dt.datetime) -> list[dict]:
    """Due reminders with how long they have been waiting.

    Each entry is ``{"reminder": ..., "overdue_minutes": int}``.
    """
    return [
        {
            "reminder": r,
            "overdue_minutes": int(
                (now - r.effective_due).total_seconds() // 60),
        }
        for r in due_reminders(reminders, now)
    ]


def next_occurrence(reminder: Reminder,
                    after: _dt.datetime) -> _dt.datetime | None:
    """Next firing time after ``after`` for a recurring reminder.

    Returns None for one-off reminders and for done reminders.
    A daily reminder fires at the same clock time each day; a weekly
    one fires at the same weekday and clock time each week.
    """
    if reminder.done or reminder.recurrence == "none":
        return None
    step = _dt.timedelta(days=1 if reminder.recurrence == "daily" else 7)
    candidate = reminder.effective_due
    while candidate <= after:
        candidate += step
    return candidate


def summarize_reminder(reminder: Reminder,
                       now: _dt.datetime) -> str:
    """One natural-language line about a reminder, relative to ``now``."""
    when = reminder.effective_due.strftime("%a %d %b, %H:%M")
    if reminder.done:
        return f"Done: {reminder.title} (was due {when})."
    delta = reminder.effective_due - now
    minutes = int(delta.total_seconds() // 60)
    recur = (f" (repeats {reminder.recurrence})"
             if reminder.recurrence != "none" else "")
    if minutes < 0:
        return (f"Overdue by {-minutes} min: {reminder.title} "
                f"(was due {when}){recur}.")
    if minutes == 0:
        state = "due now"
    elif minutes < 60:
        state = f"due in {minutes} min"
    elif minutes < 60 * 24:
        hours, mins = divmod(minutes, 60)
        state = f"due in {hours}h {mins}m" if mins else f"due in {hours}h"
    else:
        days, rest = divmod(minutes, 60 * 24)
        state = f"due in {days} day{'s' if days != 1 else ''}"
        if rest >= 60:
            state += f" {rest // 60}h"
    return f"{reminder.title} — {state} ({when}){recur}."


def summarize_all(reminders: list[Reminder], now: _dt.datetime) -> str:
    """Summary of all active reminders, soonest first."""
    active = sorted(_active(reminders),
                    key=lambda r: (r.effective_due, r.title.lower()))
    if not active:
        return "No active reminders."
    lines = [summarize_reminder(r, now) for r in active]
    overdue = len(overdue_reminders(reminders, now))
    if overdue:
        lines.insert(0, f"{overdue} overdue reminder"
                        f"{'s' if overdue != 1 else ''}.")
    return "\n".join(lines)


def to_job_payload(reminder: Reminder) -> dict:
    """Payload for the durable scheduler (``peter.scheduler``).

    The caller stores it with e.g.::

        scheduler.schedule(
            name=f"reminder:{reminder.reminder_id or reminder.title}",
            run_at=reminder.effective_due.strftime("%Y-%m-%d %H:%M:%S"),
            payload=to_job_payload(reminder),
        )

    The ``"text"`` payload is what the scheduler's handler speaks.
    This function only *builds* the dict; it schedules nothing.
    """
    return {
        "kind": "reminder",
        "text": f"Reminder: {reminder.title}",
        "title": reminder.title,
        "reminder_id": reminder.reminder_id,
        "recurrence": reminder.recurrence,
        "due": reminder.effective_due.strftime("%Y-%m-%d %H:%M:%S"),
    }
