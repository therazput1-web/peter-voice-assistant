"""Tool: speed_test — Measure download speed and ping (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import speed_test
from .registry import Tool, register


TOOL = register(
    Tool(
        name='speed_test',
        description='Measure download speed and ping',
        keywords=('check my internet speed', 'internet speed', 'speed test'),
        examples=('check my internet speed',),
        permissions=('read', 'network'),
        handler=speed_test,
    )
)

__all__ = ["TOOL"]
