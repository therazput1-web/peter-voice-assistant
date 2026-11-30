"""Tool: reminders — List daily reminders (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import list_reminders
from .registry import Tool, register


TOOL = register(
    Tool(
        name='reminders',
        description='List daily reminders',
        keywords=('show my reminders', 'list my reminders', 'my reminders'),
        examples=('show my reminders',),
        permissions=('read',),
        handler=list_reminders,
    )
)

__all__ = ["TOOL"]
