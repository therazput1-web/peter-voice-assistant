"""Tool: sms_autopilot — bank-SMS autopilot status + opt-in (Phase 5, roadmap §5.7).

Reports whether the autopilot is on, and turns it on or off.
Enabling needs the user's explicit confirmation (the query must
say "confirm" or the agent loop must have marked the call
confirmed) — there is no way to enable it by accident, and the
default is OFF. The autopilot itself only ever applies parsed
debits; credits are skipped and OTPs never reach it.
"""

from __future__ import annotations

from .. import sms_autopilot as _autopilot
from .registry import Tool, register


def _confirmed(ctx, query: str) -> bool:
    return "confirm" in (query or "").lower() or bool(
        getattr(ctx, "agent_confirmed", False))


def _sms_autopilot_handler(ctx, query):
    low = (query or "").strip().lower()
    if "turn sms autopilot on" in low or "enable sms autopilot" in low:
        if not _confirmed(ctx, query):
            ctx.say(
                "Turning the SMS autopilot on means bank debits are added "
                "to your expenses without asking each time. Say it again "
                "with 'confirm' if that is what you want."
            )
            return
        _autopilot.set_autopilot_enabled(_autopilot.AUTOPILOT_FILE, True)
        ctx.say(
            "SMS autopilot is on. Bank debits will be added to your "
            "expenses automatically; credits are still never added."
        )
        return
    if "turn sms autopilot off" in low or "disable sms autopilot" in low:
        _autopilot.set_autopilot_enabled(_autopilot.AUTOPILOT_FILE, False)
        ctx.say(
            "SMS autopilot is off. Bank SMS will stay pending for your "
            "review, as before."
        )
        return
    enabled = _autopilot.is_autopilot_enabled(_autopilot.AUTOPILOT_FILE)
    ctx.say(
        "SMS autopilot is on: bank debits are added automatically."
        if enabled else
        "SMS autopilot is off (the default): bank SMS stay pending "
        "for your review."
    )


TOOL = register(
    Tool(
        name="sms_autopilot",
        description="Bank-SMS autopilot: status, enable/disable (opt-in, off by default)",
        keywords=("sms autopilot", "turn sms autopilot on",
                  "turn sms autopilot off", "sms autopilot status"),
        examples=("sms autopilot status", "turn sms autopilot on confirm"),
        permissions=("sensitive",),
        handler=_sms_autopilot_handler,
    )
)

__all__ = ["TOOL"]
