"""Tool: deadlines_list — List upcoming deadlines (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import deadline_list
from .registry import Tool, register


TOOL = register(
    Tool(
        name='deadlines_list',
        description='List upcoming deadlines',
        keywords=('my deadlines', 'upcoming deadlines', 'deadlines list'),
        examples=('my deadlines',),
        permissions=('read',),
        handler=deadline_list,
    )
)

__all__ = ["TOOL"]
