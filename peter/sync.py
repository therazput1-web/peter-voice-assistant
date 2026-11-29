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

SYNC_APP = "peter-sync"
SYNC_VERSION = 1
DEFAULT_SYNC_FILE = "peter-sync.json"


def _now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def _load(path: str, default):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, type(default)) else default
    except (OSError, ValueError):
        return default


def _save(path: str, data) -> bool:
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        return True
    except OSError:
        return False


def build_sync_data(memory: dict, schedules: list, reminders: list | None = None) -> dict:
    """Assemble a sync payload from local data (timestamps = export time)."""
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
    }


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


def export_sync_file(project_root: str, memory_path: str, schedules_path: str,
                     reminders_path: str | None, out_path: str) -> str | None:
    """Write a sync file from the local files. Returns the path or None."""
    memory = _load(memory_path, {})
    schedules = _load(schedules_path, [])
    reminders = []
    if reminders_path and os.path.exists(reminders_path):
        try:
            with open(reminders_path, encoding="utf-8") as f:
                reminders = [line.strip() for line in f if line.strip()]
        except OSError:
            reminders = []
    payload = build_sync_data(memory, schedules, reminders)
    if _save(out_path, payload):
        return out_path
    return None


def import_sync_file(memory_path: str, schedules_path: str,
                     reminders_path: str | None, in_path: str) -> dict | None:
    """Merge a sync file into the local files. Returns counts or None."""
    try:
        with open(in_path, encoding="utf-8") as f:
            incoming = json.load(f)
    except (OSError, ValueError):
        return None
    memory = _load(memory_path, {})
    schedules = _load(schedules_path, [])
    memory, schedules, new_reminders, counts = merge_sync_data(
        memory, schedules, incoming
    )
    if not _save(memory_path, memory) or not _save(schedules_path, schedules):
        return None
    if reminders_path and new_reminders:
        try:
            with open(reminders_path, "a", encoding="utf-8") as f:
                for line in new_reminders:
                    f.write(line + "\n")
        except OSError:
            pass
    return counts
