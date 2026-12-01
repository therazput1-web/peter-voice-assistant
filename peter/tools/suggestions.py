"""Tool: suggestions — Predictive Suggestions (Phase 6, 3E.33).

Suggestions surface only when asked for (the default proactivity
mode is "on_request"). Every suggestion cites the activity record
it came from, so nothing is presented as a guess.
"""

from __future__ import annotations

from ..proactive.service import ProactiveService
from .registry import Tool, register


def _suggestions_handler(ctx, query):
    service = ProactiveService(
        store=getattr(ctx, "store", None),
        project_root=getattr(ctx, "project_root", None),
        history_path=getattr(ctx, "history_path", None),
    )
    ctx.say(service.suggestions_text())


TOOL = register(
    Tool(
        name="suggestions",
        description="Predictive suggestions: what to do next, each citing the activity it came from",
        keywords=("what should i do next", "suggest what to do",
                  "what is next", "any suggestions"),
        examples=("what should i do next",),
        permissions=("read",),
        handler=_suggestions_handler,
    )
)

__all__ = ["TOOL"]
