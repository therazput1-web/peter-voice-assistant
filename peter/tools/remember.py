"""Tool: remember — Teach Peter a fact about you (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import remember
from .registry import Tool, register


TOOL = register(
    Tool(
        name='remember',
        description='Teach Peter a fact about you',
        keywords=('remember that', 'remember my', 'remember the'),
        examples=('remember that my favourite colour is blue',),
        permissions=('read', 'write'),
        handler=remember,
    )
)

__all__ = ["TOOL"]
