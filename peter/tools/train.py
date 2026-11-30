"""Tool: train — Train / PNR live status (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import train_status
from .registry import Tool, register


TOOL = register(
    Tool(
        name='train',
        description='Train / PNR live status',
        keywords=('train', 'pnr', 'meri train', 'my train'),
        examples=('train status',),
        permissions=('read', 'network'),
        handler=train_status,
    )
)

__all__ = ["TOOL"]
