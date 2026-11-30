"""Tool: deadline_add — Store an assignment deadline (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import deadline_add
from .registry import Tool, register


TOOL = register(
    Tool(
        name='deadline_add',
        description='Store an assignment deadline',
        keywords=('assignment', 'deadline', 'yaad rakhna'),
        examples=('assignment DBMS 10 December yaad rakhna',),
        permissions=('read', 'write'),
        handler=deadline_add,
    )
)

__all__ = ["TOOL"]
