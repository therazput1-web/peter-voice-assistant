"""Nonce-based, one-turn replay protection for confirmations
(Phase 1, S5.5 / S-07 / XQ.3).

The old flow confirmed a pending consequential action on the literal
word "yes" — anyone (or anything) that could inject a bare "yes" into
the next turn could confirm an action the user never approved. Now a
proposal carries a fresh 4-digit nonce, spoken to the user, and only
``yes <nonce>`` (or ``confirm <nonce>``) on the very next turn runs
it. The nonce is single-use: a wrong code, a bare "yes", or any other
command drops the proposal.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass

_YES_WORDS = ("yes", "haan", "han", "ha", "haa", "ok", "okay", "confirm",
              "kar do", "kardo", "theek hai", "thik hai", "yes please",
              "do it", "bilkul")
_NO_WORDS = ("no", "nahi", "nahin", "na", "nope", "mat karo", "cancel",
             "rehne do", "nahi chahiye")

_NONCE_RE = re.compile(
    r"^(?P<word>" + "|".join(re.escape(w) for w in _YES_WORDS) + r")\s+(?P<nonce>\d{4})$"
)


@dataclass
class PendingConfirmation:
    nonce: str
    action: str
    args: dict


class ConfirmationManager:
    """One pending confirmation at a time; single-use nonce."""

    def __init__(self):
        self.pending: PendingConfirmation | None = None

    def propose(self, action: str, args: dict) -> str:
        """Arm a proposal; returns the nonce to speak to the user."""
        nonce = f"{secrets.randbelow(9000) + 1000:04d}"
        self.pending = PendingConfirmation(nonce, action, dict(args))
        return nonce

    def confirm(self, text: str) -> PendingConfirmation | None:
        """Validate ``yes <nonce>``; consumes the proposal either way.

        Returns the pending confirmation on a match, else None. A
        bare "yes" (no nonce) never confirms — it drops the proposal.
        """
        pending = self.pending
        self.pending = None
        if pending is None:
            return None
        match = _NONCE_RE.match((text or "").strip().lower())
        if match and match.group("nonce") == pending.nonce:
            return pending
        return None

    def cancel(self, text: str) -> bool:
        """True when ``text`` is a "no" while a proposal is pending."""
        if self.pending is None:
            return False
        if (text or "").strip().lower() in _NO_WORDS:
            self.pending = None
            return True
        return False

    def drop(self) -> None:
        self.pending = None
