"""Tool: habits_list — List habits and streaks (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import habits_list
from .registry import Tool, register


TOOL = register(
    Tool(
        name='habits_list',
        description='List habits and streaks',
        keywords=('habit list', 'meri habit', 'my habits'),
        examples=('my habits',),
        permissions=('read',),
        handler=habits_list,
    )
)

__all__ = ["TOOL"]
