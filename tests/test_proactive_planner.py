"""Tests for peter.proactive.planner — Daily AI Planner (3E.29).

Run: ``python -m pytest tests/test_proactive_planner.py -q``

All fixtures are fictional (sample user "Alex") and deterministic:
fixed dates, no clock, no network, no files.
"""

import datetime as dt

import pytest

from peter.proactive.planner import (
    DayPlan,
    HabitInput,
    TaskInput,
    TimeBlock,
    build_day_plan,
    plan_summary,
)

ALEX_DAY = dt.date(2026, 12, 1)


def test_overdue_task_scheduled_first() -> None:
    tasks = [
        TaskInput("Read chapter 5", 60, due=ALEX_DAY + dt.timedelta(days=5),
                  priority=5),
        TaskInput("Submit assignment", 60, due=ALEX_DAY - dt.timedelta(days=1),
                  priority=1),
    ]
    plan = build_day_plan(ALEX_DAY, tasks=tasks)
    titles = [b.title for b in plan.blocks if b.kind == "task"]
    assert titles[0] == "Submit assignment"
    assert "overdue" in plan.blocks[0].reason


def test_task_due_today_before_future_task() -> None:
    tasks = [
        TaskInput("Plan weekend trip", 30,
                  due=ALEX_DAY + dt.timedelta(days=6), priority=5),
        TaskInput("Pay library fine", 30, due=ALEX_DAY, priority=1),
    ]
    plan = build_day_plan(ALEX_DAY, tasks=tasks)
    titles = [b.title for b in plan.blocks if b.kind == "task"]
    assert titles[0] == "Pay library fine"


def test_blocks_do_not_overlap_and_fit_day_window() -> None:
    tasks = [
        TaskInput("Study maths", 120, priority=4),
        TaskInput("Write essay draft", 90, priority=3),
        TaskInput("Revise notes", 45, priority=2),
    ]
    habits = [HabitInput("Morning walk", "07:30", minutes=30)]
    plan = build_day_plan(ALEX_DAY, tasks=tasks, habits=habits,
                          day_start="07:00", day_end="21:00")
    ordered = sorted(plan.blocks, key=lambda b: b.start)
    for first, second in zip(ordered, ordered[1:]):
        assert first.end <= second.start
    for block in plan.blocks:
        assert block.start.time() >= dt.time(7, 0)
        assert block.end.time() <= dt.time(21, 0)


def test_habit_anchored_at_preferred_time_when_free() -> None:
    habits = [HabitInput("Evening run", "18:00", minutes=30)]
    plan = build_day_plan(ALEX_DAY, habits=habits)
    habit_blocks = [b for b in plan.blocks if b.kind == "habit"]
    assert len(habit_blocks) == 1
    assert habit_blocks[0].start.time() == dt.time(18, 0)
    assert habit_blocks[0].end.time() == dt.time(18, 30)


def test_oversized_task_reported_unscheduled_not_dropped() -> None:
    tasks = [TaskInput("Write whole thesis", 60 * 20, priority=5)]
    plan = build_day_plan(ALEX_DAY, tasks=tasks,
                          day_start="09:00", day_end="10:00")
    assert plan.blocks == []
    assert len(plan.unscheduled) == 1
    assert plan.unscheduled[0]["title"] == "Write whole thesis"
    assert "does not fit" in plan.unscheduled[0]["reason"]


def test_empty_inputs_give_empty_plan() -> None:
    plan = build_day_plan(ALEX_DAY)
    assert isinstance(plan, DayPlan)
    assert plan.blocks == []
    assert plan.unscheduled == []
    assert plan.scheduled_minutes == 0


def test_breaks_inserted_between_blocks() -> None:
    tasks = [
        TaskInput("Task A", 60, priority=5),
        TaskInput("Task B", 60, priority=4),
    ]
    plan = build_day_plan(ALEX_DAY, tasks=tasks, break_minutes=10)
    breaks = [b for b in plan.blocks if b.kind == "break"]
    assert len(breaks) == 1
    assert isinstance(breaks[0], TimeBlock)


def test_summary_mentions_blocks_and_unscheduled() -> None:
    tasks = [TaskInput("Huge task", 60 * 20, priority=5)]
    plan = build_day_plan(ALEX_DAY, tasks=tasks,
                          day_start="09:00", day_end="10:00")
    summary = plan_summary(plan)
    assert "2026-12-01" in summary
    assert "Not scheduled: Huge task" in summary


def test_invalid_inputs_rejected() -> None:
    with pytest.raises(ValueError):
        TaskInput("", 30)
    with pytest.raises(ValueError):
        TaskInput("Bad estimate", 0)
    with pytest.raises(ValueError):
        TaskInput("Bad priority", 30, priority=9)
    with pytest.raises(ValueError):
        HabitInput("Walk", "25:00")
    with pytest.raises(ValueError):
        build_day_plan(ALEX_DAY, day_start="21:00", day_end="09:00")
