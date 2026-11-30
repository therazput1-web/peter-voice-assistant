"""Tool: joke — Tell a joke (Phase 1, F1.10).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the router can score it.
"""

from __future__ import annotations

from ..skills import joke
from .registry import Tool, register

TOOL = register(
    Tool(
        name='joke',
        description='Tell a joke',
        keywords=('tell me a joke', 'joke', 'mazaak'),
        examples=('tell me a joke',),
        permissions=('read',),
        handler=joke,
    )
)

__all__ = ["TOOL"]
