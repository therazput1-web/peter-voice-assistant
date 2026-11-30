"""Tool: habit_add — Add a habit to track (Phase 2, A2.2).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the confidence router can score it.
Permissions are enforced by the agent loop (Phase 2, A2.1/A2.4):
``write``/``sensitive`` tools need confirmation, ``read`` tools do not.

Keywords are phrases, not the bare word "habit": the bare word
scored 0.9 in short queries and tied with the "habit list" phrase
of ``habits_list``, so "meri habit list dikhao" abstained instead
of routing. The legacy keyword router still claims bare "habit"
queries, so nothing stops working.
"""

from __future__ import annotations

from ..skills import habit_add
from .registry import Tool, register


TOOL = register(
    Tool(
        name='habit_add',
        description='Add a habit to track',
        keywords=('habit add', 'add habit', 'new habit', 'aadat'),
        examples=('habit exercise add karo',),
        permissions=('read', 'write'),
        handler=habit_add,
    )
)

__all__ = ["TOOL"]
