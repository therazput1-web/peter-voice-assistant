"""Tool: system_status — System status and battery (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import system_status
from .registry import Tool, register


TOOL = register(
    Tool(
        name='system_status',
        description='System status and battery',
        keywords=('system status', 'battery'),
        examples=('system status',),
        permissions=('read',),
        handler=system_status,
    )
)

__all__ = ["TOOL"]
