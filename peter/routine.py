"""Routine learning v1 + data inventory (v3.6.0, A9).

No machine learning, no model: routine learning here is *counting*.
Peter already logs every command to ``history.json``; this module
counts which commands the user runs, per hour-of-day and day-of-week,
and returns the top patterns ("You usually ask for the weather at
7 am on weekdays"). The patterns live in a local-only file
(``routine_patterns.json``) and only exist when the user opts in —
learning is OFF until he says "learn my routine".

Privacy rules (enforced here, not just documented):
- History only. Never SMS bodies, message content, or anything the
  user did not ask Peter to do.
- The user can see the patterns ("what have you learned about my
  routine?") and delete them ("forget my routine").
- The wipe ("delete everything you know about me") deletes local
  data files only — never code, never the repo.
"""

from __future__ import annotations

import collections
import datetime
import json
import os

ROUTINE_PATTERNS_FILE = "routine_patterns.json"
ROUTINE_LEARNING_FILE = "routine_learning.json"

#: Local-only data files Peter keeps, and what each one holds — the
#: answer to "what data do you keep about me?". Files that do not
#: exist yet are listed as "not created yet", never invented.
DATA_INVENTORY = [
    ("memory.json", "facts you taught Peter ('remember that ...')"),
    ("history.json", "your recent commands, with the time"),
    ("notes.txt", "notes you asked Peter to take"),
    ("schedules.json", "your daily reminders"),
    ("alarms.json", "your daily recurring alarms"),
    ("expenses.json", "expenses you recorded by voice"),
    ("habits.json", "habits you track, with streaks"),
    ("deadlines.json", "assignment deadlines and your exam date"),
    ("timetable.json", "your college timetable (you fill it in)"),
    ("routine_patterns.json", "routine patterns Peter learned (opt-in only)"),
    ("contacts.json", "contacts you saved for 'call mom'"),
    ("payees.json", "UPI payees you saved (names + UPI IDs)"),
    ("study.json", "completed Pomodoro sessions per day"),
    ("emergency_contact.json", "your SOS contact (name + number)"),
    ("my_train.json", "your saved train PNR / train number"),
    ("voiceprint.json", "your voice embedding (numbers only, no audio)"),
    ("peter-sync.json", "the sync file you move between devices"),
]

#: Data files the wipe deletes. Code, config examples and the repo
#: itself are never touched. ``notes.txt`` and ``timetable.json``
#: are deliberately NOT here: they are documents the user wrote himself
#: (notes he dictated, classes he typed in) — the wipe deletes what
#: Peter *learned or recorded about him*, not his own documents.
WIPE_FILES = [
    "memory.json",
    "history.json",
    "schedules.json",
    "alarms.json",
    "expenses.json",
    "habits.json",
    "deadlines.json",
    "routine_patterns.json",
    "routine_learning.json",
    "contacts.json",
    "payees.json",
    "study.json",
    "emergency_contact.json",
    "my_train.json",
    "voiceprint.json",
    "peter-sync.json",
]


def _parse_time(entry_time: str):
    """("2026-11-30 07:05") -> datetime, or None when unparseable."""
    try:
        return datetime.datetime.strptime(entry_time, "%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return None


def learn_routines(history: list, top_n: int = 3) -> list[dict]:
    """Top ``top_n`` (weekday, hour, command) patterns in ``history``.

    ``history`` is the list from ``history.json`` ({"time": ...,
    "command": ...}). Commands are grouped by their first two words
    ("weather in" / "kharcha 100" is noise — the *intent* is what
    repeats), counted per hour-of-day and day-of-week, and ranked by
    count. Returns [{"weekday": "Monday", "hour": 7, "command":
    "weather in", "count": 5}, ...]. Empty when there is no history.
    """
    counts: collections.Counter = collections.Counter()
    for entry in history or []:
        if not isinstance(entry, dict):
            continue
        when = _parse_time(entry.get("time", ""))
        command = (entry.get("command") or "").strip().lower()
        if when is None or not command:
            continue
        words = command.split()
        intent = " ".join(words[:2])
        counts[(when.strftime("%A"), when.hour, intent)] += 1
    patterns = [
        {
            "weekday": weekday,
            "hour": hour,
            "command": intent,
            "count": count,
        }
        for (weekday, hour, intent), count in counts.most_common(top_n)
    ]
    return patterns


def format_patterns(patterns: list[dict]) -> str:
    """One spoken line per pattern, e.g. "weather in — Mondays, 7 am (5 times)"."""
    if not patterns:
        return ""
    lines = []
    for pattern in patterns:
        hour = pattern["hour"]
        am_pm = "am" if hour < 12 else "pm"
        hour12 = hour % 12 or 12
        lines.append(
            f"{pattern['command']} — {pattern['weekday']}s, "
            f"{hour12} {am_pm} ({pattern['count']} times)"
        )
    return "; ".join(lines)


def load_patterns(path: str) -> list[dict]:
    """Patterns from ``path`` ([]) when missing or broken."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    return data if isinstance(data, list) else []


def save_patterns(path: str, patterns: list[dict]) -> bool:
    """Write patterns to ``path`` (0600 — local-only data)."""
    from .privacy import write_private_json

    return write_private_json(path, patterns)


def learning_opted_in(path: str) -> bool:
    """True when the user has said "learn my routine"."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return False
    return bool(isinstance(data, dict) and data.get("enabled"))


def set_learning_opt_in(path: str, enabled: bool) -> bool:
    """Record the opt-in choice (0600 — local-only data)."""
    from .privacy import write_private_json

    return write_private_json(path, {"enabled": bool(enabled)})


def data_inventory(project_root: str) -> list[dict]:
    """What Peter keeps: [{"file": ..., "holds": ..., "exists": bool}]."""
    out = []
    for name, holds in DATA_INVENTORY:
        out.append(
            {
                "file": name,
                "holds": holds,
                "exists": os.path.isfile(os.path.join(project_root, name)),
            }
        )
    return out


def wipe_data(project_root: str) -> list[str]:
    """Delete the local data files in :data:`WIPE_FILES`.

    Returns the names that were actually deleted. Never deletes code
    (only the listed data files, only inside ``project_root``).
    ``notes.txt`` and ``timetable.json`` survive: they are documents
    the user wrote himself, not things Peter learned about him.
    """
    deleted = []
    for name in WIPE_FILES:
        path = os.path.join(project_root, name)
        try:
            os.remove(path)
            deleted.append(name)
        except OSError:
            continue
    return deleted
