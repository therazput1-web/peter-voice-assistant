"""Tool: introduce — Introduce Peter (Phase 1, F1.10).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the router can score it.
"""

from __future__ import annotations

from ..skills import introduce
from .registry import Tool, register

TOOL = register(
    Tool(
        name='introduce',
        description='Introduce Peter',
        keywords=('your name', 'who are you', 'about yourself', 'kaun ho', 'apna naam'),
        examples=('who are you',),
        permissions=('read',),
        handler=introduce,
    )
)

__all__ = ["TOOL"]
