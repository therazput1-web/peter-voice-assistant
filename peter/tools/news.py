"""Tool: news — Latest news headlines (no key needed) (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import news
from .registry import Tool, register


TOOL = register(
    Tool(
        name='news',
        description='Latest news headlines (no key needed)',
        # "what is happening" is a news question, not a wiki
        # lookup: without it "what is happening today" (fc78)
        # matched only wiki's "what is" and fell through to a
        # generic LLM reply. The phrase scores 0.9 like wiki's
        # "what is", and the tie-break (name order) puts news
        # first. PETER 6.0 Phase 5.
        keywords=('news', 'headlines', 'what is happening',
                  "what's happening"),
        examples=('latest news',),
        permissions=('read', 'network'),
        handler=news,
    )
)

__all__ = ["TOOL"]
