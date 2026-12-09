"""Self-verification of tool results against the original request
(PETER 5.0, 10.20).

The agent loop's original verification (``AgentLoop.verify``) only
asked "did the handler speak, and did it sound like an error?".
That lets a handler pass verification with a reply that is not an
answer at all: a parroted copy of the request, a bare ``"None"``,
or megabytes of runaway output. :func:`verify_result` is the
strengthened check, run on every step against the step's OWN
clause (the original request for that step):

- **Type / shape** — the reply must be a string, non-empty, not a
  bare empty value (``"None"``, ``"null"``, ``"{}"``, ``"[]"``),
  and within a plausible length for a spoken reply.
- **Error phrases** — the same failure phrases the loop already
  recognises (``"sorry"``, ``"could not"``, ...).
- **Plausibility against the request** — the reply must not be a
  verbatim echo of the query: a handler that parrots the request
  produced no answer.
- **Per-tool shape checkers** — a tool with a known reply shape
  gets a checker (``register_checker``): the internal arithmetic
  step must answer with a number, the coin flip with heads/tails.
  Only tools whose reply format is fully known get a built-in
  checker — a checker must never fail a legitimate answer (a
  failed conversion honestly says "cannot convert", which carries
  no number, so ``convert`` has no number checker).

A failed verification halts the chain (the loop retries, then
clarifies) — the missing step's output is never invented, and a
later step never builds on an unverified value.
"""

from __future__ import annotations

import re
from collections.abc import Callable

#: Phrases that mean the handler failed, even though it spoke.
#: (Same set as ``peter.agent._ERROR_PHRASES`` — kept here so this
#: module does not import the agent loop.)
ERROR_PHRASES = (
    "went wrong", "could not", "couldn't", "can't", "sorry",
    "didn't understand", "i don't know", "not found", "failed",
    "not available in this environment",
)

#: Replies that are empty values, not answers.
_EMPTY_VALUES = frozenset({"none", "null", "nil", "{}", "[]"})

#: A spoken reply longer than this is not plausible — a runaway
#: handler's output, not an answer. Set high (20k chars) so real
#: long replies (news, briefings, wiki summaries) pass; only
#: pathological output trips it.
MAX_REPLY_CHARS = 20000

_NONWORD_RE = re.compile(r"[^\w\s]")
_NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")


def _normalize(text: str) -> str:
    """Lowercase, punctuation-free, single-spaced — for matching."""
    text = (text or "").lower()
    text = _NONWORD_RE.sub(" ", text)
    return " ".join(text.split())


def _is_error_reply(reply: str) -> bool:
    low = (reply or "").lower()
    return any(phrase in low for phrase in ERROR_PHRASES)


def _check_number(reply: str, _query: str) -> tuple[bool, str]:
    """The reply must contain a number (arithmetic / conversion)."""
    if _NUMBER_RE.search(reply or ""):
        return True, "reply contains a number"
    return False, "reply contains no number"


def _check_coin_flip(reply: str, _query: str) -> tuple[bool, str]:
    """The reply must be a coin-flip outcome (heads or tails)."""
    low = (reply or "").strip().lower().rstrip("!")
    if low in ("heads", "tails"):
        return True, "reply is a coin-flip outcome"
    return False, "reply is not a coin-flip outcome"


#: Per-tool shape checkers: tool name -> (reply, query) -> (ok, detail).
#: Only tools whose reply format is fully known are listed here.
RESULT_CHECKERS: dict[str, Callable[[str, str], tuple[bool, str]]] = {
    "__arithmetic__": _check_number,
    "__coin_flip__": _check_coin_flip,
    "__prime__": _check_number,
    "__sqrt__": _check_number,
}


def register_checker(tool_name: str, checker) -> None:
    """Register (or replace) a shape checker for ``tool_name``.

    ``checker`` takes ``(reply, query)`` and returns ``(ok, detail)``.
    """
    RESULT_CHECKERS[tool_name] = checker


def verify_result(tool_name: str, reply, query: str = "",
                  checkers: dict | None = None) -> tuple[bool, str]:
    """Verify one tool result against the original request.

    Returns ``(True, detail)`` when the reply is a plausible answer
    to ``query``, else ``(False, reason)`` — the caller must halt or
    re-plan, never proceed on the result. ``query`` is the step's own
    clause text; when it is empty (old callers) the echo check is
    skipped, but every other check still runs.
    """
    if not isinstance(reply, str):
        return False, f"reply is {type(reply).__name__}, not a string"
    if not reply.strip():
        return False, "no reply from tool"
    if _is_error_reply(reply):
        return False, "tool reported an error"
    if reply.strip().lower() in _EMPTY_VALUES:
        return False, "reply is an empty value, not an answer"
    if len(reply) > MAX_REPLY_CHARS:
        return False, (
            f"reply is implausibly long ({len(reply)} chars, "
            f"max {MAX_REPLY_CHARS})"
        )
    if query and _normalize(reply) == _normalize(query):
        return False, "reply only echoes the request, not an answer"
    active = RESULT_CHECKERS if checkers is None else checkers
    checker = active.get(tool_name)
    if checker is not None:
        try:
            ok, detail = checker(reply, query)
        except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: checkers are injected callables; ANY checker failure means the result could not be checked, so it must not pass
            return False, f"result checker error: {exc}"
        if not ok:
            return False, str(detail)
    return True, "reply verified against the request"
