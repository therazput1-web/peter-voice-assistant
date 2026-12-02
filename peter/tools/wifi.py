"""Tool: wifi — Which Wi-Fi network you are on (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import wifi_status
from .registry import Tool, register

TOOL = register(
    Tool(
        name='wifi',
        description='Which Wi-Fi network you are on',
        keywords=('which wifi', 'wifi am i on', 'wifi status', 'wifi ka status'),
        examples=('which wifi am i on',),
        permissions=('read',),
        handler=wifi_status,
    )
)

__all__ = ["TOOL"]
