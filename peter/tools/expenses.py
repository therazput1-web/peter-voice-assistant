"""Tool: expenses — Record and report expenses (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import expenses_handler
from .registry import Tool, register


TOOL = register(
    Tool(
        name='expenses',
        description='Record and report expenses',
        keywords=('kharcha', 'expense', 'spent'),
        examples=('100 rupees kharcha chai',),
        permissions=('read', 'write'),
        handler=expenses_handler,
    )
)

__all__ = ["TOOL"]
