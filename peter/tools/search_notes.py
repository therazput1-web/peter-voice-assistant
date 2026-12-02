"""Tool: search_notes — Search your notes (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import search_my_notes
from .registry import Tool, register

TOOL = register(
    Tool(
        name='search_notes',
        description='Search your notes',
        keywords=('find in my notes', 'search my notes', 'search notes',
                  'mere notes'),
        examples=('search my notes for DBMS',),
        permissions=('read',),
        handler=search_my_notes,
    )
)

__all__ = ["TOOL"]
