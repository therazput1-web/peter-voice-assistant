"""User-approved smart replies (P4.1 P5 item 112).

An incoming message gets short reply *suggestions* — template-based
for common cases, LLM-based for the rest through the existing brain
(:mod:`peter.brain`, local-first; the cloud is only consulted when
the brain's own opt-in gate allows it). A suggestion is only ever
PROPOSED: nothing is sent without the user's explicit confirmation,
through the same nonce flow as every other consequential action
(:mod:`peter.confirm` — ``yes <nonce>`` on the next turn, single
use, 5-minute window). A wrong nonce, a bare "yes", or an expired
proposal sends nothing.

The module never sends anything itself. The caller supplies the
``send`` callable (SMS, notification reply, chat reply — whatever
channel the message came from); :class:`SmartReplySession` only
decides *whether* that callable may run, and with which text.
"""

from __future__ import annotations

import re

from .confirm import ConfirmationManager

#: Maximum suggestions returned for one message.
MAX_SUGGESTIONS = 3

#: Longest a single suggested reply may be (a reply, not a paragraph).
MAX_REPLY_CHARS = 120

#: Template replies for common incoming messages. Each entry is
#: (regex over the lower-cased message, [suggestions]). Templates
#: are checked first, in order; the first match wins. They are
#: labelled as templates in every result so the caller can say
#: honestly where a suggestion came from.
TEMPLATE_REPLIES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (r"\b(good morning|subah|suprabhat)\b", (
        "Good morning! Kaise ho?",
        "Good morning! Aaj ka plan kya hai?",
        "Suprabhat!",
    )),
    (r"\b(good night|shubh ratri|so ?ne ja)\b", (
        "Good night! Kal baat karte hain.",
        "Shubh ratri!",
        "Good night, take care!",
    )),
    (r"\b(happy birthday|janmdin)\b", (
        "Happy birthday! Bahut bahut shubhkamnayein!",
        "Happy birthday! Party kab hai?",
        "Janmdin ki hardik shubhkamnayein!",
    )),
    (r"\b(thank ?you|thanks|shukriya|dhanyavad)\b", (
        "You're welcome!",
        "Koi baat nahi!",
        "Welcome! Anytime.",
    )),
    (r"\b(how are you|kaise ho|aur batao|kya haal)\b", (
        "Main theek hoon, tum batao?",
        "Sab badhiya! Tum kaise ho?",
        "Theek hoon, tum sunao.",
    )),
    (r"\b(hi+|hello+|hey+|namaste|namaskar|ram ram)\b", (
        "Hi! Kaise ho?",
        "Hello! Kya haal hai?",
        "Namaste! Batao, kya kaam hai?",
    )),
    (r"\b(call me|mujhe call karo|phone karo|call karo)\b", (
        "Okay, abhi call karta hoon.",
        "Thodi der mein call karta hoon.",
        "Call nahi kar sakta abhi, message karo.",
    )),
    (r"\b(are you (coming|free)|aa rahe ho|free ho|milte hain)\b", (
        "Haan, aa raha hoon.",
        "Haan, free hoon. Kab milna hai?",
        "Nahi, aaj busy hoon. Kal milte hain?",
    )),
    (r"\b(ok|okay|theek hai|thik hai|done)\b", (
        "Okay!",
        "Theek hai.",
        "Done!",
    )),
    (r"\b(congratulations|badhai|mubarak)\b", (
        "Thank you so much!",
        "Shukriya! Bahut khushi hui.",
        "Thanks! Aapki duaon se.",
    )),
)

#: Generic fallbacks when no template matches and no brain is
#: available (or the brain returns nothing usable). Honest,
#: template-labelled, and deliberately non-committal — they never
#: claim knowledge the user did not give.
GENERIC_REPLIES: tuple[str, ...] = (
    "Okay, dekh kar batata hoon.",
    "Thanks! Main jaldi reply karta hoon.",
    "Theek hai, samajh gaya.",
)

_LLM_PROMPT = (
    "Suggest {n} short, natural replies (Hinglish or English, matching "
    "the message's language) to this incoming message. One reply per "
    "line, no numbering, no quotes, each under 20 words. Do not add "
    "explanations.\n\nMessage: {message}\n\nReplies:"
)


def _template_suggestions(message: str) -> list[str] | None:
    """Template suggestions for a message, or None when none match."""
    low = (message or "").strip().lower()
    if not low:
        return None
    for pattern, replies in TEMPLATE_REPLIES:
        if re.search(pattern, low):
            return list(replies[:MAX_SUGGESTIONS])
    return None


def _parse_llm_replies(text: str) -> list[str]:
    """One reply per line; strips numbering, quotes and empties."""
    replies: list[str] = []
    for line in (text or "").splitlines():
        line = line.strip()
        line = re.sub(r"^\s*(?:\d+[.)]|\-|\*)\s*", "", line)
        line = line.strip("\"'“”")
        if line and len(line) <= MAX_REPLY_CHARS:
            replies.append(line)
        if len(replies) >= MAX_SUGGESTIONS:
            break
    return replies


def generate_suggestions(message: str, brain=None,
                         max_suggestions: int = MAX_SUGGESTIONS) -> dict:
    """Suggest replies for ``message``. Never sends anything.

    Template matches win; otherwise the brain is asked (when one is
    supplied) and its lines parsed; when there is no brain or it
    returns nothing usable, the generic templates are returned.
    The result always says where the suggestions came from
    (``"template"``, ``"llm"`` or ``"generic"``) and which provider
    answered, when known.
    """
    message = (message or "").strip()
    if not message:
        return {"ok": False, "error": "an incoming message is required",
                "suggestions": [], "source": "none"}
    template = _template_suggestions(message)
    if template is not None:
        return {"ok": True, "suggestions": template[:max_suggestions],
                "source": "template", "provider": None}
    provider = None
    if brain is not None:
        try:
            answer = brain.ask(
                _LLM_PROMPT.format(n=max_suggestions, message=message))
            provider = getattr(brain, "last_provider", None)
        except (OSError, RuntimeError, ValueError, AttributeError, TypeError):
            # Brain failure falls back.
            answer = None
        if answer:
            replies = _parse_llm_replies(answer)
            if replies:
                return {"ok": True,
                        "suggestions": replies[:max_suggestions],
                        "source": "llm", "provider": provider}
    return {"ok": True, "suggestions": list(GENERIC_REPLIES[:max_suggestions]),
            "source": "generic", "provider": provider}


class SmartReplySession:
    """Propose one reply, send it only on ``yes <nonce>``.

    The session holds no channel and no message store — the caller
    passes a ``send`` callable at confirm time, so the same session
    works for SMS, notification replies and chat replies. A
    proposal is single-use with a 5-minute window (see
    :mod:`peter.confirm`): a wrong nonce, a bare "yes", or an
    expired proposal sends nothing and the proposal is gone.
    """

    def __init__(self, confirmation_manager: ConfirmationManager | None = None):
        self.manager = confirmation_manager or ConfirmationManager()
        #: The reply text currently proposed (None when nothing pending).
        self.pending_reply: str | None = None
        #: The incoming message the pending reply answers (context only).
        self.pending_message: str | None = None

    def propose(self, message: str, reply: str,
                source_query: str = "") -> dict:
        """Propose ``reply`` for ``message``; returns the nonce to speak.

        Returns ``{"ok": False, "error": ...}`` for an empty reply
        instead of arming a proposal.
        """
        reply = (reply or "").strip()
        if not reply:
            return {"ok": False, "error": "a reply text is required",
                    "nonce": None}
        if len(reply) > MAX_REPLY_CHARS:
            return {"ok": False,
                    "error": f"reply is too long (max {MAX_REPLY_CHARS} chars)",
                    "nonce": None}
        nonce = self.manager.propose(
            "smart_reply",
            {"message": (message or "").strip(), "reply": reply},
            source_query=source_query or (message or "").strip(),
        )
        self.pending_reply = reply
        self.pending_message = (message or "").strip()
        return {"ok": True, "nonce": nonce, "reply": reply,
                "message": self.pending_message}

    def confirm(self, text: str, send) -> dict:
        """Confirm with ``yes <nonce>`` and send, or send nothing.

        Returns ``{"ok": True, "sent": reply}`` only when the nonce
        matched and ``send(reply)`` ran; ``{"ok": False, "sent":
        None, "reason": ...}`` otherwise — a wrong nonce, a bare
        "yes", an expired proposal, or a proposal for a different
        action all leave ``send`` uncalled.
        """
        pending = self.manager.confirm(text)
        reply = self.pending_reply
        self.pending_reply = None
        self.pending_message = None
        if pending is None or pending.action != "smart_reply":
            return {"ok": False, "sent": None,
                    "reason": "no matching confirmation — nothing sent"}
        if reply is None or pending.args.get("reply") != reply:
            return {"ok": False, "sent": None,
                    "reason": "proposal did not match — nothing sent"}
        try:
            send(reply)
        except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: send is an injected callable; ANY send failure is reported, never a crash
            return {"ok": False, "sent": None,
                    "reason": f"send failed: {exc}"}
        return {"ok": True, "sent": reply}

    def cancel(self, text: str) -> bool:
        """True when ``text`` is a "no" while a reply is proposed."""
        if self.manager.cancel(text):
            self.pending_reply = None
            self.pending_message = None
            return True
        return False

    def drop(self) -> None:
        """Drop any pending proposal without sending."""
        self.manager.drop()
        self.pending_reply = None
        self.pending_message = None


__all__ = [
    "MAX_SUGGESTIONS",
    "MAX_REPLY_CHARS",
    "TEMPLATE_REPLIES",
    "GENERIC_REPLIES",
    "generate_suggestions",
    "SmartReplySession",
]
