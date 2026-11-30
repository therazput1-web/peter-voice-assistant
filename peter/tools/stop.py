"""Tool: stop — Exit Peter (Phase 1, F1.10).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the router can score it.
"""

from __future__ import annotations

from ..skills import stop
from .registry import Tool, register

TOOL = register(
    Tool(
        name='stop',
        description='Exit Peter',
        keywords=('stop', 'bye', 'good night', 'goodnight', 'exit', 'quit'),
        examples=('bye',),
        permissions=('read',),
        handler=stop,
    )
)

__all__ = ["TOOL"]
