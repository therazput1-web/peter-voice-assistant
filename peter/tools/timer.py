"""Tool: timer — Set a timer (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import set_timer
from .registry import Tool, register


TOOL = register(
    Tool(
        name='timer',
        description='Set a timer',
        keywords=('set a timer', 'set timer', 'timer for', 'timer'),
        examples=('set a timer for 5 minutes',),
        permissions=('read', 'write'),
        handler=set_timer,
    )
)

__all__ = ["TOOL"]
