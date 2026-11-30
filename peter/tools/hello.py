"""Tool: hello — Greet Peter (Phase 1, F1.10).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the router can score it.
"""

from __future__ import annotations

from ..skills import hello
from .registry import Tool, register

TOOL = register(
    Tool(
        name='hello',
        description='Greet Peter',
        keywords=('hello', 'hi peter', 'namaste', 'hey peter'),
        examples=('hello',),
        permissions=('read',),
        handler=hello,
    )
)

__all__ = ["TOOL"]
