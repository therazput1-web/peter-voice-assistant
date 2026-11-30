"""Tool: call — Call a contact by name (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import call_contact
from .registry import Tool, register


TOOL = register(
    Tool(
        name='call',
        description='Call a contact by name',
        keywords=('call', 'phone karo', 'call karo', 'ko call karo'),
        examples=('call mom',),
        permissions=('read', 'sensitive'),
        handler=call_contact,
    )
)

__all__ = ["TOOL"]
