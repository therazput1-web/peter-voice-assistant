"""Proactive nudges (v3.4.0).

While Peter is running, a background checker (every ~30 seconds, voice
mode only) watches the timetable and deadlines and speaks at the
right moment: "kal exam hai, revise kar lo", "30 minute me class
hai", "parson assignment due hai". Nudges are cheap — pure date
arithmetic over local files — and the checker only runs while Peter
is running. "nudges band karo" turns them off; "nudges on" turns
them back on.

Each nudge is {"id", "key", ...params}; the caller keeps the set of
ids already spoken today so nothing repeats.
"""

from __future__ import annotations

import datetime

from .features import classes_today


def due_nudges(now: datetime.datetime, timetable: dict, deadlines: list,
               exam: dict | None = None) -> list[dict]:
    """Nudges due at ``now``.

    ``deadlines`` is a list of {"subject", "date"} (ISO strings).
    ``exam`` is {"subject", "date", "days_left"} or None.
    """
    nudges = []
    today = now.date()
    # Exam tomorrow: revise tonight.
    if exam and exam.get("days_left") == 1:
        nudges.append(
            {
                "id": f"exam-tomorrow-{exam.get('date')}",
                "key": "nudge_exam_tomorrow",
                "subject": exam.get("subject", "exam"),
            }
        )
    # Exam today.
    if exam and exam.get("days_left") == 0:
        nudges.append(
            {
                "id": f"exam-today-{exam.get('date')}",
                "key": "nudge_exam_today",
                "subject": exam.get("subject", "exam"),
            }
        )
    # Next class within 30 minutes.
    for entry in classes_today(timetable, weekday=now.strftime("%A").lower()):
        try:
            hour, minute = (int(p) for p in str(entry.get("time", "")).split(":"))
            start = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        except (ValueError, TypeError):
            continue
        delta = (start - now).total_seconds()
        if 0 < delta <= 30 * 60:
            nudges.append(
                {
                    "id": f"class-{today.isoformat()}-{entry.get('time')}",
                    "key": "nudge_class_soon",
                    "subject": entry.get("subject", ""),
                    "minutes": int(delta // 60) or 1,
                }
            )
            break
    # Deadlines due today / in 2 days.
    for item in deadlines:
        try:
            due = datetime.date.fromisoformat(str(item.get("date", "")))
        except ValueError:
            continue
        days = (due - today).days
        subject = str(item.get("subject", ""))
        if days == 0:
            nudges.append(
                {
                    "id": f"deadline-today-{due.isoformat()}-{subject}",
                    "key": "nudge_deadline_today",
                    "subject": subject,
                }
            )
        elif days == 2:
            nudges.append(
                {
                    "id": f"deadline-2d-{due.isoformat()}-{subject}",
                    "key": "nudge_deadline_soon",
                    "subject": subject,
                    "days": 2,
                }
            )
    return nudges
