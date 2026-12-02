"""UPI payment helpers (moved verbatim from ``android/peter_android.py``).

Pure helpers: validating/building/parsing UPI payment links and
resolving a spoken recipient to a UPI ID. ``load_payees`` /
``save_payee`` stay in ``peter_android.py`` — they read the
module-level ``PAYEES_PATH`` there.
"""

from __future__ import annotations

import math
import re
from urllib.parse import urlencode


def is_valid_upi_id(value: str) -> bool:
    """Rough UPI ID check: something@something, no spaces, safe characters."""
    if not value or " " in value or "@" not in value:
        return False
    local, _, handle = value.partition("@")
    if not local or not handle:
        return False
    allowed = set("abcdefghijklmnopqrstuvwxyz0123456789._-@")
    return all(ch in allowed for ch in value.lower())


def build_upi_link(pa: str, pn: str, amount: float) -> str:
    """Build a prefilled UPI payment link. The link itself sends nothing.

    Phase 5.0 item 6.2: refuses to build a link for an invalid
    payee or a non-positive / non-finite amount — a malformed link
    must never reach the UPI app. The per-transaction cap is
    enforced by the ``upi_pay`` handler (``MAX_UPI_AMOUNT``), not
    here, so this helper stays usable for validation in tests.
    """
    if not is_valid_upi_id(pa or ""):
        raise ValueError("not a valid UPI ID")
    try:
        amount = float(amount)
    except (TypeError, ValueError):
        raise ValueError("amount must be a number") from None
    if not math.isfinite(amount) or amount <= 0:
        raise ValueError("amount must be positive")
    params = {"pa": pa, "pn": pn, "am": f"{amount:g}", "cu": "INR"}
    return "upi://pay?" + urlencode(params)


#: UPI per-transaction cap enforced by ``upi_pay`` (₹1,00,000 — the
#: standard UPI per-transaction limit). Amounts above it are refused
#: before any confirmation is asked, so a misheard amount can never
#: open a large payment link.
MAX_UPI_AMOUNT = 100000.0


def parse_payment_command(query: str) -> tuple[float | None, str | None]:
    """Parse "pay 500 to mom" / "pay rs 250 to rahul@okhdfcbank".

    Returns (amount, recipient) or (None, None) when either is missing.
    """
    if " to " not in query:
        return None, None
    left, _, right = query.partition(" to ")
    recipient = right.strip()
    if not recipient:
        return None, None
    match = re.search(r"([\d,]+(?:\.\d{1,2})?)", left)
    if not match:
        return None, None
    try:
        amount = float(match.group(1).replace(",", ""))
    except ValueError:
        return None, None
    return amount, recipient


def confirmations_needed(amount: float) -> int:
    """1 confirmation always; a second one for amounts above ₹1000."""
    return 2 if amount > 1000 else 1


def resolve_payee(recipient: str, payees: dict) -> str | None:
    """Map a spoken recipient to a UPI ID: saved payee name, first word,
    or the recipient itself when it already looks like a UPI ID."""
    key = recipient.strip().lower()
    if key in payees:
        return payees[key]
    first = key.split()[0] if key.split() else ""
    if first in payees:
        return payees[first]
    if is_valid_upi_id(recipient.strip()):
        return recipient.strip()
    return None
