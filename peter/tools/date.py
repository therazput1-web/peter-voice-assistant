"""Tool: date — Tell today's date (Phase 1, F1.10).

One file per tool: schema + handler. The handler is the existing
``peter.skills`` implementation — this module only declares it, so
behaviour is unchanged while the router can score it.

The handler wrapper below forwards exam-date questions to the exam
countdown: the router scores the bare word "date" (0.9), so "my exam
date" claims this tool before the legacy router ever sees it, and the
legacy-shadow rule only fires on phrase keywords. A query that names
the exam is an exam-countdown question, not a calendar question, so
it is sent to ``exam_countdown_handler`` instead of answering with
today's date. Same dispatcher shape as ``peter/tools/time.py``
(city-time goes to extras) and ``peter/tools/good_morning.py``
(translate requests go to the translate skill).
"""

from __future__ import annotations

from ..skills import tell_date
from .registry import Tool, register


def _date_handler(ctx, query):
    """Today's date — unless the query asks for the EXAM date.

    "my exam date" / "what is my exam date" (benchmark rw38/rw39)
    must reach the exam countdown and its "exam" answer, not the
    calendar date. The bare "exam date" / "exam on ..." forms keep
    their legacy ``exam_set`` behaviour (this wrapper only fires on
    queries that also name the exam, which the date tool only ever
    sees via the "date" keyword).
    """
    if "exam" in (query or "").lower():
        from ..skills_study import exam_countdown_handler

        exam_countdown_handler(ctx, query)
        return
    tell_date(ctx, query)


TOOL = register(
    Tool(
        name='date',
        description="Tell today's date",
        keywords=('what is the date', 'what day is it', 'date', 'day is it', 'din',
                  'tareekh'),
        examples=('what is the date',),
        permissions=('read',),
        handler=_date_handler,
    )
)

__all__ = ["TOOL"]
