"""Tool: about_user — Answer questions about the user from their profile (Phase 1, F1.10).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the router can score it.
"""

from __future__ import annotations

from ..skills import about_user
from .registry import Tool, register

TOOL = register(
    Tool(
        name='about_user',
        description='Answer questions about the user from their profile',
        keywords=('mera naam', 'my name', 'who am i', 'tell me about me', 'about me'),
        examples=('what is my name',),
        permissions=('read',),
        handler=about_user,
    )
)

__all__ = ["TOOL"]
