"""Audit-log undo (Phase 1, S5.1 / 1E.1; PETER 4.1 P2 item 50).

Every consequential action is audit-logged (``peter.db`` audit_log).
Undo is implemented where a correct inverse exists and is tested:

* expenses — :func:`undo_last_expense` (the original undo): remove
  the most recent audited ``add_expense`` and mark its audit row
  undone, so an undo can never run twice on the same entry.
* reminders — :func:`undo_last_reminder`: delete the reminder row
  added by an audited ``reminder.add`` entry, plus the durable
  scheduler job (``reminder:<id>``) created for it, and mark the
  audit row undone. Only a reminder that has NOT fired yet can be
  undone — once it fired, the user was already reminded, and no
  delete can take that back.
* :func:`undo_last` — the general entry point: undoes the single
  most recent audited action when it has a safe inverse, and
  otherwise says so honestly instead of silently undoing some older
  action. Undo is strictly last-in-first-out: skipping the latest
  action to undo an older one would surprise the user.

What CANNOT be undone, and why (these are design limits, not bugs):

* Memory edits (``memory.edit``) — the previous text is not
  recorded anywhere, so there is nothing to restore. Recording it
  would mean the audit log kept a copy of every superseded memory,
  which the edit paths do not do. Until an edit path records the
  old value, an edit is one-way.
* Memory deletes — same reason: the deleted row is gone, and no
  snapshot of it is kept.
* File writes — no backup of the previous file content is kept, so
  a write cannot be rolled back.
* Sent messages, SMS, calls, payments — the effect already left
  the machine; nothing local can recall it.
* Tool calls that already ran (timers set, alarms set, workflows
  executed) — their external effects have no inverse recorded in
  the audit entry (the entry stores the arguments, not a snapshot
  of the world before the call).
* The ``delete everything`` wipe — by design irreversible (see the
  P9 safety hole: it does not even delete ``peter.db``).

:func:`undo_last` reports these cases with ``ok=False`` and a
human-readable ``reason`` instead of pretending success.
"""

from __future__ import annotations

import os

from .expenses import EXPENSES_FILE, _load
from .features import save_json_file
from .store import PeterStore

#: Audit actions with a safe, tested inverse. Anything not listed
#: here is NOT undoable — :func:`undo_last` says so honestly.
UNDOABLE_ACTIONS = ("add_expense", "reminder.add")

#: Why a known action cannot be undone. Actions not listed here get
#: the generic reason in :func:`undo_last`.
NON_UNDOABLE_REASONS = {
    "memory.edit": (
        "a memory edit cannot be undone: the previous text is not "
        "recorded anywhere, so there is nothing to restore"
    ),
    "memory.delete": (
        "a memory delete cannot be undone: the deleted row is gone "
        "and no snapshot of it is kept"
    ),
    "file.write": (
        "a file write cannot be undone: no backup of the previous "
        "file content is kept"
    ),
    "sms.send": (
        "a sent SMS cannot be undone: it has already left the machine"
    ),
    "call.place": (
        "a placed call cannot be undone: it has already happened"
    ),
    "payment.send": (
        "a payment cannot be undone: money has already moved"
    ),
    "wipe_data": (
        "the delete-everything wipe is irreversible by design"
    ),
}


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


def undo_last_reminder(store: PeterStore) -> dict | None:
    """Undo the latest audited ``reminder.add``, if any.

    Returns the removed reminder row, or None when there is nothing
    to undo. A reminder that already fired (``done = 1``) is NOT
    undone — the user was already reminded — and a reminder whose
    row is already gone is not undone either. The matching audit
    row is marked undone, and the durable scheduler job
    (``reminder:<id>``) is deleted so the reminder can never fire.
    """
    entries = store.audit_list(limit=200)
    target = None
    for entry in entries:
        if entry["action"] == "reminder.add" and not entry["undone"]:
            target = entry
            break
    if target is None:
        return None
    try:
        reminder_id = int(target["target"])
    except (TypeError, ValueError):
        return None
    reminder = store.get_reminder(reminder_id)
    if reminder is None:
        return None
    if reminder.get("done"):
        # Already fired: the reminder already happened, so deleting
        # the row now would not undo anything the user experienced.
        return None
    if not store.delete_reminder(reminder_id):
        return None
    store.conn.execute(
        "DELETE FROM jobs WHERE name = ?", (f"reminder:{reminder_id}",))
    store.conn.execute(
        "UPDATE audit_log SET undone = 1 WHERE id = ?", (target["id"],))
    store.conn.commit()
    return reminder


def undo_last(store: PeterStore, project_root: str | None = None) -> dict:
    """Undo the single most recent audited action, when it is safe.

    Returns ``{"ok", "action", "undone", "reason"}``:

    * ``ok=True`` — the action was undone; ``undone`` holds what was
      removed (expense dict / reminder dict), ``reason`` is None.
    * ``ok=False`` — nothing was undone; ``action`` names the latest
      audited action (or None when the log is empty) and ``reason``
      explains why in plain language. No older action is touched:
      undo is last-in-first-out, and silently undoing an older
      action while the latest one stands would be a surprise.

    ``project_root`` is only needed for the expense undo (the
    expenses JSON file lives there); reminder undo needs the store
    alone.
    """
    entries = store.audit_list(limit=200)
    latest = None
    for entry in entries:
        if not entry["undone"]:
            latest = entry
            break
    if latest is None:
        return {"ok": False, "action": None, "undone": None,
                "reason": "nothing to undo — the audit log has no "
                          "action that has not already been undone"}
    action = latest["action"]
    target = latest["target"]
    if action == "tool_call.execute" and target == "add_expense":
        if not project_root:
            return {"ok": False, "action": action, "undone": None,
                    "reason": "the latest expense could not be undone "
                              "without the project root (the expenses "
                              "file lives there)"}
        removed = undo_last_expense(project_root, store)
        if removed is None:
            return {"ok": False, "action": action, "undone": None,
                    "reason": "the latest expense could not be undone "
                              "(the expenses file is empty or could not "
                              "be written)"}
        return {"ok": True, "action": action, "undone": removed,
                "reason": None}
    if action == "reminder.add":
        removed = undo_last_reminder(store)
        if removed is None:
            return {"ok": False, "action": action, "undone": None,
                    "reason": "the latest reminder could not be undone "
                              "(it already fired, or its row is already "
                              "gone)"}
        return {"ok": True, "action": action, "undone": removed,
                "reason": None}
    reason = NON_UNDOABLE_REASONS.get(action)
    if reason is None:
        reason = (
            f"the latest action ({action!r}"
            + (f" on {target!r}" if target else "")
            + ") cannot be undone: no safe inverse exists for it — "
              "its effect already left the machine, or the state "
              "before it was not recorded"
        )
    return {"ok": False, "action": action, "undone": None,
            "reason": reason}
