"""Laptop <-> phone sync for taught memory and reminders.

Nothing is uploaded anywhere. ``export_sync_data`` writes one local
JSON file; the user moves it to the other device himself (USB cable,
or sending the file to himself) and runs ``sync import`` there.
``merge_sync_data`` combines the incoming data with what is already
on the device — newest entry wins per memory key, reminders merge by
(time, task).

Sync file format (``peter-sync.json`` by default)::

    {
      "app": "peter-sync", "version": 1, "exported_at": "2026-11-29T22:00:00",
      "memory": {"my favourite colour": {"value": "blue", "updated_at": "..."}},
      "schedules": [{"time": "07:00", "task": "study", "last_fired": ""}],
      "reminders": ["2026-11-30 07:00 — call mom"]
    }

``memory.json`` itself stays gitignored and is never pushed; only this
explicitly exported file ever leaves the device, and only because the
user moves it himself.
"""

from __future__ import annotations

import datetime
import json
import os
from typing import Any, TypeVar

SYNC_APP = "peter-sync"
SYNC_VERSION = 1
DEFAULT_SYNC_FILE = "peter-sync.json"

_T = TypeVar("_T")


def _now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def _load(path: str, default: _T) -> _T:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, type(default)) else default
    except (OSError, ValueError):
        return default


def _save(path: str, data) -> bool:
    """Write the sync file (local-only: mode 0600, v3.6.0 A13)."""
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return True
    except OSError:
        return False


def build_sync_data(memory: dict, schedules: list, reminders: list | None = None,
                    expenses: list | None = None, deadlines: list | None = None,
                    habits: dict | None = None, alarms: list | None = None) -> dict:
    """Assemble a sync payload from local data (timestamps = export time).

    v3.3.0: ``expenses`` and ``deadlines`` ride along too (local-only
    lists, merged by content on import). Old sync files without those
    keys still import fine. v3.4.0: ``habits`` and ``alarms`` ride
    along the same way.
    """
    stamped = {
        key: {"value": value, "updated_at": _now_iso()}
        for key, value in (memory or {}).items()
    }
    return {
        "app": SYNC_APP,
        "version": SYNC_VERSION,
        "exported_at": _now_iso(),
        "memory": stamped,
        "schedules": list(schedules or []),
        "reminders": list(reminders or []),
        "expenses": list(expenses or []),
        "deadlines": list(deadlines or []),
        "habits": dict(habits or {}),
        "alarms": list(alarms or []),
    }


def merge_expense_lists(local: list, incoming: list) -> tuple[list, int]:
    """Merge expense entries, deduping by (date, time, amount, note)."""
    merged = list(local or [])
    seen = {
        (str(e.get("date")), str(e.get("time")), str(e.get("amount")), str(e.get("note")))
        for e in merged
        if isinstance(e, dict)
    }
    added = 0
    for entry in incoming or []:
        if not isinstance(entry, dict):
            continue
        key = (
            str(entry.get("date")), str(entry.get("time")),
            str(entry.get("amount")), str(entry.get("note")),
        )
        if key not in seen:
            seen.add(key)
            merged.append(entry)
            added += 1
    return merged, added


def merge_deadline_lists(local: list, incoming: list) -> tuple[list, int]:
    """Merge deadline entries, deduping by (subject, date, kind)."""
    merged = list(local or [])
    seen = {
        (str(e.get("subject")), str(e.get("date")), str(e.get("kind")))
        for e in merged
        if isinstance(e, dict)
    }
    added = 0
    for entry in incoming or []:
        if not isinstance(entry, dict):
            continue
        key = (str(entry.get("subject")), str(entry.get("date")), str(entry.get("kind")))
        if key not in seen:
            seen.add(key)
            merged.append(entry)
            added += 1
    return merged, added


def merge_sync_data(local_memory: dict, local_schedules: list, incoming: dict):
    """Merge an imported payload into local data.

    Returns ``(memory, schedules, reminders, counts)`` where ``counts``
    is ``{"memory": n, "schedules": n, "reminders": n}`` of entries that
    were added or updated. Newest ``updated_at`` wins per memory key;
    schedules merge by (time, task); reminder lines merge by exact text.
    """
    counts = {"memory": 0, "schedules": 0, "reminders": 0}
    if not isinstance(incoming, dict) or incoming.get("app") != SYNC_APP:
        return local_memory, local_schedules, [], counts

    memory = dict(local_memory or {})
    # Local entries have no timestamps; treat them as older than any
    # stamped incoming entry, but keep them when the key is absent.
    local_stamps = {key: "" for key in memory}
    for key, entry in (incoming.get("memory") or {}).items():
        if not isinstance(entry, dict) or "value" not in entry:
            continue
        incoming_stamp = str(entry.get("updated_at") or "")
        if key not in memory or incoming_stamp >= local_stamps.get(key, ""):
            if key not in memory or memory.get(key) != entry["value"]:
                counts["memory"] += 1
            memory[key] = entry["value"]

    schedules = list(local_schedules or [])
    seen = {(entry.get("time"), entry.get("task")) for entry in schedules if isinstance(entry, dict)}
    for entry in incoming.get("schedules") or []:
        if not isinstance(entry, dict):
            continue
        key = (entry.get("time"), entry.get("task"))
        if key not in seen:
            seen.add(key)
            schedules.append(entry)
            counts["schedules"] += 1

    reminders = []
    for line in incoming.get("reminders") or []:
        if isinstance(line, str) and line not in reminders:
            reminders.append(line)
            counts["reminders"] += 1
    return memory, schedules, reminders, counts


def merge_habit_data(local: dict, incoming: dict) -> tuple[dict, int]:
    """Merge habit dicts: union of done dates per habit. Returns (merged, added)."""
    merged = dict(local or {})
    added = 0
    for name, habit in (incoming or {}).items():
        if not isinstance(habit, dict):
            continue
        existing = merged.get(name)
        if existing is None:
            merged[name] = {"done": list(habit.get("done") or [])}
            added += 1
            continue
        done = set(existing.get("done") or [])
        for day in habit.get("done") or []:
            if day not in done:
                done.add(day)
                added += 1
        existing["done"] = sorted(done)
    return merged, added


def merge_alarm_lists(local: list, incoming: list) -> tuple[list, int]:
    """Merge daily alarms, deduping by time. Returns (merged, added)."""
    merged = list(local or [])
    seen = {str(e.get("time")) for e in merged if isinstance(e, dict)}
    added = 0
    for entry in incoming or []:
        if not isinstance(entry, dict):
            continue
        key = str(entry.get("time"))
        if key not in seen:
            seen.add(key)
            merged.append(entry)
            added += 1
    return merged, added


def export_sync_file(project_root: str, memory_path: str, schedules_path: str,
                     reminders_path: str | None, out_path: str,
                     expenses_path: str | None = None,
                     deadlines_path: str | None = None,
                     habits_path: str | None = None,
                     alarms_path: str | None = None) -> str | None:
    """Write a sync file from the local files. Returns the path or None."""
    memory: dict[str, Any] = _load(memory_path, {})
    schedules: list[Any] = _load(schedules_path, [])
    reminders = []
    if reminders_path and os.path.exists(reminders_path):
        try:
            with open(reminders_path, encoding="utf-8") as f:
                reminders = [line.strip() for line in f if line.strip()]
        except OSError:
            reminders = []
    expenses: list[Any] = _load(expenses_path, []) if expenses_path else []
    deadlines: list[Any] = _load(deadlines_path, []) if deadlines_path else []
    habits_raw: dict[str, Any] = _load(habits_path, {}) if habits_path else {}
    habits = habits_raw.get("habits", {}) if isinstance(habits_raw, dict) else {}
    alarms: list[Any] = _load(alarms_path, []) if alarms_path else []
    payload = build_sync_data(
        memory, schedules, reminders, expenses, deadlines, habits, alarms
    )
    if _save(out_path, payload):
        return out_path
    return None


def import_sync_file(memory_path: str, schedules_path: str,
                     reminders_path: str | None, in_path: str,
                     expenses_path: str | None = None,
                     deadlines_path: str | None = None,
                     habits_path: str | None = None,
                     alarms_path: str | None = None) -> dict | None:
    """Merge a sync file into the local files. Returns counts or None.

    Counts gains "expenses" and "deadlines" keys (v3.3.0) and
    "habits" and "alarms" keys (v3.4.0); old sync files without those
    lists still import fine.
    """
    try:
        with open(in_path, encoding="utf-8") as f:
            incoming = json.load(f)
    except (OSError, ValueError):
        return None
    memory: dict[str, Any] = _load(memory_path, {})
    schedules: list[Any] = _load(schedules_path, [])
    memory, schedules, new_reminders, counts = merge_sync_data(
        memory, schedules, incoming
    )
    if not _save(memory_path, memory) or not _save(schedules_path, schedules):
        return None
    if expenses_path is not None:
        local_expenses: list[Any] = _load(expenses_path, [])
        merged, added = merge_expense_lists(
            local_expenses, incoming.get("expenses") or []
        )
        counts["expenses"] = added
        _save(expenses_path, merged)
    if deadlines_path is not None:
        local_deadlines: list[Any] = _load(deadlines_path, [])
        merged, added = merge_deadline_lists(
            local_deadlines, incoming.get("deadlines") or []
        )
        counts["deadlines"] = added
        _save(deadlines_path, merged)
    if habits_path is not None:
        local_raw: dict[str, Any] = _load(habits_path, {})
        local_habits = (
            local_raw.get("habits", {}) if isinstance(local_raw, dict) else {}
        )
        incoming_habits: dict[str, Any] = incoming.get("habits") or {}
        if isinstance(incoming_habits, dict) and "habits" in incoming_habits:
            incoming_habits = incoming_habits.get("habits") or {}
        habits_merged, added = merge_habit_data(local_habits, incoming_habits)
        counts["habits"] = added
        _save(habits_path, {"habits": habits_merged})
    if alarms_path is not None:
        local_alarms: list[Any] = _load(alarms_path, [])
        merged, added = merge_alarm_lists(
            local_alarms, incoming.get("alarms") or []
        )
        counts["alarms"] = added
        _save(alarms_path, merged)
    if reminders_path and new_reminders:
        try:
            with open(reminders_path, "a", encoding="utf-8") as f:
                for line in new_reminders:
                    f.write(line + "\n")
        except OSError:
            pass
    return counts
