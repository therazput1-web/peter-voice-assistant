"""Tool: device_sync — encrypted laptop-phone sync (Phase 5, 3D.21).

"Sync with my phone" pushes this side's memories, expenses and
deadlines over the authenticated, encrypted paired channel and
reports what the phone applied. Merging is idempotent (a second
sync adds nothing), and credentials, tokens and private profile
files are never in a payload. Without a paired, connected phone
it says so instead of pretending to sync.
"""

from __future__ import annotations

import sqlite3

from ..android.link import get_link
from ..android.sync import DeviceSync
from ..pairing.channel import ChannelError
from .registry import Tool, register


def _device_sync_handler(ctx, query):
    link = get_link(ctx)
    if link is None or not link.connected:
        ctx.say(
            "No phone is paired and connected right now. Pair your phone "
            "first (python main.py pairing request), then ask again."
        )
        return
    low = (query or "").strip().lower()
    if "status" in low:
        ctx.say(
            f"Phone link is connected (session {link.session_id[:8]}…). "
            "Say 'sync with my phone' to sync now."
        )
        return
    sync = DeviceSync(
        link.channel, getattr(ctx, "store", None),
        project_root=getattr(ctx, "project_root", None),
        device_name="laptop",
    )
    try:
        reply = sync.push()
    except (ChannelError, sqlite3.Error, OSError, ValueError, AttributeError, TypeError) as exc:
        # Report, do not crash the turn.
        ctx.say(f"Sync failed: {exc}")
        return
    if not reply.get("ok"):
        ctx.say(f"Sync was refused: {reply.get('error')}")
        return
    applied = reply.get("applied") or {}
    ctx.say(
        "Synced with your phone: "
        + ", ".join(
            f"{count} {kind}" for kind, count in sorted(applied.items())
        )
        + f" applied, {reply.get('skipped', 0)} skipped as duplicates."
    )


TOOL = register(
    Tool(
        name="device_sync",
        description="Encrypted sync with the paired phone: memories, expenses, deadlines",
        keywords=("sync with my phone", "sync my phone", "device sync",
                  "phone sync status"),
        examples=("sync with my phone", "phone sync status"),
        permissions=("write", "network"),
        handler=_device_sync_handler,
    )
)

__all__ = ["TOOL"]
