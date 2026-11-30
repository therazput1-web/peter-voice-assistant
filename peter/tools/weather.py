"""Tool: weather — Current weather for a city (no API key needed) (Phase 1, F1.10).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the router can score it.
"""

from __future__ import annotations

from ..skills import weather
from .registry import Tool, register

TOOL = register(
    Tool(
        name='weather',
        description='Current weather for a city (no API key needed)',
        keywords=('weather', 'mausam'),
        examples=('weather in Delhi',),
        permissions=('read', 'network'),
        handler=weather,
    )
)

__all__ = ["TOOL"]
