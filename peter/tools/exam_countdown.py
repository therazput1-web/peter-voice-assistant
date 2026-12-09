"""Tool: exam_countdown — Days left until the exam (PETER 6.0 Phase 8).

One file per tool: schema + handler. The handler is the existing
``peter.skills_study`` implementation — this module only declares
it, so behaviour is unchanged while the router can score it.

Read-only (``read``): it reports the stored exam date and the days
left, and changes no state, so no confirmation or PIN gate applies
— the same read-only shape as ``peter/tools/deadlines_list.py``.

Keyword choice (deliberate, not an oversight): the tool claims
"exam countdown" and "what is my exam date". Two near-miss forms
are left out on purpose, because claiming them makes routing
WORSE, not better:

- "my exam date" ties 0.9/0.9 with the ``date`` tool's bare
  "date" in a 3-word query, and no router tie-break resolves
  phrase-vs-full-confidence-bare-word, so the router would
  abstain. The ``date`` tool's existing exam dispatch
  (``peter/tools/date.py``) already forwards that form to this
  same handler, so the reply is identical either way.
- "exam kitne din" ties 0.9/0.9 with the ``date`` tool's bare
  "din" for the same reason (verified: route abstains,
  ambiguous=True). The form still reaches this handler through
  the same ``date`` dispatch, unchanged from Phase 7.
- The bare "exam date" form is likewise left out: it is the
  legacy ``exam_set`` form (benchmark rw08, "exam on 15
  january"), and claiming it would steal the set flow.
"""

from __future__ import annotations

from ..skills_study import exam_countdown_handler
from .registry import Tool, register


TOOL = register(
    Tool(
        name='exam_countdown',
        description='Days left until the exam',
        keywords=('exam countdown', 'what is my exam date'),
        examples=('exam countdown',),
        permissions=('read',),
        handler=exam_countdown_handler,
    )
)

__all__ = ["TOOL"]
