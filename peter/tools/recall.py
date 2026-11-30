"""Tool: recall — Recall what Peter was taught (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import recall
from .registry import Tool, register


TOOL = register(
    Tool(
        name='recall',
        description='Recall what Peter was taught',
        keywords=('what do you remember', 'what did i tell you', 'recall'),
        examples=('what do you remember',),
        permissions=('read',),
        handler=recall,
    )
)

__all__ = ["TOOL"]
