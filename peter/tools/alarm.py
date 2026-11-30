"""Tool: alarm — Set an alarm for a clock time (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import set_alarm
from .registry import Tool, register


TOOL = register(
    Tool(
        name='alarm',
        description='Set an alarm for a clock time',
        keywords=('set an alarm', 'set alarm', 'alarm for', 'alarm'),
        examples=('set an alarm for 6:30',),
        permissions=('read', 'write'),
        handler=set_alarm,
    )
)

__all__ = ["TOOL"]
