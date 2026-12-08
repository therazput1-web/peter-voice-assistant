"""Privacy dashboard data (Phase 1, S5.3 / 1E.5).

What Peter keeps about the user, all on this device: every store,
its location, and how many records it holds — so the user can see it
in one place and wipe it from one place. No record contents are
returned (counts only); nothing here leaves the device.
"""

from __future__ import annotations

import os
import sqlite3

from .features import load_json_file
from .store import PeterStore

#: Local state files counted by the privacy dashboard.
STATE_FILES = (
    "memory.json", "history.json", "schedules.json", "expenses.json",
    "deadlines.json", "contacts.json", "study.json", "habits.json",
    "alarms.json", "timetable.json", "payees.json",
    "routine_patterns.json", "my_train.json", "emergency_contact.json",
)


def privacy_summary(project_root: str, store: PeterStore | None = None) -> dict:
    """Counts of everything Peter keeps, by store (never the contents)."""
    files: dict[str, int] = {}
    for filename in STATE_FILES:
        path = os.path.join(project_root, filename)
        if not os.path.isfile(path):
            continue
        data = load_json_file(path)
        if isinstance(data, dict):
            files[filename] = len(data)
        elif isinstance(data, list):
            files[filename] = len(data)
        else:
            files[filename] = 1
    summary: dict = {
        "location": project_root,
        "files": files,
        "database": None,
    }
    if store is not None:
        db_counts = {}
        for table in ("memories", "expenses", "deadlines", "habits",
                      "alarms", "schedules", "contacts", "audit_log", "jobs"):
            try:
                db_counts[table] = store.conn.execute(
                    f"SELECT COUNT(*) FROM {table}").fetchone()[0]  # nosec B608 -- table is a fixed literal in this function, never user input
            except (sqlite3.Error, AttributeError, TypeError, ValueError):
                db_counts[table] = None
        summary["database"] = {"path": store.db_path, "tables": db_counts}
    return summary
