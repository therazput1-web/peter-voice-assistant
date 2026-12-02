"""Tool: open_file — Open a file by name (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.
"""

from __future__ import annotations

from ..skills import open_file_by_name
from .registry import Tool, register

TOOL = register(
    Tool(
        name='open_file',
        description='Open a file by name',
        keywords=('open file', 'open the file', 'open folder', 'find file'),
        examples=('open file report',),
        permissions=('read',),
        handler=open_file_by_name,
    )
)

__all__ = ["TOOL"]
