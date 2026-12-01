"""Tests for peter.proactive.goals — Goal Tracking (3E.35).

Run: ``python -m pytest tests/test_proactive_goals.py -q``

All fixtures are fictional (sample user "Alex") and deterministic:
fixed dates, no clock, no network, no files, no database — the
goals table is schema-only (see ``GOALS_TABLE_SCHEMA``).
"""

import datetime as dt

import pytest

from peter.proactive.goals import (
    GOALS_TABLE_SCHEMA,
    Milestone,
    Goal,
    days_remaining,
    goal_report,
    goal_status,
    goals_summary,
    milestone_progress,
    progress_percent,
)

TODAY = dt.date(2026, 12, 1)


def _alex_goal():
    return Goal(
        title="Read 12 books",
        target=12,
        current=3,
        unit="books",
        deadline=dt.date(2026, 12, 31),
        created=dt.date(2026, 11, 20),
        milestones=[
            Milestone("Finish book 3", done=True),
            Milestone("Finish book 6"),
            Milestone("Finish book 12"),
        ],
    )


def test_progress_percent_and_milestones() -> None:
    goal = _alex_goal()
    assert progress_percent(goal) == 25.0
    assert milestone_progress(goal) == {"done": 1, "total": 3,
                                        "percent": 33.3}


def test_add_progress_and_cap_at_100() -> None:
    goal = _alex_goal().add_progress(2)
    assert goal.current == 5
    assert progress_percent(goal) == 41.7
    finished = _alex_goal().add_progress(20)
    assert progress_percent(finished) == 100.0
    assert goal_status(finished, TODAY) == "completed"


def test_complete_milestone_and_unknown_name() -> None:
    goal = _alex_goal().complete_milestone("finish book 6")
    assert milestone_progress(goal)["done"] == 2
    with pytest.raises(ValueError):
        _alex_goal().complete_milestone("No such milestone")


def test_statuses_on_track_at_risk_overdue() -> None:
    assert goal_status(_alex_goal(), TODAY) == "on_track"
    at_risk = Goal("Finish course", target=10, current=2,
                   deadline=dt.date(2026, 12, 5))
    assert goal_status(at_risk, TODAY) == "at_risk"
    overdue = Goal("Old goal", target=10, current=2,
                   deadline=dt.date(2026, 11, 20))
    assert goal_status(overdue, TODAY) == "overdue"
    assert days_remaining(overdue, TODAY) == -11


def test_behind_when_progress_lags_elapsed_time() -> None:
    goal = Goal("Run 100 km", target=100, current=5, unit="km",
                deadline=dt.date(2026, 12, 31),
                created=dt.date(2026, 11, 1))
    # 30 of 60 days elapsed (50% expected) but only 5% done.
    assert goal_status(goal, TODAY) == "behind"


def test_no_deadline_never_overdue_or_at_risk() -> None:
    goal = Goal("Learn guitar", target=100, current=1)
    assert days_remaining(goal, TODAY) is None
    assert goal_status(goal, TODAY) == "on_track"


def test_goal_report_is_json_friendly() -> None:
    report = goal_report(_alex_goal(), TODAY)
    assert report["title"] == "Read 12 books"
    assert report["progress_percent"] == 25.0
    assert report["status"] == "on_track"
    assert report["days_remaining"] == 30
    assert report["deadline"] == "2026-12-31"
    assert report["milestones_done"] == 1
    assert report["milestones_total"] == 3


def test_goals_summary_and_empty() -> None:
    summary = goals_summary([_alex_goal()], TODAY)
    assert "Read 12 books: 25.0% (3/12 books)" in summary
    assert "30 days left" in summary
    assert goals_summary([], TODAY) == "No goals yet."


def test_invalid_goals_rejected() -> None:
    with pytest.raises(ValueError):
        Goal("", target=10)
    with pytest.raises(ValueError):
        Goal("Bad target", target=0)
    with pytest.raises(ValueError):
        Goal("Bad current", target=10, current=-1)
    with pytest.raises(ValueError):
        Milestone("")
    with pytest.raises(ValueError):
        _alex_goal().add_progress(-1)


def test_schema_defines_goals_tables() -> None:
    assert "CREATE TABLE IF NOT EXISTS goals" in GOALS_TABLE_SCHEMA
    assert "CREATE TABLE IF NOT EXISTS goal_milestones" in \
        GOALS_TABLE_SCHEMA
    assert "REFERENCES goals(id)" in GOALS_TABLE_SCHEMA
