"""Tool: schedule_reminder — Set a daily reminder (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import schedule_reminder
from .registry import Tool, register


TOOL = register(
    Tool(
        name='schedule_reminder',
        description='Set a daily reminder',
        keywords=('remind me every day',),
        examples=('remind me every day at 8 am to drink water',),
        permissions=('read', 'write'),
        handler=schedule_reminder,
    )
)

__all__ = ["TOOL"]
