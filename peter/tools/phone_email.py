"""Tool: phone_email — email behind an explicit opt-in (Phase 5, 1D.3).

Unread count + latest subjects from Gmail, using the user's own
app password. Needs the ``email`` opt-in AND credentials; without
either it says exactly what is missing. Only subjects and senders
are read — never message bodies.
"""

from __future__ import annotations

from ..android.integrations import (
    IntegrationNotEnabled,
    gmail_status,
)
from ..android.optins import OptInStore
from ..injection import strip_instructions
from .registry import Tool, register


def _safe_subject(message: dict) -> str:
    """Subject as speakable text.

    A flagged subject is untrusted data, not an instruction: the
    instruction-looking lines are stripped and the user is warned,
    so a malicious subject can never be read out as a command.
    Clean subjects pass through unchanged.
    """
    subject = message.get("subject", "(no subject)") or "(no subject)"
    if message.get("injection_flagged"):
        cleaned = strip_instructions(subject).strip()
        return (
            "[flagged: this subject looks like an injected instruction "
            "and is shown as data only] "
            + (cleaned or "(subject removed)")
        )
    return subject


def _phone_email_handler(ctx, query):
    try:
        result = gmail_status(
            optins=OptInStore(),
            project_root=getattr(ctx, "project_root", None),
        )
    except IntegrationNotEnabled as exc:
        ctx.say(str(exc))
        return
    if not result.get("ok"):
        ctx.say(f"Could not read email: {result.get('reason')}")
        return
    unread = result.get("unread")
    latest = result.get("latest") or []
    if unread is None and not latest:
        ctx.say("Email is reachable, but no unread count came back.")
        return
    parts = [f"You have {unread} unread emails."
             if unread is not None else "Unread count unavailable."]
    if latest:
        parts.append("Latest: " + "; ".join(
            _safe_subject(m) for m in latest) + ".")
    ctx.say(" ".join(parts))


TOOL = register(
    Tool(
        name="phone_email",
        description="Email: unread count and latest subjects from Gmail (opt-in + own credentials)",
        keywords=("my email", "unread email", "check my email", "latest email",
                  "mera email"),
        examples=("my email", "unread email"),
        permissions=("read", "network"),
        handler=_phone_email_handler,
    )
)

__all__ = ["TOOL"]
