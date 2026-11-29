"""Recurring alarms + snooze (v3.4.0).

"roz subah 7 baje alarm" creates a daily recurring alarm in a
local-only ``alarms.json`` (gitignored, never pushed). It fires
through the same alarm path as the one-off "set alarm" (threading
Timer + spoken alert on the laptop, notification + voice on the
phone) and then reschedules itself for tomorrow. "mere alarm dikhao"
lists them; "alarm band karo" cancels. "5 minute baad phir yaad
dilana" snoozes the reminder or alarm that just fired.

Each stored alarm is {"time": "07:00", "label": "", "last_fired":
"2026-11-30"}. ``due_alarms`` only fires an alarm once per day.
"""

from __future__ import annotations

import datetime

from .features import load_json_file, save_json_file

ALARMS_FILE = "alarms.json"


def _load(path: str) -> list:
    data = load_json_file(path)
    return data if isinstance(data, list) else []


def _save(path: str, alarms: list) -> bool:
    return save_json_file(path, alarms)


def add_daily_alarm(path: str, hour: int, minute: int, label: str = "") -> dict | None:
    """Add (or replace) a daily alarm at HH:MM. Returns the entry."""
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        return None
    alarms = _load(path)
    time_label = f"{hour:02d}:{minute:02d}"
    alarms = [a for a in alarms if a.get("time") != time_label]
    entry = {"time": time_label, "label": (label or "").strip(), "last_fired": ""}
    alarms.append(entry)
    alarms.sort(key=lambda a: a.get("time", ""))
    return entry if _save(path, alarms) else None


def cancel_alarm(path: str, hour: int, minute: int) -> bool:
    """Cancel the daily alarm at HH:MM. False when there was none."""
    time_label = f"{hour:02d}:{minute:02d}"
    alarms = _load(path)
    kept = [a for a in alarms if a.get("time") != time_label]
    if len(kept) == len(alarms):
        return False
    return _save(path, kept)


def list_alarms(path: str) -> list[dict]:
    """All daily alarms, sorted by time."""
    alarms = _load(path)
    return sorted(alarms, key=lambda a: a.get("time", ""))


def due_alarms(alarms: list, now: datetime.datetime | None = None) -> list[dict]:
    """Alarms whose HH:MM is now and that have not fired today."""
    now = now or datetime.datetime.now()
    today = now.strftime("%Y-%m-%d")
    current = now.strftime("%H:%M")
    due = []
    for alarm in alarms:
        if not isinstance(alarm, dict):
            continue
        if alarm.get("time") != current:
            continue
        if alarm.get("last_fired") == today:
            continue
        due.append(alarm)
    return due


def mark_fired(alarms: list, alarm: dict, today: str | None = None) -> None:
    """Record that ``alarm`` fired today (in-place)."""
    today = today or datetime.date.today().isoformat()
    alarm["last_fired"] = today


def next_alarm_time(hour: int, minute: int,
                    now: datetime.datetime | None = None) -> datetime.datetime:
    """Next occurrence of HH:MM (today, or tomorrow when it passed)."""
    now = now or datetime.datetime.now()
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += datetime.timedelta(days=1)
    return target
