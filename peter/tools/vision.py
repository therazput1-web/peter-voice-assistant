"""Tool: vision — describe the screen, propose actions (Phase 3, 3B.7).

"Describe screen" turns the visible state (window titles,
screenshot, OCR when Tesseract exists) into words; "propose
actions for <goal>" suggests safe next steps. Read-only: it never
acts on the screen. The limits are always stated: window titles
only, secure windows are never read, and close/kill/password
actions are never proposed.
"""

from __future__ import annotations

import re

from ..computer import vision as _vision
from .registry import Tool, register


def _vision_handler(ctx, query):
    low = (query or "").strip().lower()
    match = re.search(r"propose actions?\s+(?:for\s+)?(.+)", low)
    if match:
        result = _vision.propose_actions(match.group(1).strip())
        if not result.get("ok"):
            ctx.say(f"{result.get('error')}")
            return
        proposals = result.get("proposals", [])
        ctx.say("I suggest: " + "; ".join(
            f"{p['tool']} {p['args']} ({p['why']})" for p in proposals) + ".")
        return
    if "describe screen" in low or "what is on my screen" in low \
            or "what is on the screen" in low:
        result = _vision.describe_screen(ocr="with text" in low)
        ctx.say(result["description"])
        if result.get("ocr_text"):
            ctx.say(f"Text on screen: {result['ocr_text'][:300]}")
        return
    ctx.say("Say 'describe screen' or 'propose actions for' with a goal.")


TOOL = register(
    Tool(
        name="vision",
        description="Visual understanding: describe the screen, propose safe actions",
        keywords=("describe screen", "describe my screen",
                  "what is on my screen",
                  "what is on the screen", "propose actions",
                  "what should i do"),
        examples=("describe screen", "propose actions for open my notes"),
        permissions=("read",),
        handler=_vision_handler,
    )
)

__all__ = ["TOOL"]
