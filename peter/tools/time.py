"""Tool: time — Tell the current time (Phase 1, F1.10).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the router can score it.
"""

from __future__ import annotations

from ..skills import tell_time
from .registry import Tool, register


def _time_handler(ctx, query):
    """Local time, or the time in a named city.

    ``tell_time`` only knows local time; "time in London" is an
    extras handler (real zoneinfo math). The router claims the
    query first, so this dispatcher sends city-time there.
    """
    from .. import extras

    handler = extras.find_handler(query)
    if handler is not None and handler is not tell_time:
        handler(ctx, query)
        return
    tell_time(ctx, query)


TOOL = register(
    Tool(
        name='time',
        description='Tell the current time',
        keywords=('what is the time', 'what time is it', 'time', 'samay',
                  # Hinglish time words: "ghadi" (watch/clock) and
                  # "waqt" (time) name the time tool as surely as
                  # "samay" does — without them the as-spoken query
                  # only matches after normalisation, and "ghadi"
                  # used to fuzzy-correct to "gaadi" (train).
                  'ghadi', 'waqt'),
        examples=('what is the time',),
        permissions=('read',),
        handler=_time_handler,
    )
)

__all__ = ["TOOL"]
