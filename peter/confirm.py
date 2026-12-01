"""Nonce-based, one-turn replay protection for confirmations
(Phase 1, S5.5 / S-07 / XQ.3; Phase 4.1, P2 item 44).

The old flow confirmed a pending consequential action on the literal
word "yes" — anyone (or anything) that could inject a bare "yes" into
the next turn could confirm an action the user never approved. Now a
proposal carries a fresh 4-digit nonce, spoken to the user, and only
``yes <nonce>`` (or ``confirm <nonce>``) on the very next turn runs
it. The nonce is single-use: a wrong code, a bare "yes", or any other
command drops the proposal.

Wall-clock validity (P2 item 44): every proposal is timestamped when
issued and is only confirmable inside :data:`CONFIRM_VALIDITY_S`
(5 minutes, the same window as the PIN unlock session in
``peter/pin.py``). A confirmation offered after the window — e.g. a
stale "yes <nonce>" replayed minutes later — is refused and the
proposal is dropped, never confirmable again. The one-turn rule
still applies on top: the proposal is consumed by the very next
turn, whatever it says.
"""

from __future__ import annotations

import re
import secrets
import time
from dataclasses import dataclass, field

#: Wall-clock validity window for a confirmation, in seconds (P2
#: item 44). Five minutes: long enough for a user to hear the nonce
#: and answer, short enough that a stale or replayed "yes <nonce>"
#: is useless. Matches the PIN session timeout (``PinSession``,
#: ``peter/pin.py``) so the two challenge windows expire together.
CONFIRM_VALIDITY_S = 300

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
    #: The user's own words the proposal was built from ("" when
    #: unknown). Carried so the executor can ground-check the
    #: proposed action against what the user actually said (P2
    #: item 85) instead of trusting the proposed args alone.
    source_query: str = ""
    #: Wall-clock time the proposal was issued (``time.time()``).
    #: A confirmation is only valid inside ``CONFIRM_VALIDITY_S``
    #: of this timestamp (P2 item 44).
    issued_at: float = field(default_factory=time.time)

    @property
    def expired(self) -> bool:
        """True when the validity window has passed."""
        return (time.time() - self.issued_at) > CONFIRM_VALIDITY_S


class ConfirmationManager:
    """One pending confirmation at a time; single-use nonce."""

    def __init__(self):
        self.pending: PendingConfirmation | None = None

    def propose(self, action: str, args: dict,
                source_query: str = "") -> str:
        """Arm a proposal; returns the nonce to speak to the user.

        The proposal is timestamped on issue and is only
        confirmable for ``CONFIRM_VALIDITY_S`` seconds.
        """
        nonce = f"{secrets.randbelow(9000) + 1000:04d}"
        self.pending = PendingConfirmation(
            nonce, action, dict(args),
            source_query=source_query or "", issued_at=time.time(),
        )
        return nonce

    def confirm(self, text: str) -> PendingConfirmation | None:
        """Validate ``yes <nonce>``; consumes the proposal either way.

        Returns the pending confirmation on a match, else None. A
        bare "yes" (no nonce) never confirms — it drops the proposal.
        A confirmation offered after ``CONFIRM_VALIDITY_S`` seconds
        is refused even with the right nonce, and the expired
        proposal is dropped, never confirmable again.
        """
        pending = self.pending
        self.pending = None
        if pending is None:
            return None
        if pending.expired:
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
