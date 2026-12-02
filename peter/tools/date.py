"""Tool: date — Tell today's date (Phase 1, F1.10).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the router can score it.
"""

from __future__ import annotations

from ..skills import tell_date
from .registry import Tool, register

TOOL = register(
    Tool(
        name='date',
        description="Tell today's date",
        keywords=('what is the date', 'what day is it', 'date', 'day is it', 'din',
                  'tareekh'),
        examples=('what is the date',),
        permissions=('read',),
        handler=tell_date,
    )
)

__all__ = ["TOOL"]
