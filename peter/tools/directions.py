"""Tool: directions — Google Maps directions to a place (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import directions
from .registry import Tool, register


TOOL = register(
    Tool(
        name='directions',
        description='Google Maps directions to a place',
        keywords=('directions to', 'directions'),
        examples=('directions to Delhi',),
        permissions=('read', 'network'),
        handler=directions,
    )
)

__all__ = ["TOOL"]
