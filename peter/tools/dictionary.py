"""Tool: dictionary — Meaning of a word (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import dictionary
from .registry import Tool, register


TOOL = register(
    Tool(
        name='dictionary',
        description='Meaning of a word',
        keywords=('meaning of', 'define', 'dictionary'),
        examples=('meaning of serendipity',),
        permissions=('read', 'network'),
        handler=dictionary,
    )
)

__all__ = ["TOOL"]
