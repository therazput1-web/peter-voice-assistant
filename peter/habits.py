"""Habit tracker (v3.4.0).

"aaj exercise ho gaya" / "habit exercise add karo" tracks habits in
a local-only ``habits.json`` (gitignored, never pushed). Each habit
keeps the set of dates it was done, so Peter can report streaks:
"meri streak dikhao" speaks the current streak of every habit.

File shape: {"habits": {"exercise": {"done": ["2026-11-30", ...]}}}.
"""

from __future__ import annotations

import datetime

from .features import load_json_file, save_json_file

HABITS_FILE = "habits.json"


def _load(path: str) -> dict:
    data = load_json_file(path)
    if not isinstance(data, dict):
        return {"habits": {}}
    habits = data.get("habits")
    if not isinstance(habits, dict):
        data["habits"] = {}
    return data


def list_habits(path: str) -> list[str]:
    """Habit names, in the order they were added."""
    return list(_load(path).get("habits", {}).keys())


def add_habit(path: str, name: str) -> bool:
    """Add a habit. False when the name is empty or already exists."""
    name = (name or "").strip().lower()
    if not name:
        return False
    data = _load(path)
    if name in data["habits"]:
        return False
    data["habits"][name] = {"done": []}
    return save_json_file(path, data)


def mark_done(path: str, name: str, day: datetime.date | None = None) -> int | None:
    """Mark a habit done for ``day`` (today by default).

    Returns the new streak, or None when the habit does not exist.
    """
    day = day or datetime.date.today()
    data = _load(path)
    name = (name or "").strip().lower()
    habit = data["habits"].get(name)
    if habit is None:
        return None
    done = habit.get("done")
    if not isinstance(done, list):
        done = []
        habit["done"] = done
    key = day.isoformat()
    if key not in done:
        done.append(key)
        done.sort()
    save_json_file(path, data)
    return streak(path, name, day)


def streak(path: str, name: str, today: datetime.date | None = None) -> int:
    """Consecutive days ending today (or yesterday when today is missed).

    A habit done yesterday but not yet today still counts its streak.
    """
    today = today or datetime.date.today()
    data = _load(path)
    habit = data["habits"].get((name or "").strip().lower())
    if habit is None:
        return 0
    done = set(habit.get("done") or [])
    count = 0
    day = today
    if day.isoformat() not in done:
        day = day - datetime.timedelta(days=1)
    while day.isoformat() in done:
        count += 1
        day = day - datetime.timedelta(days=1)
    return count


def done_on(path: str, day: datetime.date | None = None) -> list[str]:
    """Habits done on ``day`` (today by default)."""
    day = day or datetime.date.today()
    key = day.isoformat()
    data = _load(path)
    return [
        name
        for name, habit in data["habits"].items()
        if isinstance(habit, dict) and key in (habit.get("done") or [])
    ]


def streaks_all(path: str, today: datetime.date | None = None) -> dict[str, int]:
    """Current streak of every habit."""
    today = today or datetime.date.today()
    return {name: streak(path, name, today) for name in list_habits(path)}
