"""Tool: help — List everything Peter can do (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import help_command
from .registry import Tool, register


TOOL = register(
    Tool(
        name='help',
        description='List everything Peter can do',
        keywords=('what can you do', 'help', 'show commands', 'list commands'),
        examples=('what can you do',),
        permissions=('read',),
        handler=help_command,
    )
)

__all__ = ["TOOL"]
