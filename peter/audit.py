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
import sqlite3

from .expenses import EXPENSES_FILE, _load
from .features import save_json_file
from .privacy import scrub_log_text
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


# ----------------------------------------------------------------------
# Security audit trail (PETER 5.0 Section 10, item 10.25)
# ----------------------------------------------------------------------
# The hash-chained ``audit_log`` in ``peter.db`` (see
# ``PeterStore.audit`` / ``verify_audit_chain``) existed before this
# section, but the trail was incomplete: only some security-relevant
# events were recorded, and the one place that logged tool arguments
# (``Assistant._execute_tool_call``) logged them raw. This section
# is the single place security events are recorded from:
#
# * :func:`audit_event` — the scrubbed append every security event
#   goes through. The detail is passed through
#   ``scrub_log_text`` first, so a secret that reaches an audit
#   detail (an API key in a tool argument, a PIN in a message) is
#   redacted before it is stored. Never log a secret, a PIN or a
#   raw credential here — the helpers below are built so callers
#   cannot do it by accident (outcomes and names only, values
#   redacted).
# * PIN attempts (:func:`record_pin_attempt`), confirmation
#   decisions (:func:`record_confirmation`), tool executions
#   (:func:`record_tool_execution`, with sensitive argument values
#   redacted), key rotation (:func:`record_key_rotation` /
#   :func:`record_key_rotation_failed` — the nonce itself is NEVER
#   recorded), and the wipe (:func:`record_wipe`).
#
# Wipe ordering matters: the wipe DELETES ``peter.db``, so a wipe
# audit row written after the wipe would not exist. Callers must
# record the wipe BEFORE running it — the pre-wipe backup taken
# inside ``wipe_data_detailed`` snapshots the store (and the wipe
# row with it), so the record survives in the backup while the
# live store is gone as intended.
#
# Every helper is best-effort and never raises: a failed audit
# write must never break the action it records (the caller logs a
# warning instead). ``store=None`` is a silent no-op, so helpers
# are safe to call from paths that run without a store.

#: Argument keys whose VALUES are sensitive: the value is replaced
#: with "[redacted]" and the key is kept, so the audit row still
#: shows what kind of argument a call carried, never the secret
#: itself. A phone number, a message body, a recipient and any
#: credential-shaped value are all in here.
_SENSITIVE_ARG_KEYS = frozenset({
    "phone", "number", "recipient", "to", "message", "password",
    "otp", "pin", "secret", "token", "api_key", "apikey", "card",
    "cvv", "account", "key", "auth", "credential",
})

#: The security-relevant events the trail must cover: (action,
#: what it means). :func:`audit_coverage` checks the live log
#: against this list, so a gap is a failing test, not a feeling.
SECURITY_AUDIT_EVENTS: tuple[tuple[str, str], ...] = (
    ("pin.attempt", "a PIN unlock attempt (success / failure)"),
    ("tool_call.pin_refused", "a sensitive tool refused by the PIN gate"),
    ("tool_call.confirmed", "a proposed tool call the user confirmed"),
    ("tool_call.denied", "a proposed tool call the user declined"),
    ("tool_call.confirm_failed",
     "a proposal dropped without a valid yes (wrong code, expired, "
     "or another command)"),
    ("tool_call.grounding_refused",
     "a proposed call refused by the grounding check"),
    ("tool_call.execute", "a tool call that ran, args redacted"),
    ("key_rotation", "a device-key rotation that succeeded"),
    ("key_rotation.failed", "a device-key rotation that failed"),
    ("key_rotation.requested", "a device-key rotation that was requested"),
    ("wipe_data", "a confirmed delete-everything wipe"),
    ("emergency.stop", "emergency stop engaged"),
    ("emergency.resume", "emergency stop released"),
)

#: PIN-attempt outcomes :func:`record_pin_attempt` accepts.
PIN_ATTEMPT_OUTCOMES = ("success", "failure")

#: Confirmation decisions :func:`record_confirmation` accepts.
CONFIRMATION_DECISIONS = ("confirmed", "denied", "failed")


def audit_event(store: PeterStore | None, action: str, target: str = "",
                detail: str = "", actor: str = "user") -> int | None:
    """Append one scrubbed audit row; None when there is no store.

    The ``detail`` is scrubbed with :func:`scrub_log_text` before
    it is stored, so a secret that reaches a detail is redacted
    instead of persisted. Never raises: a failed write returns
    None (the caller logs a warning) instead of breaking the
    action being recorded.
    """
    if store is None:
        return None
    try:
        return store.audit(action, target,
                           scrub_log_text(detail or ""), actor=actor)
    except (OSError, sqlite3.Error):
        # Audit is a record, never a gate: a failed write returns
        # None (the caller logs a warning) instead of breaking the
        # action being recorded. Narrow on purpose — the suite
        # forbids `except Exception` in this module
        # (tests/test_wave6.py::test_new_phase1_modules_have_no_bare_except).
        return None


def redact_tool_args(args) -> str:
    """Tool arguments as an audit-safe string.

    Sensitive argument VALUES are replaced with "[redacted]"
    (the key stays, so the row still shows what the call carried)
    and the whole string is scrubbed for secrets. A non-dict is
    scrubbed as-is. The result never contains a PIN, a password,
    a token, a phone number used as a recipient, or a message body.
    """
    if isinstance(args, dict):
        parts = []
        for key, value in args.items():
            if str(key).lower() in _SENSITIVE_ARG_KEYS:
                parts.append(f"{key}=[redacted]")
            else:
                parts.append(f"{key}={value!r}")
        return scrub_log_text("{" + ", ".join(parts) + "}")
    return scrub_log_text(str(args))


def record_pin_attempt(store: PeterStore | None,
                       outcome: str) -> int | None:
    """Audit one PIN unlock attempt.

    ``outcome`` is "success" or "failure". Only the outcome is
    recorded — never the PIN, never the hash, never the attempt
    count. (There is no lockout after repeated failures yet; the
    audit trail is what makes repeated failures visible.)
    """
    if outcome not in PIN_ATTEMPT_OUTCOMES:
        raise ValueError(f"unknown PIN attempt outcome: {outcome!r}")
    return audit_event(store, "pin.attempt", target=outcome)


def record_confirmation(store: PeterStore | None, action: str,
                        decision: str) -> int | None:
    """Audit one confirmation decision for a proposed tool call.

    ``decision`` is "confirmed", "denied" (the user said no) or
    "failed" (wrong code, expired, or another command dropped the
    proposal — including a possible replay). The confirmed case
    writes the same ``tool_call.confirmed`` row the assistant has
    always written; denied / failed are the rows that were missing.
    """
    if decision not in CONFIRMATION_DECISIONS:
        raise ValueError(f"unknown confirmation decision: {decision!r}")
    if decision == "confirmed":
        return audit_event(store, "tool_call.confirmed", target=action)
    if decision == "denied":
        return audit_event(store, "tool_call.denied", target=action,
                           detail="user declined the proposal")
    return audit_event(
        store, "tool_call.confirm_failed", target=action,
        detail="proposal dropped without a valid yes (wrong code, "
               "expired, or another command)")


def record_tool_execution(store: PeterStore | None, action: str,
                          args=None) -> int | None:
    """Audit one tool call that ran, with sensitive args redacted."""
    return audit_event(store, "tool_call.execute", target=action,
                       detail=redact_tool_args(args if args is not None
                                               else {}))


def record_key_rotation(store: PeterStore | None, old_generation: int,
                        new_generation: int, old_key_file: str
                        ) -> int | None:
    """Audit a successful device-key rotation.

    Only generations and the old-key filename are recorded — never
    key material, never the nonce.
    """
    return audit_event(
        store, "key_rotation",
        target=f"generation {old_generation} -> {new_generation}",
        detail=f"previous key preserved as {old_key_file}")


def record_key_rotation_failed(store: PeterStore | None,
                               reason: str) -> int | None:
    """Audit a failed device-key rotation attempt.

    ``reason`` is a short cause ("invalid nonce", "expired") — the
    nonce itself must never be passed here.
    """
    return audit_event(store, "key_rotation.failed", detail=reason)


def record_key_rotation_requested(store: PeterStore | None,
                                  expires_in_seconds: int
                                  ) -> int | None:
    """Audit a key-rotation request (nonce issued, not recorded)."""
    return audit_event(
        store, "key_rotation.requested",
        detail=f"rotation nonce issued, valid for "
               f"{expires_in_seconds // 60} minutes")


def record_wipe(store: PeterStore | None) -> int | None:
    """Audit a confirmed delete-everything wipe.

    Call this BEFORE running the wipe: the wipe deletes
    ``peter.db``, so a row written after it would not exist. The
    pre-wipe backup snapshots the store (and this row with it).
    Only the fact of the wipe is recorded — never what was in it.
    """
    return audit_event(
        store, "wipe_data",
        detail="confirmed wipe started; this row is preserved in "
               "the pre-wipe backup")


def audit_coverage(store: PeterStore | None,
                   limit: int = 1000) -> dict:
    """How complete the security trail is, from the live log.

    Returns ``{"counts", "missing"}``: ``counts`` maps every
    action in :data:`SECURITY_AUDIT_EVENTS` to the number of rows
    found, and ``missing`` lists the actions with zero rows. An
    empty log reports everything missing — honestly, not as a
    pass. ``store=None`` reports everything missing too.
    """
    counts = {action: 0 for action, _ in SECURITY_AUDIT_EVENTS}
    if store is not None:
        try:
            for entry in store.audit_list(limit=limit):
                action = entry.get("action")
                if action in counts:
                    counts[action] += 1
        except (OSError, sqlite3.Error):
            # Coverage is a report, never a crash — and the suite
            # forbids `except Exception` in this module (see
            # :func:`audit_event`).
            pass
    return {"counts": counts,
            "missing": [a for a, n in counts.items() if n == 0]}
