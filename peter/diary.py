"""Daily diary (v3.4.0).

"aaj ka diary" / "din ka summary" speaks the day back to the user from
what Peter already knows locally: today's expenses, completed
Pomodoros, reminders that fired, and habits done. Everything is read
from local-only files on this device — nothing is uploaded anywhere.
"""

from __future__ import annotations

import datetime

from .deadlines import upcoming_deadlines
from .expenses import EXPENSES_FILE, expenses_on, total
from .features import load_json_file
from .habits import HABITS_FILE, done_on, list_habits
from .study import STUDY_FILE, pomodoros_today


def build_diary(project_root: str, today: datetime.date | None = None) -> dict:
    """Today's diary numbers, ready to be spoken.

    Returns {"date", "expenses_today", "expense_count", "pomodoros",
    "reminders_fired", "habits_done", "habits_total",
    "deadlines_soon": [{"subject", "date"}]}.
    """
    import os

    today = today or datetime.date.today()
    expenses_path = os.path.join(project_root, EXPENSES_FILE)
    today_expenses = expenses_on(expenses_path, today)
    schedules = load_json_file(os.path.join(project_root, "schedules.json"))
    fired = 0
    if isinstance(schedules, list):
        fired = sum(
            1
            for entry in schedules
            if isinstance(entry, dict)
            and entry.get("last_fired") == today.isoformat()
        )
    habits_path = os.path.join(project_root, HABITS_FILE)
    return {
        "date": today.isoformat(),
        "expenses_today": total(today_expenses),
        "expense_count": len(today_expenses),
        "pomodoros": pomodoros_today(os.path.join(project_root, STUDY_FILE), today),
        "reminders_fired": fired,
        "habits_done": done_on(habits_path, today),
        "habits_total": len(list_habits(habits_path)),
        "deadlines_soon": upcoming_deadlines(
            os.path.join(project_root, "deadlines.json"), days=3, today=today
        ),
    }
