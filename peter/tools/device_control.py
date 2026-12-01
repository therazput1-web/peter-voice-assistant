"""Tool: device_control — phone↔laptop control, both directions (Phase 5, 3D.22).

Ask the paired phone for its status / health / clipboard /
notifications, or tell it to set the shared clipboard or post a
notification. Only allow-listed actions exist; write actions need
the user's explicit confirmation (the query must say "confirm"
or the agent loop must have marked the call confirmed) and are
refused otherwise. There is no remote control until pairing +
encryption exist — without a connected link this tool refuses.
"""

from __future__ import annotations

import re

from ..android.link import get_link
from ..android.sync import DeviceControl
from .registry import Tool, register


def _confirmed(ctx, query: str) -> bool:
    return "confirm" in (query or "").lower() or bool(
        getattr(ctx, "agent_confirmed", False))


def _device_control_handler(ctx, query):
    link = get_link(ctx)
    if link is None or not link.connected:
        ctx.say(
            "No phone is paired and connected right now. Pair your phone "
            "first (python main.py pairing request), then ask again."
        )
        return
    low = (query or "").strip().lower()
    control = DeviceControl(link.channel)
    if "phone health" in low or "phone battery" in low:
        reply = control.request("health")
        if not reply.get("ok"):
            ctx.say(f"Could not read your phone's health: {reply.get('error')}")
            return
        health = reply.get("health") or {}
        battery = (health.get("battery") or {})
        ctx.say(
            "Your phone: "
            f"battery {battery.get('percent', 'unknown')}%, "
            f"health {health.get('status', 'unknown')}."
        )
        return
    if "phone status" in low:
        reply = control.request("status")
        ctx.say(
            "Your phone is connected."
            if reply.get("ok")
            else f"Could not reach your phone: {reply.get('error')}"
        )
        return
    if "phone clipboard" in low or "clipboard on my phone" in low:
        reply = control.request("clipboard_get")
        if not reply.get("ok"):
            ctx.say(f"Could not read your phone's clipboard: {reply.get('error')}")
            return
        text = reply.get("text") or ""
        ctx.say(
            f"Your phone's shared clipboard: {text[:200]}"
            if text else "Your phone's shared clipboard is empty."
        )
        return
    if "phone notifications" in low:
        reply = control.request("notifications")
        if not reply.get("ok"):
            ctx.say(
                f"Could not read your phone's notifications: {reply.get('error')}")
            return
        notes = reply.get("notifications") or []
        if not notes:
            ctx.say("No notifications on your phone.")
            return
        ctx.say(
            "Notifications on your phone: " + "; ".join(
                f"{n.get('title', '')}" for n in notes[:5]
            ) + "."
        )
        return
    match = re.search(r"send clipboard\s+(.+?)\s+to my phone", low)
    if match:
        if not _confirmed(ctx, query):
            ctx.say(
                "To send that text to your phone's clipboard, say it "
                "again with 'confirm'."
            )
            return
        reply = control.request(
            "clipboard_set", {"text": match.group(1).strip()}, confirmed=True)
        ctx.say(
            "Sent to your phone's clipboard."
            if reply.get("ok")
            else f"Could not send it: {reply.get('error')}"
        )
        return
    match = re.search(r"notify my phone\s+(.+)", low)
    if match:
        if not _confirmed(ctx, query):
            ctx.say(
                "To notify your phone, say it again with 'confirm'."
            )
            return
        reply = control.request(
            "notify", {"level": "info", "title": match.group(1).strip(),
                       "body": ""},
            confirmed=True)
        ctx.say(
            "Notified your phone."
            if reply.get("ok")
            else f"Could not notify it: {reply.get('error')}"
        )
        return
    ctx.say(
        "Say what to ask your phone: 'phone status', 'phone health', "
        "'phone clipboard', 'phone notifications', 'send clipboard "
        "<text> to my phone confirm', or 'notify my phone <title> confirm'."
    )


TOOL = register(
    Tool(
        name="device_control",
        description="Bidirectional control of the paired phone: status, health, clipboard, notifications",
        keywords=("phone status", "phone health", "phone battery",
                  "phone clipboard", "clipboard on my phone",
                  "phone notifications", "send clipboard",
                  "notify my phone"),
        examples=("phone status", "phone health",
                  "send clipboard https://example.com to my phone confirm"),
        permissions=("write", "sensitive", "network"),
        handler=_device_control_handler,
    )
)

__all__ = ["TOOL"]
