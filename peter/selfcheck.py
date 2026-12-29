"""Grounding self-checks for financial / messaging actions
(Phase 4.1, P2 item 85 / P3 item 85).

Before a financial or messaging action executes, the proposed
payload is checked against what the user actually said. The check
exists because the risky payloads are the ones a model proposes:
the LLM function-calling path (``Assistant._ask_llm``) turns the
user's words into structured args (an amount, a recipient, a
message), and a mis-heard or mis-generated value must not reach
execution just because the user then confirmed a nonce — the nonce
only proves the user heard *something*, not that the numbers match.

What is checked, per action kind:

- **Financial** (``add_expense`` today): the proposed ``amount``
  must appear as a number in the user's own query. A proposed
  amount the user never said — or a different one (``500`` when
  they said ``50``) — is refused.
- **Messaging** (``send_sms`` / ``send_message`` / ``call`` /
  ``reply_sms``): the proposed recipient must be named in the
  user's query, and any proposed message text must appear in the
  query. A message to someone the user never named, or with words
  the user never said, is refused.

The check is deliberately strict and fail-closed: on any mismatch
it returns ``(False, reason)`` and the caller refuses (or asks for
clarification) instead of executing. Unknown actions return
``(True, "")`` — this module only judges the actions it knows; it
never blocks an unrelated tool.

Scope note: the agent loop and the direct router path do not need
this check — their handlers parse the user's own words directly,
so there is no model-generated payload to ground. The check
applies where a payload is *proposed* (the LLM tool-call path).
"""

from __future__ import annotations

import re

#: Actions whose payload carries money. The amount is the
#: safety-critical value; the category is already enum-validated
#: upstream (``peter.function_calling.validate_tool_call``).
FINANCIAL_ACTIONS = frozenset({"add_expense"})

#: Actions whose payload names a recipient and/or a message.
MESSAGING_ACTIONS = frozenset(
    {"send_sms", "send_message", "call", "call_contact", "reply_sms"}
)

#: Amount keys a financial payload may carry.
_AMOUNT_KEYS = ("amount", "value", "price", "total")
#: Recipient keys a messaging payload may carry.
_RECIPIENT_KEYS = ("recipient", "to", "contact", "name")
#: Message-text keys a messaging payload may carry.
_MESSAGE_KEYS = ("message", "text", "body", "content")

_NUMBER_RE = re.compile(r"\d+(?:\.\d{1,2})?")
_NONWORD_RE = re.compile(r"[^\w\s]")


def _numbers_in(text: str) -> set[float]:
    """All numbers in ``text`` as floats (commas stripped)."""
    found: set[float] = set()
    for match in _NUMBER_RE.finditer((text or "").replace(",", "")):
        try:
            found.add(float(match.group(0)))
        except ValueError:
            continue
    return found


def _normalize(text: str) -> str:
    """Lowercase, punctuation-free, single-spaced — for matching."""
    text = (text or "").lower()
    text = _NONWORD_RE.sub(" ", text)
    return " ".join(text.split())


def _first_present(args: dict, keys: tuple[str, ...]):
    for key in keys:
        if key in args and args[key] not in (None, ""):
            return args[key]
    return None


def _check_financial(action: str, args: dict,
                     user_query: str) -> tuple[bool, str]:
    amount = _first_present(args, _AMOUNT_KEYS)
    if amount is None:
        return False, (
            f"cannot verify the {action} amount: no amount was proposed"
        )
    try:
        proposed = float(amount)
    except (TypeError, ValueError):
        return False, (
            f"cannot verify the {action} amount: "
            f"{amount!r} is not a number"
        )
    said = _numbers_in(user_query)
    if not said:
        return False, (
            "you did not say an amount, so I cannot verify "
            f"the proposed amount {proposed:g}"
        )
    if proposed not in said:
        return False, (
            f"the proposed amount {proposed:g} does not match what "
            f"you said ({', '.join(sorted(f'{n:g}' for n in said))})"
        )
    return True, ""


def _check_messaging(action: str, args: dict,
                     user_query: str) -> tuple[bool, str]:
    recipient = _first_present(args, _RECIPIENT_KEYS)
    if recipient is None:
        return False, (
            f"cannot verify the {action} recipient: none was proposed"
        )
    said = _normalize(user_query)
    if _normalize(str(recipient)) not in said:
        return False, (
            f"the proposed recipient {str(recipient)!r} is not "
            "someone you named"
        )
    message = _first_present(args, _MESSAGE_KEYS)
    if message is not None and _normalize(str(message)) not in said:
        return False, (
            "the proposed message does not match what you said"
        )
    return True, ""


def grounding_check(action: str, args: dict,
                    user_query: str) -> tuple[bool, str]:
    """Check a proposed action against the user's own words.

    Returns ``(True, "")`` when the payload matches what the user
    said (or the action is not a financial/messaging action), else
    ``(False, reason)`` — the caller must refuse or clarify, never
    execute. Fictional data only in tests; never log the payload.
    """
    if action in FINANCIAL_ACTIONS:
        return _check_financial(action, args, user_query)
    if action in MESSAGING_ACTIONS:
        return _check_messaging(action, args, user_query)
    return True, ""
