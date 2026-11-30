"""Tool: change_voice — Switch to another installed voice (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import change_voice
from .registry import Tool, register


TOOL = register(
    Tool(
        name='change_voice',
        description='Switch to another installed voice',
        keywords=('change your voice', 'change voice', 'next voice'),
        examples=('change voice',),
        permissions=('read', 'write'),
        handler=change_voice,
    )
)

__all__ = ["TOOL"]
