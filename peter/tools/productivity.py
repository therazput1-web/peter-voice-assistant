"""Tool: productivity_report — Productivity Reports (Phase 6, G10).

Real counts from ``peter.db`` over the last 7 days (30 when the
query says "month"): study minutes, deadlines, reminders, habits
and goal progress. No numbers are estimated — a missing table
counts as zero.
"""

from __future__ import annotations

from ..proactive.service import ProactiveService
from .registry import Tool, register


def _productivity_handler(ctx, query):
    service = ProactiveService(
        store=getattr(ctx, "store", None),
        project_root=getattr(ctx, "project_root", None),
        history_path=getattr(ctx, "history_path", None),
    )
    days = 30 if "month" in (query or "").lower() else 7
    ctx.say(service.productivity_text(days=days))


TOOL = register(
    Tool(
        name="productivity_report",
        description="Productivity report: study time, deadlines, reminders, habits and goals over the last week",
        keywords=("productivity report", "how productive was i",
                  "weekly report", "my productivity"),
        examples=("productivity report",),
        permissions=("read",),
        handler=_productivity_handler,
    )
)

__all__ = ["TOOL"]
