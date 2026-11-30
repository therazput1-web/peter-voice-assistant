"""Tool: diary — Today's diary summary (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import diary_today
from .registry import Tool, register


TOOL = register(
    Tool(
        name='diary',
        description="Today's diary summary",
        keywords=('diary', 'din ka summary', 'day summary', 'aaj ka diary'),
        examples=('aaj ka diary',),
        permissions=('read',),
        handler=diary_today,
    )
)

__all__ = ["TOOL"]
