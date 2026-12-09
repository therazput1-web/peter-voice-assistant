"""Tool: good_morning — Good-morning routine (PETER 6.0 Phase 7).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the router can score it. (Phase 6 left
ms75/ms76 open precisely because no registry tool existed for the
greeting: the loop could not place the "good morning" clause.)

The handler wrapper below forwards translation requests to the
translate skill: the router scores the phrase "good morning" (0.9)
above the bare word "translate" (0.6 in a 5-word query), so
"translate good morning to hindi" claims this tool first — the same
phrase-shadows-translate shape the hello and morning_briefing tools
already have. A query that names translate is a translation request,
not a greeting, so it is sent to the translate skill instead of
running the briefing. Same dispatcher shape as
``peter/tools/time.py`` (city-time goes to extras) and
``peter/tools/date.py`` (exam-date goes to the exam countdown).
"""

from __future__ import annotations

from ..skills import good_morning
from .registry import Tool, register


def _good_morning_handler(ctx, query):
    """Good-morning routine — unless the query asks to translate.

    ``translate good morning to hindi`` (benchmark tf04) must reach
    the translate skill and its graceful "could not reach the
    translation service" reply, not the morning briefing.
    """
    if "translate" in (query or "").lower():
        from ..skills import translate

        translate(ctx, query)
        return
    good_morning(ctx, query)


TOOL = register(
    Tool(
        name='good_morning',
        description='Good-morning routine: time, weather, news, reminders, classes',
        keywords=('good morning', 'suprabhat', 'shubh prabhat'),
        examples=('good morning',),
        permissions=('read',),
        handler=_good_morning_handler,
    )
)

__all__ = ["TOOL"]
