"""Tool: clipboard_sync — universal clipboard sync (Phase 5, 3D.23).

Share text with the paired phone's clipboard, read what the
phone shared back, or clear the shared clipboard. Rides the
authenticated, encrypted channel; the sync protocol dedups and
orders messages and verifies a hash of the text. The shared
clipboard here is the synced text — the OS clipboard wiring
(Win32 on the laptop, Termux:API on the phone) is platform work
that reads/writes this same shared text.
"""

from __future__ import annotations

import re

from ..android.link import get_link
from .registry import Tool, register


def _clipboard_sync_handler(ctx, query):
    link = get_link(ctx)
    if link is None or not link.connected:
        ctx.say(
            "No phone is paired and connected right now. Pair your phone "
            "first (python main.py pairing request), then ask again."
        )
        return
    low = (query or "").strip().lower()
    if "clear" in low:
        link.clipboard.send_clear()
        ctx.say("Shared clipboard cleared on both devices.")
        return
    match = re.search(r"share clipboard\s+(.+)", low)
    if match:
        text = match.group(1).strip()
        link.clipboard.send_text(text)
        ctx.say("Shared with your phone's clipboard.")
        return
    text = link.clipboard.current_text
    ctx.say(
        f"Shared clipboard: {text[:300]}"
        if text else "The shared clipboard is empty."
    )


TOOL = register(
    Tool(
        name="clipboard_sync",
        description="Universal clipboard sync with the paired phone",
        keywords=("share clipboard", "shared clipboard", "clear shared clipboard"),
        examples=("share clipboard https://example.com",
                  "shared clipboard"),
        permissions=("write", "network"),
        handler=_clipboard_sync_handler,
    )
)

__all__ = ["TOOL"]
