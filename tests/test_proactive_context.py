"""Tests for peter.proactive.context — Context Awareness +
Predictive Suggestions (3E.32, 3E.33).

Run: ``python -m pytest tests/test_proactive_context.py -q``

All fixtures are fictional (sample user "Alex") and deterministic:
fixed datetimes, no clock, no network, no files. Every suggestion
must cite the record it came from — that rule is tested directly.
"""

import datetime as dt

import pytest

from peter.proactive.context import (
    ActivityRecord,
    Suggestion,
    current_context_summary,
    suggest_next_actions,
)

NOW = dt.datetime(2026, 12, 1, 18, 5, 0)


def _alex_records():
    return [
        # Alex studies most evenings around 18:00.
        ActivityRecord("a1", "study", "Revise maths notes",
                       dt.datetime(2026, 11, 28, 18, 10)),
        ActivityRecord("a2", "study", "Revise maths notes",
                       dt.datetime(2026, 11, 29, 18, 0)),
        ActivityRecord("a3", "study", "Revise maths notes",
                       dt.datetime(2026, 11, 30, 17, 55)),
        # Left in progress yesterday.
        ActivityRecord("a4", "project", "Draft project report",
                       dt.datetime(2026, 11, 30, 20, 30),
                       status="in_progress"),
        # Needs a reply.
        ActivityRecord("a5", "call", "Call tutor back",
                       dt.datetime(2026, 11, 30, 12, 0),
                       tags=("follow_up",)),
    ]


def test_resume_suggestion_cites_in_progress_record() -> None:
    suggestions = suggest_next_actions(_alex_records(), NOW)
    resume = next(s for s in suggestions if s.kind == "resume")
    assert resume.source_record_id == "a4"
    assert "Draft project report" in resume.text
    assert resume.confidence == 0.9


def test_routine_suggestion_for_usual_time() -> None:
    suggestions = suggest_next_actions(_alex_records(), NOW)
    routine = next(s for s in suggestions if s.kind == "routine")
    assert routine.source_record_id in ("a1", "a2", "a3")
    assert "Revise maths notes" in routine.text
    assert "18:00" in routine.reason


def test_follow_up_suggestion_cites_tagged_record() -> None:
    suggestions = suggest_next_actions(_alex_records(), NOW)
    follow_up = next(s for s in suggestions if s.kind == "follow_up")
    assert follow_up.source_record_id == "a5"
    assert "Call tutor back" in follow_up.text


def test_suggestion_order_is_resume_routine_follow_up() -> None:
    kinds = [s.kind for s in suggest_next_actions(_alex_records(), NOW)]
    assert kinds == ["resume", "routine", "follow_up"]


def test_every_suggestion_cites_a_real_record() -> None:
    records = _alex_records()
    known_ids = {r.record_id for r in records}
    for suggestion in suggest_next_actions(records, NOW):
        assert suggestion.source_record_id in known_ids
        assert suggestion.source_record_id != ""


def test_no_records_means_no_suggestions_not_a_guess() -> None:
    assert suggest_next_actions([], NOW) == []
    assert current_context_summary([], NOW) == \
        "No recent activity to base context on."


def test_routine_needs_three_occurrences_near_now() -> None:
    records = [
        ActivityRecord("b1", "exercise", "Morning run",
                       dt.datetime(2026, 11, 30, 7, 0)),
        ActivityRecord("b2", "exercise", "Morning run",
                       dt.datetime(2026, 11, 29, 7, 0)),
    ]
    assert suggest_next_actions(records, NOW) == []


def test_context_summary_grounds_in_records() -> None:
    summary = current_context_summary(_alex_records(), NOW)
    assert "5 recent activities" in summary
    assert "most common: study (3)" in summary
    assert "Draft project report" in summary


def test_uncited_suggestion_is_rejected() -> None:
    with pytest.raises(ValueError):
        Suggestion(text="Do something", reason="No source",
                   source_record_id="", kind="routine", confidence=0.5)
    with pytest.raises(ValueError):
        ActivityRecord("", "study", "No id",
                       dt.datetime(2026, 12, 1, 9, 0))
    with pytest.raises(ValueError):
        ActivityRecord("c1", "study", "Bad status",
                       dt.datetime(2026, 12, 1, 9, 0),
                       status="maybe")
