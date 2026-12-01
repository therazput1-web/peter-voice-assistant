"""Tests for peter.proactive.reminders — Smart Reminder Engine (3E.30).

Run: ``python -m pytest tests/test_proactive_reminders.py -q``

All fixtures are fictional (sample user "Alex") and deterministic:
fixed datetimes, no clock, no network, no files. Scheduling
execution is NOT tested here — firing belongs to the durable
scheduler (``peter.scheduler``); only the payload shape is checked.
"""

import datetime as dt

import pytest

from peter.proactive.reminders import (
    Reminder,
    due_reminders,
    next_occurrence,
    overdue_reminders,
    summarize_all,
    summarize_reminder,
    to_job_payload,
)

NOW = dt.datetime(2026, 12, 1, 10, 0, 0)


def _alex_reminders():
    return [
        Reminder("Submit assignment", dt.datetime(2026, 12, 1, 9, 0),
                 reminder_id="r1"),
        Reminder("Water the plants", dt.datetime(2026, 12, 1, 10, 30),
                 reminder_id="r2"),
        Reminder("Call Alex's tutor", dt.datetime(2026, 12, 2, 9, 0),
                 reminder_id="r3"),
    ]


def test_due_reminders_only_past_due_and_sorted() -> None:
    due = due_reminders(_alex_reminders(), NOW)
    assert [r.title for r in due] == ["Submit assignment"]


def test_done_reminder_never_due() -> None:
    reminders = [Reminder("Done task", dt.datetime(2026, 12, 1, 8, 0),
                          reminder_id="r0").mark_done()]
    assert due_reminders(reminders, NOW) == []


def test_overdue_minutes_computed() -> None:
    overdue = overdue_reminders(_alex_reminders(), NOW)
    assert len(overdue) == 1
    assert overdue[0]["reminder"].title == "Submit assignment"
    assert overdue[0]["overdue_minutes"] == 60


def test_next_occurrence_daily_and_weekly() -> None:
    daily = Reminder("Morning walk", dt.datetime(2026, 12, 1, 7, 0),
                     recurrence="daily")
    assert next_occurrence(daily, NOW) == dt.datetime(2026, 12, 2, 7, 0)
    weekly = Reminder("Weekly review", dt.datetime(2026, 11, 24, 18, 0),
                      recurrence="weekly")
    assert next_occurrence(weekly, NOW) == dt.datetime(2026, 12, 1, 18, 0)
    one_off = Reminder("One-off", dt.datetime(2026, 12, 1, 9, 0))
    assert next_occurrence(one_off, NOW) is None


def test_snooze_postpones_effective_due() -> None:
    reminder = Reminder("Submit assignment",
                        dt.datetime(2026, 12, 1, 9, 0), reminder_id="r1")
    snoozed = reminder.snooze(90)
    assert snoozed.effective_due == dt.datetime(2026, 12, 1, 10, 30)
    assert due_reminders([snoozed], NOW) == []
    assert due_reminders([snoozed], dt.datetime(2026, 12, 1, 10, 31)) \
        == [snoozed]
    with pytest.raises(ValueError):
        reminder.snooze(0)


def test_summarize_states() -> None:
    overdue = Reminder("Submit assignment",
                       dt.datetime(2026, 12, 1, 9, 0))
    assert "Overdue by 60 min" in summarize_reminder(overdue, NOW)
    soon = Reminder("Water the plants",
                    dt.datetime(2026, 12, 1, 10, 30))
    assert "due in 30 min" in summarize_reminder(soon, NOW)
    daily = Reminder("Morning walk", dt.datetime(2026, 12, 1, 7, 0),
                     recurrence="daily")
    assert "repeats daily" in summarize_reminder(daily, NOW)
    done = Reminder("Done task", dt.datetime(2026, 12, 1, 8, 0)).mark_done()
    assert summarize_reminder(done, NOW).startswith("Done:")


def test_summarize_all_counts_overdue_and_empty() -> None:
    summary = summarize_all(_alex_reminders(), NOW)
    assert summary.startswith("1 overdue reminder.")
    assert "Submit assignment" in summary
    assert summarize_all([], NOW) == "No active reminders."


def test_job_payload_shape_for_durable_scheduler() -> None:
    reminder = Reminder("Submit assignment",
                        dt.datetime(2026, 12, 1, 9, 0),
                        reminder_id="r1", recurrence="daily")
    payload = to_job_payload(reminder)
    assert payload["kind"] == "reminder"
    assert payload["text"] == "Reminder: Submit assignment"
    assert payload["due"] == "2026-12-01 09:00:00"
    assert payload["recurrence"] == "daily"
    assert payload["reminder_id"] == "r1"


def test_invalid_reminder_rejected() -> None:
    with pytest.raises(ValueError):
        Reminder("", dt.datetime(2026, 12, 1, 9, 0))
    with pytest.raises(ValueError):
        Reminder("Bad recurrence", dt.datetime(2026, 12, 1, 9, 0),
                 recurrence="monthly")
