"""Tool: wiki — Look something up on Wikipedia (Phase 1, F1.10).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the router can score it.
"""

from __future__ import annotations

from ..skills import wiki
from .registry import Tool, register

TOOL = register(
    Tool(
        name='wiki',
        description='Look something up on Wikipedia',
        keywords=('wikipedia', 'who is', 'what is', 'who wrote', 'who was'),
        examples=('wikipedia APJ Abdul Kalam',),
        permissions=('read', 'network'),
        handler=wiki,
    )
)

__all__ = ["TOOL"]
