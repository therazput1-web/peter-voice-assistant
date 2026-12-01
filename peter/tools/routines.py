"""Tool: routines_learn — Routine Learning (Phase 6, 3E.31).

Surfaces patterns learned from the user's own stored command
history, with occurrence counts and confidence. Nothing is
reported below the minimum occurrence threshold — rare activity
is honestly "not enough data yet".
"""

from __future__ import annotations

from ..proactive.service import ProactiveService
from .registry import Tool, register


def _routines_handler(ctx, query):
    service = ProactiveService(
        store=getattr(ctx, "store", None),
        project_root=getattr(ctx, "project_root", None),
        history_path=getattr(ctx, "history_path", None),
    )
    ctx.say(service.routines_text())


TOOL = register(
    Tool(
        name="routines_learn",
        description="Routine learning: patterns learned from your repeated activity, with confidence",
        keywords=("my routines", "learned routines", "what are my routines",
                  "routine learning"),
        examples=("what are my routines",),
        permissions=("read",),
        handler=_routines_handler,
    )
)

__all__ = ["TOOL"]
