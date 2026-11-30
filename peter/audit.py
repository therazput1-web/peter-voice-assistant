"""Audit-log undo (Phase 1, S5.1 / 1E.1).

Every consequential action is audit-logged (``peter.db`` audit_log).
Undo is implemented where it is safe: removing the most recent
expense added through a tool call. The audit entry is marked undone
so an undo can never run twice on the same entry.
"""

from __future__ import annotations

import os

from .expenses import EXPENSES_FILE, _load
from .features import save_json_file
from .store import PeterStore


def undo_last_expense(project_root: str, store: PeterStore) -> dict | None:
    """Undo the latest audited ``add_expense`` tool call, if any.

    Returns the removed expense entry, or None when there is nothing
    to undo. The matching audit row is marked undone.
    """
    entries = store.audit_list(limit=200)
    target = None
    for entry in entries:
        if entry["action"] == "tool_call.execute" and entry["target"] == "add_expense" \
                and not entry["undone"]:
            target = entry
            break
    if target is None:
        return None
    path = os.path.join(project_root, EXPENSES_FILE)
    expenses = _load(path)
    if not expenses:
        return None
    removed = expenses.pop()
    if not save_json_file(path, expenses):
        return None
    store.conn.execute(
        "UPDATE audit_log SET undone = 1 WHERE id = ?", (target["id"],))
    store.conn.commit()
    return removed
