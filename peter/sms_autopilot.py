"""Bank-SMS autopilot (v3.8.0) — code path only, explicit opt-in, OFF by default.

v3.6.0's ``sms_expenses.parse_sms`` turns a bank/UPI SMS into a *pending*
expense that waits for the user to approve it. This module adds the
optional autopilot on top of that: when — and only when — the user has
explicitly opted in, a pending parsed expense may be applied to
``expenses.json`` without a per-transaction approval. The default is
OFF, and OFF means v3.7.0 behaviour exactly: everything stays pending.

The opt-in lives in a local-only file, ``sms_autopilot.json``
(``{"enabled": false}``), gitignored, never pushed. There is no
automatic enablement anywhere: a missing file, a broken file, or a file
that says anything other than ``{"enabled": true}`` all mean DISABLED.

The v3.6.0 hard rules still apply and are NOT relaxed by the autopilot:

1. **Only financial senders, never OTPs.** Autopilot only ever sees
   the *output* of ``sms_expenses.parse_sms`` — OTPs and personal
   senders are rejected by the parser before this module is involved,
   and ``autopilot_apply`` refuses anything that is not a parsed,
   pending result.
2. **Debits only.** A parsed *credit* (money in) is never written into
   the expense store — it is skipped, not applied.
3. **Never log the body.** This module never sees the SMS body at all;
   it works only with the parsed dict (amount, merchant, category).

No real SMS is read here: this is the pure code path. Reading the SMS
inbox (Termux ``termux-sms-inbox``) and the review screen live on the
phone side; the coordinator wires the call site.
"""

from __future__ import annotations

import datetime

from . import expenses, sms_expenses
from .features import load_json_file, save_json_file

#: Local-only opt-in file (gitignored). {"enabled": false} by default.
AUTOPILOT_FILE = "sms_autopilot.json"


def is_autopilot_enabled(path: str = AUTOPILOT_FILE) -> bool:
    """True only when the flag file explicitly says ``{"enabled": true}``.

    Missing file, broken JSON, a non-dict, or any value other than the
    boolean ``True`` all mean DISABLED. There is no way to enable the
    autopilot by accident.
    """
    data = load_json_file(path)
    return isinstance(data, dict) and data.get("enabled") is True


def set_autopilot_enabled(path: str, enabled: bool) -> bool:
    """Write the opt-in flag. Returns False when the write fails.

    The file is written with mode 0600 by ``save_json_file`` (same as
    every other local-only data file). Callers must get the user's
    explicit "yes" before calling this with ``True``.
    """
    return save_json_file(path, {"enabled": bool(enabled)})


def apply_pending_expense(
    expenses_path: str, pending: dict | None,
    when: datetime.datetime | None = None,
) -> dict | None:
    """Apply one parsed, pending *debit* to ``expenses.json``.

    Returns the saved entry, or None when the input is not an
    applicable pending debit (None, not pending, no/zero amount, or a
    credit — credits are income, not expenses, and are never written
    here). The note is the merchant name, falling back to the
    suggested category. The entry date comes from the parsed SMS date
    when it is a valid ``YYYY-MM-DD`` date, otherwise today.

    A parsed expense flagged ``injection_flagged`` (item 46) is
    NEVER applied: an SMS carrying an injected instruction stays
    pending for the user's own review, even with the autopilot on.
    """
    if not isinstance(pending, dict) or pending.get("pending") is not True:
        return None
    if pending.get("injection_flagged"):
        return None
    if pending.get("type") != "debit":
        return None
    try:
        amount = float(pending.get("amount", 0))
    except (TypeError, ValueError):
        return None
    if amount <= 0:
        return None
    note = (pending.get("merchant") or "").strip() or (pending.get("category") or "").strip() or "bank sms"
    when = when or _when_from_date(pending.get("date"))
    return expenses.add_expense(expenses_path, amount, note, when)


def _when_from_date(date: str | None) -> datetime.datetime:
    """``YYYY-MM-DD`` -> that day at noon, or now when invalid/missing."""
    try:
        parsed = datetime.datetime.strptime(str(date), "%Y-%m-%d")
    except (TypeError, ValueError):
        return datetime.datetime.now()
    return parsed.replace(hour=12, minute=0)


def process_incoming_sms(
    sender: str,
    body: str,
    date: str | None = None,
    expenses_path: str = "expenses.json",
    autopilot_path: str = AUTOPILOT_FILE,
    when: datetime.datetime | None = None,
) -> dict:
    """The call site (Phase 5, roadmap §5.7): parse one incoming SMS.

    This is where the autopilot actually runs — the phone's SMS
    review flow and ``main.py sms-autopilot`` both call it:

    1. ``sms_expenses.parse_sms`` parses the SMS. OTPs and personal
       senders return None here, before the autopilot is involved.
    2. When opted in, a parsed *debit* is applied to the expense
       store at once; a parsed credit is skipped, never written.
    3. When opted out (the default), the parsed debit stays pending
       for the user's review — v3.7.0 behaviour exactly.
    4. A parsed debit flagged ``injection_flagged`` (item 46) is
       quarantined: it stays pending for the user's review even
       when the autopilot is on, and is never auto-applied.

    Returns ``{"status", "pending", "entry"}`` where status is one
    of ``"not-a-bank-sms"``, ``"pending"``, ``"applied"``,
    ``"credit-skipped"``, ``"injection-flagged"`` or ``"failed"``.
    The SMS body is never logged or stored — only the parsed dict
    is returned.
    """
    parsed = sms_expenses.parse_sms(sender, body, date)
    if parsed is None:
        return {"status": "not-a-bank-sms", "pending": None, "entry": None}
    status, entry = autopilot_apply(expenses_path, autopilot_path, parsed, when)
    if status == "disabled":
        return {"status": "pending", "pending": parsed, "entry": None}
    if status == "injection-flagged":
        return {"status": "injection-flagged", "pending": parsed, "entry": None}
    return {"status": status, "pending": parsed, "entry": entry}


def autopilot_apply(
    expenses_path: str, autopilot_path: str, pending: dict | None,
    when: datetime.datetime | None = None,
) -> tuple[str, dict | None]:
    """The gated entry point: apply ``pending`` only if opted in.

    Returns ``(status, entry)`` where status is one of:

    - ``"disabled"`` — autopilot is off (the default). Nothing written.
    - ``"rejected"`` — not a parsed pending expense (e.g. an OTP or a
      personal message, which ``parse_sms`` already returned None for).
    - ``"credit-skipped"`` — a parsed credit; never written to expenses.
    - ``"injection-flagged"`` — the parsed expense carries an
      injected instruction (item 46); quarantined for the user's
      review, never auto-applied, even when opted in.
    - ``"applied"`` — the debit was written to ``expenses.json``.
    - ``"failed"`` — the write itself failed.
    """
    if not is_autopilot_enabled(autopilot_path):
        return "disabled", None
    if not isinstance(pending, dict) or pending.get("pending") is not True:
        return "rejected", None
    if pending.get("injection_flagged"):
        return "injection-flagged", None
    if pending.get("type") == "credit":
        return "credit-skipped", None
    entry = apply_pending_expense(expenses_path, pending, when)
    return ("applied", entry) if entry is not None else ("failed", None)
