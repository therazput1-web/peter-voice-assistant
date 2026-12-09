"""Habit tracker (v3.4.0).

"aaj exercise ho gaya" / "habit exercise add karo" tracks habits in
a local-only ``habits.json`` (gitignored, never pushed). Each habit
keeps the set of dates it was done, so Peter can report streaks:
"meri streak dikhao" speaks the current streak of every habit.

File shape: {"habits": {"exercise": {"done": ["2026-11-30", ...]}}}.
"""

from __future__ import annotations

import datetime
import json
import os

from .features import load_json_file, save_json_file

HABITS_FILE = "habits.json"

#: Leading articles dropped from habit names (PETER 6.0 Phase 8):
#: "add a habit reading" used to store "a reading" and answer
#: "Habit added: a reading." — the article is part of the command
#: phrasing, not the habit's name. English a/an/the plus Hinglish/
#: Hindi "ek"/"एक" (the same "a" in "ek yoga add karo"). Only a
#: leading run is dropped, so "read a book" keeps its inner "a"
#: and "anxiety" (one word) is untouched.
_LEADING_ARTICLES = frozenset({"a", "an", "the", "ek", "एक"})


def normalize_habit_name(name: str | None) -> str:
    """Habit name as stored and displayed: lowercased, stripped,
    with any leading article(s) dropped.

    The one place the rule lives: the capture parsers in
    ``peter/skills.py`` and the storage functions below all use it,
    so the stored name and every reply naming it always agree.
    """
    words = (name or "").strip().lower().split()
    while words and words[0] in _LEADING_ARTICLES:
        words.pop(0)
    return " ".join(words)


def _use_store(store, path: str) -> bool:
    """True when the store holds this domain (Phase 2, A2.11)."""
    if store is None:
        return False
    from .store import table_has_rows

    return table_has_rows(store, "habits") or not os.path.exists(path)


def _store_habits(store) -> dict:
    """Habits from the store: {name: {"done": [...]}}.

    The done-dates live in the ``data`` JSON column; ``streak`` /
    ``last_done`` columns are kept in sync on write.
    """
    rows = store.conn.execute(
        "SELECT name, data FROM habits ORDER BY id"
    ).fetchall()
    habits: dict[str, dict] = {}
    for row in rows:
        try:
            data = json.loads(row["data"] or "{}")
        except ValueError:
            data = {}
        habits[row["name"]] = {"done": data.get("done") or []}
    return habits


def _store_save(store, name: str, done: list[str],
                today: datetime.date | None = None) -> None:
    """Upsert one habit's done-dates, keeping streak columns in sync."""
    streak_value = _streak_from_done(
        set(done), today or datetime.date.today())
    last_done = max(done) if done else None
    store.conn.execute(
        "INSERT INTO habits(name, streak, last_done, data) "
        "VALUES (?, ?, ?, ?) ON CONFLICT(name) DO UPDATE SET "
        "streak = excluded.streak, last_done = excluded.last_done, "
        "data = excluded.data",
        (name, streak_value, last_done, json.dumps({"done": sorted(done)})),
    )
    store.conn.commit()


def _streak_from_done(done: set, today: datetime.date) -> int:
    count = 0
    day = today
    if day.isoformat() not in done:
        day = day - datetime.timedelta(days=1)
    while day.isoformat() in done:
        count += 1
        day = day - datetime.timedelta(days=1)
    return count


def _load(path: str) -> dict:
    data = load_json_file(path)
    if not isinstance(data, dict):
        return {"habits": {}}
    habits = data.get("habits")
    if not isinstance(habits, dict):
        data["habits"] = {}
    return data


def list_habits(path: str, store=None) -> list[str]:
    """Habit names, in the order they were added."""
    if _use_store(store, path):
        return list(_store_habits(store).keys())
    return list(_load(path).get("habits", {}).keys())


def add_habit(path: str, name: str, store=None) -> bool:
    """Add a habit. False when the name is empty or already exists."""
    name = normalize_habit_name(name)
    if not name:
        return False
    if _use_store(store, path):
        if name in _store_habits(store):
            return False
        _store_save(store, name, [], today=datetime.date.today())
        # Mirror: the JSON file is what the user reads and sync exports.
        data = _load(path)
        data["habits"][name] = {"done": []}
        save_json_file(path, data)
        return True
    data = _load(path)
    if name in data["habits"]:
        return False
    data["habits"][name] = {"done": []}
    return save_json_file(path, data)


def mark_done(path: str, name: str, day: datetime.date | None = None,
              store=None) -> int | None:
    """Mark a habit done for ``day`` (today by default).

    Returns the new streak, or None when the habit does not exist.
    """
    day = day or datetime.date.today()
    name = normalize_habit_name(name)
    if _use_store(store, path):
        habits = _store_habits(store)
        habit = habits.get(name)
        if habit is None:
            return None
        done = habit.get("done") or []
        key = day.isoformat()
        if key not in done:
            done.append(key)
            done.sort()
        _store_save(store, name, done, today=day)
        # Mirror: the JSON file is what the user reads and sync exports.
        data = _load(path)
        data["habits"].setdefault(name, {"done": []})["done"] = sorted(done)
        save_json_file(path, data)
        return _streak_from_done(set(done), day)
    data = _load(path)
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


def streak(path: str, name: str, today: datetime.date | None = None,
           store=None) -> int:
    """Consecutive days ending today (or yesterday when today is missed).

    A habit done yesterday but not yet today still counts its streak.
    """
    today = today or datetime.date.today()
    if _use_store(store, path):
        habit = _store_habits(store).get(normalize_habit_name(name))
        if habit is None:
            return 0
        return _streak_from_done(set(habit.get("done") or []), today)
    data = _load(path)
    habit = data["habits"].get(normalize_habit_name(name))
    if habit is None:
        return 0
    done = set(habit.get("done") or [])
    return _streak_from_done(done, today)


def done_on(path: str, day: datetime.date | None = None, store=None) -> list[str]:
    """Habits done on ``day`` (today by default)."""
    day = day or datetime.date.today()
    key = day.isoformat()
    if _use_store(store, path):
        return [
            name
            for name, habit in _store_habits(store).items()
            if key in (habit.get("done") or [])
        ]
    data = _load(path)
    return [
        name
        for name, habit in data["habits"].items()
        if isinstance(habit, dict) and key in (habit.get("done") or [])
    ]


def streaks_all(path: str, today: datetime.date | None = None,
                store=None) -> dict[str, int]:
    """Current streak of every habit."""
    today = today or datetime.date.today()
    return {name: streak(path, name, today, store=store)
            for name in list_habits(path, store=store)}
