"""Tool: coding — HTML pages, PDFs, system monitor, VS Code (Phase 2, A2.9).

One file per tool: schema + handler. The handler parses the small
voice forms ("create html page <title>", "make a pdf <title>",
"system monitor", "open in vscode <path>") and calls
``peter.coding`` — the real implementation, guarded by the sandbox.
"""

from __future__ import annotations

import re

from .. import coding as _coding
from .registry import Tool, register


def _coding_handler(ctx, query):
    low = (query or "").strip().lower()
    match = re.search(r"(?:create html page|html page)\s+(.+)", low)
    if match:
        result = _coding.create_html_page(match.group(1).strip())
        ctx.say(
            f"HTML page saved to {result['path']}."
            if result["ok"]
            else f"Could not create the page: {result['error']}"
        )
        return
    match = re.search(r"(?:make a pdf|generate pdf|create pdf)\s+(.+)", low)
    if match:
        result = _coding.generate_pdf(match.group(1).strip())
        ctx.say(
            f"PDF saved to {result['path']}."
            if result["ok"]
            else f"Could not create the PDF: {result['error']}"
        )
        return
    if "system monitor" in low or "system status" in low:
        result = _coding.system_monitor()
        if not result["ok"]:
            ctx.say(f"Could not read system status: {result['error']}")
            return
        battery = (
            f", battery {result['battery_percent']}%"
            if result["battery_percent"] is not None
            else ""
        )
        ctx.say(
            f"CPU {result['cpu_percent']}%, memory "
            f"{result['memory_percent']}%, disk "
            f"{result['disk_percent']}%{battery}."
        )
        return
    match = re.search(r"(?:open in vscode|vs code|vscode)\s+(.+)", low)
    if match:
        result = _coding.vscode_open(match.group(1).strip())
        ctx.say(
            f"Opened {result['path']} in VS Code."
            if result["ok"]
            else result["error"]
        )
        return
    if "clipboard" in low:
        result = _coding.clipboard_get()
        if not result["ok"]:
            ctx.say(f"Clipboard is not available: {result['error']}")
            return
        text = (result.get("text") or "").strip()
        ctx.say(f"Clipboard says: {text[:200]}" if text else "Clipboard is empty.")
        return
    ctx.say("Say 'create html page' with a title, 'make a pdf' with a "
            "title, 'system monitor', or 'open in vscode' with a file.")


TOOL = register(
    Tool(
        name="coding",
        description="Coding agent: HTML pages, PDFs, system monitor, VS Code, clipboard",
        keywords=("create html", "make a pdf", "generate pdf", "html page",
                  "system monitor", "clipboard", "open in vscode", "vs code"),
        examples=("create html page shopping list", "make a pdf notes",
                  "system monitor"),
        permissions=("read", "write", "execute"),
        handler=_coding_handler,
    )
)

__all__ = ["TOOL"]
