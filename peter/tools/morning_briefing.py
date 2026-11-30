"""Tool: morning_briefing — Morning briefing for today (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import morning_briefing
from .registry import Tool, register


TOOL = register(
    Tool(
        name='morning_briefing',
        description='Morning briefing for today',
        keywords=('morning briefing', 'briefing', 'my briefing', 'aaj ka plan'),
        examples=('morning briefing',),
        permissions=('read',),
        handler=morning_briefing,
    )
)

__all__ = ["TOOL"]
