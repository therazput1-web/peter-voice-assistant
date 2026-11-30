"""Proactive Intelligence (PETER 4.0, Phase 6, items 3E.29-3E.35).

Pure-logic modules that work only on data passed in by the caller:
no live calendar, email, location, or app access is built here, and
no file or network I/O happens in this package. The caller supplies
structured inputs (tasks, reminders, routine records, goals,
activity records) and gets back plans, due lists, learned patterns,
progress reports, and cited suggestions.

Submodules:
  ``planner``   — Daily AI Planner (3E.29).
  ``reminders`` — Smart Reminder Engine (3E.30); firing is delegated
                  to the durable scheduler (``peter.scheduler``).
  ``routines``  — Routine Learning (3E.31).
  ``context``   — Context Awareness + Predictive Suggestions
                  (3E.32, 3E.33); every suggestion cites its source.
  ``goals``     — Goal Tracking (3E.35); persistence schema only —
                  the Phase 6 coordinator adds the table to peter.db.
"""

from __future__ import annotations

__all__ = ["planner", "reminders", "routines", "context", "goals"]
