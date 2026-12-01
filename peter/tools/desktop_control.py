"""Tool: desktop_control — act on the desktop (Phase 3, 3B.6/G20).

Focus windows, type, press keys, click, launch apps, list
processes. This tool is ``write``: the agent loop only runs it
after the user's explicit confirmation (Phase 2, A2.4), and the
destructive actions — close a window, kill a process — need that
confirmation *again* inside the handler: they run only when the
query says "confirm" or the agent loop marked the call confirmed
(``ctx.agent_confirmed``). On a headless machine every action
reports "not available" honestly instead of pretending it ran.
"""

from __future__ import annotations

import re

from ..computer import desktop as _desktop
from .registry import Tool, register


def _confirmed(ctx, query: str) -> bool:
    return "confirm" in (query or "").lower() or bool(
        getattr(ctx, "agent_confirmed", False))


def _desktop_control_handler(ctx, query):
    low = (query or "").strip().lower()
    match = re.search(r"focus window\s+(.+)", low)
    if match:
        result = _desktop.focus_window(match.group(1).strip())
        ctx.say(
            f"Focused window '{result['title']}'."
            if result.get("ok")
            else f"Could not focus a window: {result.get('error')}"
        )
        return
    match = re.search(r"close window\s+(.+)", low)
    if match:
        title = match.group(1).replace("confirm", "").strip()
        if not _confirmed(ctx, query):
            ctx.say(
                f"To close a window matching '{title}', say "
                f"'close window {title} confirm'."
            )
            return
        result = _desktop.close_window(title, confirm=True)
        ctx.say(
            f"Closed window '{result['title']}'."
            if result.get("ok")
            else f"Could not close a window: {result.get('error')}"
        )
        return
    match = re.search(r"launch\s+(?:app\s+)?(.+)", low)
    if match and "launch" in low:
        result = _desktop.launch_app(match.group(1).strip())
        ctx.say(
            f"Launched {result['app']} (pid {result['pid']})."
            if result.get("ok")
            else f"Could not launch it: {result.get('error')}"
        )
        return
    match = re.search(r"kill process\s+(\d+)", low)
    if match:
        pid = int(match.group(1))
        if not _confirmed(ctx, query):
            ctx.say(
                f"To terminate process {pid}, say "
                f"'kill process {pid} confirm'."
            )
            return
        result = _desktop.kill_process(pid, confirm=True)
        ctx.say(
            f"Terminated process {pid} ({result.get('name', '')})."
            if result.get("ok")
            else f"Could not terminate process {pid}: {result.get('error')}"
        )
        return
    if "list processes" in low or "show processes" in low:
        result = _desktop.list_processes()
        if not result.get("ok"):
            ctx.say(f"I can't list processes: {result.get('error')}")
            return
        processes = result.get("processes", [])[:10]
        if not processes:
            ctx.say("No processes are running.")
            return
        ctx.say("Processes: " + "; ".join(
            f"{p['name']} ({p['pid']})" for p in processes) + ".")
        return
    match = re.search(r"type\s+(.+)", low)
    if match:
        result = _desktop.type_text(match.group(1))
        ctx.say(
            f"Typed {result['typed_chars']} characters."
            if result.get("ok")
            else f"Could not type: {result.get('error')}"
        )
        return
    match = re.search(r"press\s+(?:key\s+)?(\w+)", low)
    if match:
        result = _desktop.press_key(match.group(1))
        ctx.say(
            f"Pressed {result['key']}."
            if result.get("ok")
            else f"Could not press a key: {result.get('error')}"
        )
        return
    match = re.search(r"click(?:\s+at)?\s+(\d+)\s+(\d+)", low)
    if match:
        result = _desktop.click(int(match.group(1)), int(match.group(2)))
        ctx.say(
            f"Clicked at {result['x']}, {result['y']}."
            if result.get("ok")
            else f"Could not click: {result.get('error')}"
        )
        return
    match = re.search(r"move mouse(?:\s+to)?\s+(\d+)\s+(\d+)", low)
    if match:
        result = _desktop.move_mouse(int(match.group(1)), int(match.group(2)))
        ctx.say(
            f"Moved the mouse to {result['x']}, {result['y']}."
            if result.get("ok")
            else f"Could not move the mouse: {result.get('error')}"
        )
        return
    ctx.say("Say 'focus window' with a title, 'type' with text, 'press' "
            "with a key, 'click' with coordinates, 'launch' with an app, "
            "or 'list processes'.")


TOOL = register(
    Tool(
        name="desktop_control",
        description="Desktop control: focus/type/press/click, launch apps, processes",
        keywords=("focus window", "close window", "launch app", "launch",
                  "kill process", "list processes", "type text",
                  "press key", "click at", "move mouse"),
        examples=("focus window notes", "launch firefox",
                  "list processes"),
        permissions=("read", "write", "execute"),
        handler=_desktop_control_handler,
    )
)

__all__ = ["TOOL"]
