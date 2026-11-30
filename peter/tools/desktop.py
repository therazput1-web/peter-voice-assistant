"""Tool: desktop — read-only desktop state (Phase 3, 3B.6).

Lists open windows and reports what desktop control can do in
this environment. Read-only: it never acts, so it runs without
confirmation. Anything that changes the desktop lives in
``desktop_control``.
"""

from __future__ import annotations

from ..computer import desktop as _desktop
from .registry import Tool, register


def _desktop_handler(ctx, query):
    low = (query or "").strip().lower()
    if "status" in low or "can you control" in low or "available" in low:
        status = _desktop.desktop_status()
        if status["available"]:
            ctx.say(
                "Desktop control is available on "
                f"{status['platform']}: keyboard backend "
                f"{status['keyboard_backend'] or 'none'}, window backend "
                f"{status['window_backend'] or 'none'}."
            )
        else:
            ctx.say(
                "Desktop control is not available here: "
                + "; ".join(status["reasons"])
                + "."
            )
        return
    result = _desktop.list_windows()
    if not result.get("ok"):
        ctx.say(f"I can't list windows: {result.get('error')}")
        return
    windows = result.get("windows", [])
    if not windows:
        ctx.say("No windows are open.")
        return
    titles = "; ".join(w["title"] for w in windows)
    ctx.say(f"Open windows: {titles}.")


TOOL = register(
    Tool(
        name="desktop",
        description="Desktop state: list open windows, desktop availability",
        keywords=("list windows", "what windows are open", "show windows",
                  "desktop status", "desktop available"),
        examples=("list windows", "desktop status"),
        permissions=("read",),
        handler=_desktop_handler,
    )
)

__all__ = ["TOOL"]
