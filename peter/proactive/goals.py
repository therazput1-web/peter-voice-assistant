"""Goal Tracking (PETER 4.0, Phase 6, item 3E.35).

Goal model (title, numeric target, deadline, milestones, progress)
plus progress computation and status reports. Pure logic — no I/O.

Persistence is NOT done here. The schema the Phase 6 coordinator
needs is given in :data:`GOALS_TABLE_SCHEMA`: it should be added to
``peter.db`` by the coordinator (``peter/store.py`` is owned by
another stream and is not edited by this module). Until that table
exists, goals live only in memory as :class:`Goal` objects.
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass, field

__all__ = [
    "Milestone",
    "Goal",
    "GOALS_TABLE_SCHEMA",
    "progress_fraction",
    "progress_percent",
    "milestone_progress",
    "days_remaining",
    "goal_status",
    "goal_report",
    "goals_summary",
]

GOALS_TABLE_SCHEMA = """
-- Goals table for peter.db (to be added by the Phase 6 coordinator;
-- this module defines the schema only and never touches the store).
CREATE TABLE IF NOT EXISTS goals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    target REAL NOT NULL,
    unit TEXT NOT NULL DEFAULT '',
    current REAL NOT NULL DEFAULT 0,
    deadline TEXT,
    created_at TEXT NOT NULL,
    data TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS goal_milestones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    goal_id INTEGER NOT NULL REFERENCES goals(id),
    title TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0
);
"""


@dataclass(frozen=True)
class Milestone:
    """One step towards a goal."""

    title: str
    done: bool = False

    def __post_init__(self) -> None:
        if not (self.title or "").strip():
            raise ValueError("milestone title must not be empty")


@dataclass
class Goal:
    """A goal with a numeric target and optional milestones.

    ``target`` must be > 0 and ``current`` >= 0; progress is
    ``current / target`` (capped at 1.0 for reporting). ``deadline``
    is a date or None (no deadline). ``unit`` is a free label such
    as "pages", "km" or "hours".
    """

    title: str
    target: float
    current: float = 0.0
    unit: str = ""
    deadline: _dt.date | None = None
    milestones: list[Milestone] = field(default_factory=list)
    created: _dt.date | None = None

    def __post_init__(self) -> None:
        if not (self.title or "").strip():
            raise ValueError("goal title must not be empty")
        if self.target <= 0:
            raise ValueError("target must be positive")
        if self.current < 0:
            raise ValueError("current must not be negative")

    def add_progress(self, amount: float) -> "Goal":
        """Return a copy with ``amount`` added to ``current``."""
        if amount < 0:
            raise ValueError("progress amount must not be negative")
        return Goal(
            title=self.title, target=self.target,
            current=self.current + amount, unit=self.unit,
            deadline=self.deadline, milestones=list(self.milestones),
            created=self.created,
        )

    def complete_milestone(self, title: str) -> "Goal":
        """Return a copy with the named milestone marked done.

        Raises ValueError when no milestone has that title.
        """
        found = False
        updated = []
        for milestone in self.milestones:
            if milestone.title.strip().lower() == title.strip().lower():
                found = True
                updated.append(Milestone(title=milestone.title, done=True))
            else:
                updated.append(milestone)
        if not found:
            raise ValueError(f"no milestone named {title!r}")
        return Goal(
            title=self.title, target=self.target, current=self.current,
            unit=self.unit, deadline=self.deadline, milestones=updated,
            created=self.created,
        )


def progress_fraction(goal: Goal) -> float:
    """Progress as a 0.0-1.0 fraction (capped at 1.0)."""
    return min(goal.current / goal.target, 1.0)


def progress_percent(goal: Goal) -> float:
    """Progress as a percentage, rounded to one decimal."""
    return round(progress_fraction(goal) * 100, 1)


def milestone_progress(goal: Goal) -> dict:
    """Milestone counts: ``{"done": n, "total": n, "percent": float}``."""
    total = len(goal.milestones)
    done = sum(1 for m in goal.milestones if m.done)
    percent = round(done / total * 100, 1) if total else 0.0
    return {"done": done, "total": total, "percent": percent}


def days_remaining(goal: Goal, today: _dt.date) -> int | None:
    """Days until the deadline (negative when overdue); None if unset."""
    if goal.deadline is None:
        return None
    return (goal.deadline - today).days


def goal_status(goal: Goal, today: _dt.date) -> str:
    """Status: completed | overdue | at_risk | behind | on_track.

    - ``completed``: progress is 100%.
    - ``overdue``: past the deadline and not complete.
    - ``at_risk``: deadline within 7 days and progress under 50%.
    - ``behind``: less than half the time left would suggest — i.e.
      progress is below the share of elapsed time since creation
      (only when a creation date and a deadline are both known).
    - ``on_track``: everything else.
    """
    if progress_fraction(goal) >= 1.0:
        return "completed"
    remaining = days_remaining(goal, today)
    if remaining is not None and remaining < 0:
        return "overdue"
    if remaining is not None and remaining <= 7 \
            and progress_fraction(goal) < 0.5:
        return "at_risk"
    if goal.created is not None and goal.deadline is not None \
            and goal.deadline > goal.created:
        total_days = (goal.deadline - goal.created).days
        elapsed_days = (today - goal.created).days
        if total_days > 0 and 0 <= elapsed_days <= total_days:
            expected = elapsed_days / total_days
            if progress_fraction(goal) < expected * 0.8:
                return "behind"
    return "on_track"


def goal_report(goal: Goal, today: _dt.date) -> dict:
    """Full status report for one goal (JSON-friendly)."""
    milestones = milestone_progress(goal)
    remaining = days_remaining(goal, today)
    return {
        "title": goal.title,
        "progress_percent": progress_percent(goal),
        "current": goal.current,
        "target": goal.target,
        "unit": goal.unit,
        "status": goal_status(goal, today),
        "days_remaining": remaining,
        "milestones_done": milestones["done"],
        "milestones_total": milestones["total"],
        "milestones_percent": milestones["percent"],
        "deadline": goal.deadline.isoformat() if goal.deadline else None,
    }


def goals_summary(goals: list[Goal], today: _dt.date) -> str:
    """One human-readable summary line per goal, plus a header."""
    if not goals:
        return "No goals yet."
    lines = []
    for goal in sorted(goals, key=lambda g: g.title.lower()):
        report = goal_report(goal, today)
        unit = f" {goal.unit}" if goal.unit else ""
        deadline = (
            f", {report['days_remaining']} days left"
            if report["days_remaining"] is not None
            else ", no deadline"
        )
        lines.append(
            f"{goal.title}: {report['progress_percent']}% "
            f"({goal.current:g}/{goal.target:g}{unit}) — "
            f"{report['status']}{deadline}; milestones "
            f"{report['milestones_done']}/{report['milestones_total']}."
        )
    return "\n".join(lines)
