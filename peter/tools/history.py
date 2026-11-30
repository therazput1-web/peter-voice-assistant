"""Tool: history — Show recent commands (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import show_history
from .registry import Tool, register


TOOL = register(
    Tool(
        name='history',
        description='Show recent commands',
        keywords=('show my history', 'my history', 'show history'),
        examples=('show my history',),
        permissions=('read',),
        handler=show_history,
    )
)

__all__ = ["TOOL"]
