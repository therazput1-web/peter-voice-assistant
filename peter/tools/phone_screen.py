"""Tool: phone_screen — describe the phone screen, propose actions (Phase 5, 1D.2).

The phone half of Phase 3's ``vision`` tool: the Accessibility
Service's node-tree snapshot (labels only, never field content)
becomes a plain-text description, and ``propose actions for
<goal>`` suggests safe next steps. Read-only: it never acts on
the screen. Needs a linked phone (``ctx.phone_bridge``) — without
one it says the phone is not connected instead of guessing.
"""

from __future__ import annotations

import re

from ..android import policy as _policy
from ..android.link import get_link
from .registry import Tool, register


def _bridge(ctx):
    bridge = getattr(ctx, "phone_bridge", None)
    if bridge is not None:
        return bridge
    link = get_link(ctx)
    return link.bridge if link is not None else None


def _phone_screen_handler(ctx, query):
    bridge = _bridge(ctx)
    if bridge is None:
        ctx.say(
            "No phone is connected. Pair your phone first "
            "(python main.py pairing request) and link it, then ask again."
        )
        return
    low = (query or "").strip().lower()
    snapshot = bridge.describe()
    match = re.search(r"propose actions?\s+(?:for\s+)?(.+)", low)
    if match:
        result = _policy.propose_phone_actions(
            match.group(1).strip(), snapshot)
        if not result.get("ok"):
            ctx.say(result.get("error"))
            return
        proposals = result.get("proposals", [])
        ctx.say("On your phone, I suggest: " + "; ".join(
            f"{p['tool']} {p['args']} ({p['why']})" for p in proposals) + ".")
        return
    if "screenshot" in low:
        shot = bridge.screenshot()
        if shot.get("ok"):
            ctx.say(
                "Screenshot taken on your phone. It is not stored — "
                "ask me to describe your phone screen for what is on it."
            )
        else:
            ctx.say(f"Could not take a screenshot: {shot.get('reason')}")
        return
    ctx.say(snapshot.describe())


TOOL = register(
    Tool(
        name="phone_screen",
        description="Phone screen understanding: describe the phone screen, propose safe actions",
        keywords=("phone screen", "what is on my phone screen",
                  "describe my phone screen", "propose actions on my phone",
                  "phone screenshot"),
        examples=("describe my phone screen",
                  "propose actions on my phone for open whatsapp"),
        permissions=("read",),
        handler=_phone_screen_handler,
    )
)

__all__ = ["TOOL"]
