"""Short acknowledgements for slow voice turns (PETER 6.0 Phase 5, landscape).

The 2026 agentic-voice pattern for slow replies is the dual-LLM
acknowledgement: a fast, cheap voice says "checking…" immediately
while the slow reasoning model works, so the user is never left in
silence. Peter's voice path already measures a 1,000 ms response-start
budget (``peter/voice/latency.py`` 1C.3); an LLM reply usually cannot
meet it, and today the user hears nothing until the reply is ready.

This module is the cheap half of that pattern, with no model and no
network: :func:`pick_acknowledgement` returns a short phrase
("Checking…", "Ek minute…") for a turn that is expected to be slow,
or ``None`` when no acknowledgement is wanted. It is deliberately
conservative:

* It never fires twice in a row for the same kind of wait — the
  caller passes the last acknowledgement and a clock, and a
  cooldown (default 30 s) suppresses repeats, so a slow streak does
  not become a loop of "checking… checking…".
* It never speaks for a fast local-skill reply — the caller only
  asks when the reply is expected to miss the 1,000 ms budget.
* It performs no action and touches no gate: an acknowledgement is
  filler speech, not a confirmation.

Phrases are fixed strings in Peter's reply languages (English,
Hindi, Bhojpuri Roman). ``now`` is injectable so tests are
deterministic. Wiring into ``peter/voice/pipeline.py`` is a
coordinator decision; the proposed call site is documented in
``docs/landscape-2026.md`` §6.
"""

from __future__ import annotations

import time

#: Minimum seconds between two acknowledgements in one session.
DEFAULT_COOLDOWN_S = 30.0

#: Fixed acknowledgement phrases, per language. Short, neutral, and
#: honest about the wait — never a promise ("almost done") that the
#: turn may not keep.
_ACKS = {
    "en": ("Checking…", "One moment…", "Looking that up…"),
    "hi": ("Dekh raha hoon…", "Ek minute…", "Jaanch raha hoon…"),
    "bho": ("Dekhat bani…", "Ek minute…", "Check karat bani…"),
}


def acknowledgements(lang: str = "hi") -> tuple[str, ...]:
    """The acknowledgement phrases for ``lang`` (English fallback)."""
    return _ACKS.get(lang, _ACKS["en"])


def pick_acknowledgement(lang: str = "hi", *, last_ack: str | None = None,
                         last_ack_at: float | None = None,
                         now: float | None = None,
                         cooldown_s: float = DEFAULT_COOLDOWN_S) -> str | None:
    """Pick an acknowledgement phrase, or ``None`` when silent is better.

    Returns ``None`` when the cooldown has not expired since
    ``last_ack_at`` (an acknowledgement was just spoken), and returns
    a phrase otherwise. The returned phrase differs from ``last_ack``
    when another phrase is available, so consecutive acknowledgements
    do not repeat verbatim. ``now`` defaults to :func:`time.monotonic`;
    pass it explicitly in tests.
    """
    current = time.monotonic() if now is None else now
    if last_ack_at is not None and current - last_ack_at < cooldown_s:
        return None
    phrases = acknowledgements(lang)
    for phrase in phrases:
        if phrase != last_ack:
            return phrase
    return phrases[0]
