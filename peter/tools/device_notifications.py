"""Tool: device_notifications — cross-device notifications (Phase 5, 3D.24).

Send a notification to the paired phone, or list the
notifications received from it. Rides the authenticated,
encrypted channel; messages are deduped and ordered by the sync
protocol. The notification centre wiring (posting to Android /
Windows) is platform work — this is the synced inbox.

Management (P4.1 P5 item 123): a notification from the phone can
also be dismissed, acted on (tap one of its own actions), or
replied to. Dismiss and act-on run on the agent loop's
confirmation (this tool is ``write``). A reply is only sent after
the double-confirmation for sending — the query must say
"confirm" (or the agent loop must have marked the call
confirmed) — and the reply text must be the user's own words in
the query. The nonce-per-reply flow lives in
:mod:`peter.pairing.notify` (``propose_reply`` /
``confirm_reply``) for callers that drive it across turns.
"""

from __future__ import annotations

import re

from ..android.link import get_link
from .registry import Tool, register


def _confirmed(ctx, query: str) -> bool:
    return "confirm" in (query or "").lower() or bool(
        getattr(ctx, "agent_confirmed", False))


def _match_notification(ctx, hub, fragment: str):
    """Find one inbox notification by title fragment or message id.

    Returns ``(note, error)`` — error when nothing matches or when
    the fragment matches more than one notification.
    """
    fragment = (fragment or "").strip().lower()
    if not fragment:
        return None, "say which notification, e.g. 'dismiss notification Study session'."
    matches = [n for n in hub.unread()
               if fragment in n.title.lower() or fragment == n.msg_id.lower()]
    if not matches:
        return None, f"No notification matching {fragment!r} in the inbox."
    if len(matches) > 1:
        return None, (
            f"{fragment!r} matches {len(matches)} notifications — "
            "be more specific."
        )
    return matches[0], ""


def _device_notifications_handler(ctx, query):
    link = get_link(ctx)
    if link is None or not link.connected:
        ctx.say(
            "No phone is paired and connected right now. Pair your phone "
            "first (python main.py pairing request), then ask again."
        )
        return
    hub = link.notifications
    low = (query or "").strip().lower()
    # Dismiss / act-on / reply match on the original query (case
    # preserved) so titles, action labels and reply text keep the
    # user's own casing; the match itself is case-insensitive.
    match = re.search(r"dismiss notification\s+(.+)", query or "",
                      flags=re.IGNORECASE)
    if match:
        note, error = _match_notification(ctx, hub, match.group(1).strip())
        if note is None:
            ctx.say(error)
            return
        result = hub.dismiss(note.msg_id)
        if result.get("ok"):
            ctx.say(f"Dismissed notification: {note.title}.")
        else:
            ctx.say(f"Could not dismiss it: {result.get('reason')}")
        return

    match = re.search(
        r"act on notification\s+(.+?)\s+action\s+(.+)", query or "",
        flags=re.IGNORECASE)
    if match:
        note, error = _match_notification(ctx, hub, match.group(1).strip())
        if note is None:
            ctx.say(error)
            return
        result = hub.act_on(note.msg_id, match.group(2).strip())
        if result.get("ok"):
            ctx.say(
                f"Asked your phone to tap {result['action']!r} on "
                f"{note.title}.")
        else:
            ctx.say(f"Could not act on it: {result.get('reason')}")
        return
    if "act on notification" in low:
        note, error = _match_notification(
            ctx, hub, low.split("act on notification", 1)[1].strip())
        if note is None:
            ctx.say(error)
            return
        if note.actions:
            ctx.say(
                f"{note.title!r} offers these actions: "
                f"{', '.join(note.actions)}. Say 'act on notification "
                f"{note.title} action <one of them>'."
            )
        else:
            ctx.say(f"{note.title!r} offers no actions to tap.")
        return

    match = re.search(
        r"reply to notification\s+(.+?)\s+with\s+(.+)", query or "",
        flags=re.IGNORECASE)
    if match:
        note, error = _match_notification(ctx, hub, match.group(1).strip())
        if note is None:
            ctx.say(error)
            return
        text = match.group(2).strip()
        # Strip a trailing "confirm" from the reply text itself.
        text = re.sub(r"\s+confirm\s*$", "", text, flags=re.IGNORECASE)
        if not _confirmed(ctx, query):
            ctx.say(
                f"Reply to {note.title!r} with {text!r}? Say it again "
                "with 'confirm' and I will send it."
            )
            return
        result = hub.send_reply(note.msg_id, text)
        if result.get("ok"):
            ctx.say(f"Replied to {note.title}: {text!r}.")
        else:
            ctx.say(f"Could not reply: {result.get('reason')}")
        return

    match = re.search(r"send notification to my phone\s+(.+)",
                      query or "", flags=re.IGNORECASE)
    if match:
        note = hub.send("info", match.group(1).strip())
        ctx.say(f"Notification sent to your phone: {note.title}.")
        return
    unread = hub.unread()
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
        description="Cross-device notifications with the paired phone: send, list, dismiss, act on, reply",
        keywords=("send notification to my phone", "notifications from my phone",
                  "my phone notifications", "dismiss notification",
                  "reply to notification", "act on notification",
                  "notification"),
        examples=("send notification to my phone Dinner is ready",
                  "notifications from my phone",
                  "dismiss notification Study session",
                  "reply to notification Study session with On my way confirm"),
        permissions=("write", "network"),
        handler=_device_notifications_handler,
    )
)

__all__ = ["TOOL"]
