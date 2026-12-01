"""Tool: analytics — performance and token usage from the trace log (Phase 7, E7.12).

"performance analytics" reports turns, latency (mean/p50/p95) and
most-used tools from the per-turn trace log; "token usage" reports
token totals — summed only from turns that recorded token counts
(the current assistant does not record them, so the report says so
instead of estimating).
"""

from __future__ import annotations

from ..analytics import analytics, format_analytics
from .registry import Tool, register


def _handler(ctx, query):
    ctx.say(format_analytics(analytics()))


TOOL = register(
    Tool(
        name="analytics",
        description="Performance and token usage analytics from the trace log",
        keywords=("performance analytics", "token usage", "how fast is peter",
                  "my usage stats", "latency report"),
        examples=("performance analytics", "token usage"),
        permissions=("read",),
        handler=_handler,
    )
)

__all__ = ["TOOL"]
