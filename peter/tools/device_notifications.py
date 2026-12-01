"""Tool: device_notifications — cross-device notifications (Phase 5, 3D.24).

Send a notification to the paired phone, or list the
notifications received from it. Rides the authenticated,
encrypted channel; messages are deduped and ordered by the sync
protocol. The notification centre wiring (posting to Android /
Windows) is platform work — this is the synced inbox.
"""

from __future__ import annotations

import re

from ..android.link import get_link
from .registry import Tool, register


def _device_notifications_handler(ctx, query):
    link = get_link(ctx)
    if link is None or not link.connected:
        ctx.say(
            "No phone is paired and connected right now. Pair your phone "
            "first (python main.py pairing request), then ask again."
        )
        return
    low = (query or "").strip().lower()
    match = re.search(r"send notification to my phone\s+(.+)", low)
    if match:
        note = link.notifications.send("info", match.group(1).strip())
        ctx.say(f"Notification sent to your phone: {note.title}.")
        return
    unread = link.notifications.unread()
    if not unread:
        ctx.say("No notifications from your phone.")
        return
    ctx.say(
        "Notifications from your phone: " + "; ".join(
            f"{n.title}" for n in unread[-5:]
        ) + "."
    )


TOOL = register(
    Tool(
        name="device_notifications",
        description="Cross-device notifications with the paired phone",
        keywords=("send notification to my phone", "notifications from my phone",
                  "my phone notifications"),
        examples=("send notification to my phone Dinner is ready",
                  "notifications from my phone"),
        permissions=("write", "network"),
        handler=_device_notifications_handler,
    )
)

__all__ = ["TOOL"]
