"""Proactive Intelligence wiring (PETER 4.0, Phase 6, 3E.29–3E.35).

This module wires the pure-logic Stream G package
(``peter.proactive``: planner, reminders, routines, context, goals)
into Peter's real data and real machinery:

* planner (3E.29) reads deadlines + habits from ``peter.db`` and,
  only when the user opted calendar in, the local calendar;
* reminders (3E.30) persist in the ``reminders`` table and fire
  through the Phase 1 durable scheduler;
* routines (3E.31) learn from the stored command history and the
  ``routine_patterns`` table — nothing is invented below
  ``min_occurrences``;
* context (3E.32) builds activity records from real store rows
  (study sessions, deadlines, diary, habits, expenses) and every
  suggestion cites its source record;
* suggestions (3E.33) are presented only on request by default —
  the user picks ``on_request`` / ``show`` / ``speak`` explicitly;
* knowledge (3E.34) answers from the second brain and always cites
  its sources;
* goals (3E.35) persist in the ``goals`` tables; productivity
  reports (G10) summarise real store counts; study planning (G9)
  is a planner mode built from exam deadlines + study topics.

Nothing here reads calendar, email, location or the current app
without the matching opt-in, and nothing here speaks or notifies
unprompted: the caller (tool handler / CLI / assistant) decides
how to present the result.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import re
import sqlite3

from ..android.optins import OptInStore
from ..scheduler import DurableScheduler
from .context import (
    ActivityRecord,
    current_context_summary,
    suggest_next_actions,
)
from .goals import (
    Goal,
    Milestone,
    goal_report,
    goals_summary,
    progress_percent,
)
from .planner import (
    HabitInput,
    TaskInput,
    build_day_plan,
    plan_summary,
)
from .reminders import (
    RECURRENCES,
    Reminder,
    due_reminders,
    next_occurrence,
    summarize_all,
    to_job_payload,
)
from .routines import RoutineRecord, detect_patterns, pattern_summary

__all__ = [
    "ProactiveService",
    "parse_reminder_request",
    "PROACTIVITY_MODES",
]

#: How proactive Peter may be. Default is the safest: suggestions
#: surface only when the user asks for them.
PROACTIVITY_MODES = ("on_request", "show", "speak")

_DEFAULT_DAY_START = "09:00"
_DEFAULT_DAY_END = "21:00"


def _parse_hhmm(value: str) -> _dt.time | None:
    try:
        hour, minute = value.split(":")
        return _dt.time(int(hour), int(minute))
    except (AttributeError, ValueError):
        return None


#: A reminder title that is only a time expression (or a bare day /
#: recurrence word) names no content: "at 6 pm", "6 pm", "at 6",
#: "tomorrow", "tonight", "every day". Anything with a content word
#: ("call mom at 5 pm", "at 6 pm to call mom") is not time-only.
#: Used by :func:`parse_reminder_request` (PETER 6.0 Phase 5,
#: offline-eval #114): a time-only title would create a junk
#: reminder titled with the time phrase itself.
_TIME_ONLY_TITLE_RE = re.compile(
    r"^(?:at\s+)?\d{1,2}(?::\d{2})?\s*(?:am|pm)?$", re.IGNORECASE)
_TIME_ONLY_TITLE_WORDS = frozenset({
    "today", "tomorrow", "tonight", "every day", "daily", "weekly",
})


def _is_time_only_title(title: str) -> bool:
    """True when a reminder title carries no content, only a time."""
    low = (title or "").strip().lower()
    return bool(low) and (
        low in _TIME_ONLY_TITLE_WORDS
        or _TIME_ONLY_TITLE_RE.match(low) is not None)


def parse_reminder_request(text: str,
                           now: _dt.datetime | None = None,
                           ) -> tuple[str, _dt.datetime, str] | None:
    """Parse \"remind me <title> [at HH:MM] [today|tomorrow] [daily|weekly]\".

    Also accepts "add a reminder ..." (same shape, rw20), "in N
    minutes/hours", and 12-hour times ("at 6 pm", "at 7:30 am").
    Returns
    ``(title, due, recurrence)`` or None when nothing parseable is
    found. Pure parsing — no I/O.
    """
    now = now or _dt.datetime.now()
    low = (text or "").strip()
    match = re.search(r"(?:remind me|add a reminder)(?: to)?\s+(.+)",
                      low, re.IGNORECASE)
    if not match:
        return None
    rest = match.group(1).strip()
    recurrence = "none"
    for word in RECURRENCES[1:]:
        if re.search(rf"\b{word}\b", rest, re.IGNORECASE):
            recurrence = word
            rest = re.sub(rf"\b{word}\b", "", rest, flags=re.IGNORECASE).strip()
    due = None
    in_match = re.search(r"\bin\s+(\d+)\s*(minutes?|mins?|hours?|hrs?)\b",
                         rest, re.IGNORECASE)
    if in_match:
        amount = int(in_match.group(1))
        unit = in_match.group(2).lower()
        delta = _dt.timedelta(
            minutes=amount if unit.startswith("min") else amount * 60)
        due = now + delta
        rest = re.sub(r"\bin\s+\d+\s*(minutes?|mins?|hours?|hrs?)\b",
                      "", rest, flags=re.IGNORECASE).strip()
    else:
        # 12-hour times first: "at 7:30 am" also matches the HH:MM
        # shape ("at 7:30"), so the am/pm form must win or the
        # meridiem is left in the title ("am to wake up") and pm
        # times land 12 hours early.
        ampm_match = re.search(
            r"\bat\s+((?:0?[1-9]|1[0-2]))(?::([0-5]\d))?\s*(am|pm)\b",
            rest, re.IGNORECASE)
        time_match = None
        if ampm_match is None:
            time_match = re.search(r"\bat\s+(\d{1,2}:\d{2})\b", rest,
                                     re.IGNORECASE)
        if ampm_match:
            # "at 6 pm" / "at 7:30 am": 12-hour clock. The hour is
            # 1-12 by the regex, so _dt.time cannot fail. A time
            # already past today means tomorrow (same rule as HH:MM).
            # (Named clock12, not clock: the HH:MM branch below
            # assigns _parse_hhmm's time-or-None to clock, and
            # sharing the name would make mypy read the first
            # assignment as the variable's type.)
            hour = int(ampm_match.group(1))
            minute = int(ampm_match.group(2) or 0)
            if ampm_match.group(3).lower() == "pm" and hour < 12:
                hour += 12
            elif ampm_match.group(3).lower() == "am" and hour == 12:
                hour = 0
            clock12 = _dt.time(hour, minute)
            day = now.date()
            if re.search(r"\btomorrow\b", rest, re.IGNORECASE):
                day += _dt.timedelta(days=1)
                rest = re.sub(r"\btomorrow\b", "", rest,
                              flags=re.IGNORECASE).strip()
            elif re.search(r"\btoday\b", rest, re.IGNORECASE):
                rest = re.sub(r"\btoday\b", "", rest,
                              flags=re.IGNORECASE).strip()
            due = _dt.datetime.combine(day, clock12)
            if due <= now and "tomorrow" not in (text or "").lower():
                due += _dt.timedelta(days=1)
            rest = re.sub(
                r"\bat\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)\b", "", rest,
                flags=re.IGNORECASE).strip()
        elif time_match:
            clock = _parse_hhmm(time_match.group(1))
            if clock is None:
                return None
            day = now.date()
            if re.search(r"\btomorrow\b", rest, re.IGNORECASE):
                day += _dt.timedelta(days=1)
                rest = re.sub(r"\btomorrow\b", "", rest,
                              flags=re.IGNORECASE).strip()
            elif re.search(r"\btoday\b", rest, re.IGNORECASE):
                rest = re.sub(r"\btoday\b", "", rest,
                              flags=re.IGNORECASE).strip()
            due = _dt.datetime.combine(day, clock)
            if due <= now and "tomorrow" not in (text or "").lower():
                # A time already past today means tomorrow.
                due += _dt.timedelta(days=1)
            rest = re.sub(r"\bat\s+\d{1,2}:\d{2}\b", "", rest,
                          flags=re.IGNORECASE).strip()
    if due is None:
        # No time given: default to one hour from now, stated plainly.
        due = now + _dt.timedelta(hours=1)
    title = re.sub(r"\s+", " ", rest).strip(" .")
    if not title:
        return None
    if _is_time_only_title(title):
        # "remind me at 6 pm" names a time but no reminder content:
        # the title would be the time phrase itself ("at 6 pm"), so
        # a junk reminder would be created. No content means no
        # parse — the caller asks what to remind about instead.
        # PETER 6.0 Phase 5, offline-eval #114.
        return None
    return title, due, recurrence


class ProactiveService:
    """Wiring between ``peter.proactive`` and Peter's real store."""

    def __init__(self, store=None, optins: OptInStore | None = None,
                 project_root: str | None = None,
                 history_path: str | None = None):
        from ..store import PeterStore

        self.store = store or PeterStore()
        self.optins = optins if optins is not None else OptInStore()
        self.project_root = project_root or os.getcwd()
        self.history_path = history_path or os.path.join(
            self.project_root, "history.json")
        self.scheduler = DurableScheduler(self.store)

    # -- proactivity preference (3E.33) ------------------------------
    def proactivity_mode(self) -> str:
        mode = self.store.meta_get("proactive.mode") or "on_request"
        return mode if mode in PROACTIVITY_MODES else "on_request"

    def set_proactivity_mode(self, mode: str) -> bool:
        if mode not in PROACTIVITY_MODES:
            return False
        self.store.meta_set("proactive.mode", mode)
        return True

    # -- planner (3E.29 + G9 study planning) ------------------------
    def _deadline_tasks(self, plan_date: _dt.date) -> list[TaskInput]:
        tasks: list[TaskInput] = []
        try:
            rows = self.store.conn.execute(
                "SELECT title, due, kind FROM deadlines WHERE done = 0 "
                "ORDER BY due, id").fetchall()
        except (sqlite3.Error, AttributeError, TypeError, ValueError):
            # No deadlines table, no tasks.
            return tasks
        for row in rows:
            try:
                due = _dt.date.fromisoformat(str(row["due"])[:10])
            except ValueError:
                continue
            kind = "study" if row["kind"] == "exam" else "task"
            priority = 5 if row["kind"] == "exam" else 4
            tasks.append(TaskInput(
                title=str(row["title"]), estimated_minutes=60,
                due=due, priority=priority, kind=kind))
        return tasks

    def _habit_names(self) -> list[str]:
        try:
            rows = self.store.conn.execute(
                "SELECT name FROM habits ORDER BY id").fetchall()
        except (sqlite3.Error, AttributeError, TypeError, ValueError):
            # No habits table, no habits.
            return []
        return [str(row["name"]) for row in rows]

    def _habit_inputs(self, habit_times: dict | None = None
                      ) -> list[HabitInput]:
        """Habits with an explicit preferred time only.

        A habit with no preferred time is NOT anchored at an invented
        hour — the planner places it as an ordinary 30-minute task
        block instead (see :meth:`build_plan`).
        """
        habits = []
        for name in self._habit_names():
            preferred = (habit_times or {}).get(name)
            if preferred is None:
                continue
            if _parse_hhmm(preferred) is None:
                continue  # a bad time is dropped, never guessed
            habits.append(HabitInput(
                name=name, preferred_time=preferred, minutes=30))
        return habits

    def _calendar_busy(self, plan_date: _dt.date
                       ) -> list[tuple[_dt.datetime, _dt.datetime, str]]:
        """Fixed calendar blocks — only when the user opted calendar in.

        Returns [] when the opt-in is off or the calendar is empty:
        the planner never silently reads a calendar it was not
        allowed to read.
        """
        if not self.optins.integration_enabled("calendar"):
            return []
        try:
            from ..android.integrations import calendar_events
        except (ImportError, OSError, RuntimeError, AttributeError, ValueError):
            # Integrations unavailable.
            return []
        try:
            events = calendar_events(
                plan_date.isoformat(), optins=self.optins)
        except (ValueError, OSError, AttributeError, TypeError):
            # Opt-in gate refuses (IntegrationNotEnabled is a ValueError)
            # or the local calendar read failed.
            return []
        busy = []
        for event in events or []:
            clock = _parse_hhmm(str(event.get("time") or ""))
            if clock is None:
                continue  # all-day events do not block a time slot
            start = _dt.datetime.combine(plan_date, clock)
            busy.append((start, start + _dt.timedelta(minutes=60),
                         str(event.get("title") or "Calendar event")))
        return busy

    def build_plan(self, plan_date: _dt.date | None = None,
                   habit_times: dict | None = None,
                   day_start: str = _DEFAULT_DAY_START,
                   day_end: str = _DEFAULT_DAY_END):
        """Day plan from deadlines + habits (+ opt-in calendar)."""
        plan_date = plan_date or _dt.date.today()
        tasks = self._deadline_tasks(plan_date)
        for name in self._habit_names():
            if (habit_times or {}).get(name) is None:
                tasks.append(TaskInput(
                    title=name, estimated_minutes=30, due=plan_date,
                    priority=3, kind="habit"))
        return build_day_plan(
            plan_date,
            tasks=tasks,
            habits=self._habit_inputs(habit_times),
            day_start=day_start, day_end=day_end,
            busy=self._calendar_busy(plan_date),
        )

    def plan_text(self, plan_date: _dt.date | None = None,
                  habit_times: dict | None = None) -> str:
        return plan_summary(self.build_plan(plan_date, habit_times))

    def build_study_plan(self, plan_date: _dt.date | None = None,
                         topics: list[tuple[str, int]] | None = None,
                         day_start: str = _DEFAULT_DAY_START,
                         day_end: str = _DEFAULT_DAY_END):
        """Study planning (G9): exam deadlines + named study topics.

        ``topics`` is a list of (topic, minutes). Exam deadlines
        become study blocks; each topic becomes a study block at
        priority 4. Nothing is scheduled that was not supplied.
        """
        plan_date = plan_date or _dt.date.today()
        tasks = []
        for task in self._deadline_tasks(plan_date):
            # In study mode every deadline is study work, not just exams.
            tasks.append(TaskInput(
                title=task.title, estimated_minutes=task.estimated_minutes,
                due=task.due, priority=task.priority, must_do=task.must_do,
                kind="study"))
        for topic, minutes in topics or []:
            if minutes <= 0:
                continue
            tasks.append(TaskInput(
                title=f"Study: {topic}", estimated_minutes=minutes,
                due=plan_date, priority=4, kind="study"))
        return build_day_plan(
            plan_date, tasks=tasks, habits=[],
            day_start=day_start, day_end=day_end,
            busy=self._calendar_busy(plan_date),
        )

    # -- smart reminders (3E.30) ------------------------------------
    def _row_to_reminder(self, row: dict) -> Reminder:
        snoozed = None
        if row.get("snoozed_until"):
            snoozed = _dt.datetime.strptime(
                str(row["snoozed_until"]), "%Y-%m-%d %H:%M:%S")
        return Reminder(
            title=str(row["title"]),
            due=_dt.datetime.strptime(str(row["due"]), "%Y-%m-%d %H:%M:%S"),
            recurrence=str(row["recurrence"] or "none"),
            reminder_id=str(row["id"]),
            snoozed_until=snoozed,
            done=bool(row["done"]),
        )

    def add_reminder(self, title: str, due: _dt.datetime,
                     recurrence: str = "none") -> Reminder:
        if recurrence not in RECURRENCES:
            raise ValueError(f"recurrence must be one of {RECURRENCES}")
        reminder_id = self.store.add_reminder(
            title, due.strftime("%Y-%m-%d %H:%M:%S"), recurrence)
        reminder = Reminder(title=title, due=due, recurrence=recurrence,
                            reminder_id=str(reminder_id))
        self.scheduler.schedule(
            name=f"reminder:{reminder_id}",
            run_at=due.strftime("%Y-%m-%d %H:%M:%S"),
            payload=to_job_payload(reminder),
        )
        self.store.audit("reminder.add", str(reminder_id), title)
        return reminder

    def list_reminders(self, now: _dt.datetime | None = None) -> list[Reminder]:
        return [self._row_to_reminder(r)
                for r in self.store.list_reminders(active_only=True)]

    def reminders_text(self, now: _dt.datetime | None = None) -> str:
        return summarize_all(self.list_reminders(), now or _dt.datetime.now())

    def snooze_reminder(self, reminder_id: int, minutes: int,
                        now: _dt.datetime | None = None) -> Reminder | None:
        row = self.store.get_reminder(reminder_id)
        if row is None or row["done"]:
            return None
        reminder = self._row_to_reminder(row).snooze(minutes)
        if reminder.snoozed_until is None:
            # Unreachable: snooze() always sets snoozed_until.
            return None
        self.store.update_reminder(
            reminder_id,
            snoozed_until=reminder.snoozed_until.strftime("%Y-%m-%d %H:%M:%S"))
        # A fresh job fires at the snoozed time; the old pending job
        # is ignored when it fires (its payload due no longer matches
        # the stored effective due — see fire_job).
        self.scheduler.schedule(
            name=f"reminder:{reminder_id}",
            run_at=reminder.effective_due.strftime("%Y-%m-%d %H:%M:%S"),
            payload=to_job_payload(reminder),
        )
        return reminder

    def complete_reminder(self, reminder_id: int) -> bool:
        row = self.store.get_reminder(reminder_id)
        if row is None:
            return False
        return self.store.update_reminder(reminder_id, done=1)

    def fire_job(self, payload: dict,
                 now: _dt.datetime | None = None) -> str | None:
        """Decide whether a fired scheduler job should speak.

        Returns the text to speak, or None when the reminder was
        already done, snoozed past this firing, or is not a reminder
        job. Recurring reminders re-schedule their next occurrence.
        """
        if (payload or {}).get("kind") != "reminder":
            return (payload or {}).get("text") or None
        now = now or _dt.datetime.now()
        reminder_id = (payload or {}).get("reminder_id") or ""
        if not str(reminder_id).isdigit():
            return None
        reminder_id = int(reminder_id)
        row = self.store.get_reminder(reminder_id)
        if row is None or row["done"]:
            return None
        reminder = self._row_to_reminder(row)
        payload_due = (payload or {}).get("due") or ""
        if payload_due != reminder.effective_due.strftime("%Y-%m-%d %H:%M:%S"):
            return None  # stale job (snoozed or superseded) — stay quiet
        text = f"Reminder: {reminder.title}"
        if reminder.recurrence != "none":
            nxt = next_occurrence(reminder, now)
            if nxt is not None:
                self.scheduler.schedule(
                    name=f"reminder:{reminder_id}",
                    run_at=nxt.strftime("%Y-%m-%d %H:%M:%S"),
                    payload={**to_job_payload(reminder),
                             "due": nxt.strftime("%Y-%m-%d %H:%M:%S")},
                )
            self.store.update_reminder(reminder_id, done=0)
        else:
            self.store.update_reminder(reminder_id, done=1)
        return text

    def due_reminders(self, now: _dt.datetime | None = None) -> list[Reminder]:
        return due_reminders(self.list_reminders(), now or _dt.datetime.now())

    # -- routine learning (3E.31) -----------------------------------
    def learn_routines(self, min_occurrences: int = 3) -> dict:
        """Learn patterns from the stored command history.

        History entries are grouped by their first two words (the
        intent, as in ``peter.routine.learn_routines``) and fed to
        ``detect_patterns``; only actions seen at least
        ``min_occurrences`` times are reported as patterns. Learned
        patterns are persisted in the ``routine_patterns`` table.
        """
        from ..features import load_json_file
        from ..routine import _parse_time

        history = load_json_file(self.history_path)
        records: list[RoutineRecord] = []
        if isinstance(history, list):
            for entry in history:
                if not isinstance(entry, dict):
                    continue
                when = _parse_time(entry.get("time", ""))
                command = (entry.get("command") or "").strip().lower()
                if when is None or not command:
                    continue
                intent = " ".join(command.split()[:2])
                records.append(RoutineRecord(
                    action=intent, occurred_at=when))
        result = detect_patterns(records, min_occurrences=min_occurrences)
        for pattern in result["patterns"]:
            self.store.conn.execute(
                "INSERT INTO routine_patterns(pattern, count, data) "
                "VALUES (?, ?, ?) ON CONFLICT(pattern) DO UPDATE SET "
                "count = excluded.count, data = excluded.data",
                (pattern.action, pattern.occurrences,
                 json.dumps({
                     "typical_hour": pattern.typical_hour,
                     "hour_spread": pattern.hour_spread,
                     "typical_weekdays": list(pattern.typical_weekdays),
                     "streak": pattern.streak,
                     "confidence": pattern.confidence,
                 })))
        self.store.conn.commit()
        return result

    def routines_text(self, min_occurrences: int = 3) -> str:
        result = self.learn_routines(min_occurrences=min_occurrences)
        text = pattern_summary(result)
        return text or "Not enough repeated activity yet to learn a routine."

    # -- context awareness + suggestions (3E.32, 3E.33) --------------
    def recent_activity(self, days: int = 7,
                        now: _dt.datetime | None = None) -> list[ActivityRecord]:
        """Activity records from real store rows (never invented).

        Sources: study sessions, deadlines (done / due today),
        diary entries, habits done recently, recent expenses. Each
        record carries a stable id that suggestions cite.
        """
        now = now or _dt.datetime.now()
        cutoff = (now - _dt.timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
        records: list[ActivityRecord] = []
        try:
            sessions = self.store.conn.execute(
                "SELECT id, started, minutes, topic FROM study_sessions "
                "WHERE started >= ? ORDER BY started DESC LIMIT 20",
                (cutoff,)).fetchall()
        except (sqlite3.Error, AttributeError, TypeError, ValueError):
            # Table missing, skip source.
            sessions = []
        for row in sessions:
            try:
                when = _dt.datetime.strptime(
                    str(row["started"]), "%Y-%m-%d %H:%M:%S")
            except ValueError:
                continue
            records.append(ActivityRecord(
                record_id=f"study:{row['id']}", kind="study",
                title=f"Study: {row['topic'] or 'untitled'}",
                occurred_at=when, status="done",
                detail=f"{row['minutes']} minutes"))
        try:
            deadlines = self.store.conn.execute(
                "SELECT id, title, due, done FROM deadlines "
                "ORDER BY due DESC LIMIT 20").fetchall()
        except (sqlite3.Error, AttributeError, TypeError, ValueError):
            # Table missing, skip source.
            deadlines = []
        for row in deadlines:
            try:
                when = _dt.datetime.strptime(
                    str(row["due"])[:10] + " 09:00", "%Y-%m-%d %H:%M")
            except ValueError:
                continue
            is_today = str(row["due"])[:10] == now.date().isoformat()
            records.append(ActivityRecord(
                record_id=f"deadline:{row['id']}", kind="deadline",
                title=str(row["title"]), occurred_at=when,
                status="in_progress" if (is_today and not row["done"]) else "done",
                detail="due today" if is_today else f"due {row['due']}",
                tags=("follow_up",) if is_today and not row["done"] else ()))
        try:
            diary = self.store.conn.execute(
                "SELECT id, date, text FROM diary ORDER BY date DESC "
                "LIMIT 10").fetchall()
        except (sqlite3.Error, AttributeError, TypeError, ValueError):
            # Table missing, skip source.
            diary = []
        for row in diary:
            try:
                when = _dt.datetime.strptime(
                    str(row["date"]) + " 20:00", "%Y-%m-%d %H:%M")
            except ValueError:
                continue
            records.append(ActivityRecord(
                record_id=f"diary:{row['id']}", kind="diary",
                title="Diary entry", occurred_at=when, status="done",
                detail=str(row["text"])[:80]))
        return sorted(records, key=lambda r: r.occurred_at, reverse=True)

    def suggestions(self, now: _dt.datetime | None = None) -> list:
        now = now or _dt.datetime.now()
        return suggest_next_actions(self.recent_activity(now=now), now)

    def suggestions_text(self, now: _dt.datetime | None = None) -> str:
        found = self.suggestions(now)
        if not found:
            return "Nothing to suggest right now — no unfinished or due activity."
        lines = []
        for item in found:
            lines.append(
                f"{item.text} (from: {item.source_record_id})")
        return "\n".join(lines)

    def presentable_suggestions(self, now: _dt.datetime | None = None
                                ) -> tuple[list, bool]:
        """(suggestions, speak?) honouring the proactivity preference.

        Default mode ``on_request`` returns no suggestions at all —
        Peter never speaks or shows unprompted suggestions until the
        user chooses ``show`` or ``speak``.
        """
        mode = self.proactivity_mode()
        if mode == "on_request":
            return [], False
        return self.suggestions(now), mode == "speak"

    def context_text(self, now: _dt.datetime | None = None) -> str:
        now = now or _dt.datetime.now()
        return current_context_summary(self.recent_activity(now=now), now)

    # -- knowledge assistant (3E.34) ---------------------------------
    def ask_knowledge(self, query: str, brain=None) -> str:
        """Answer from the user's own notes, always citing sources.

        Returns an honest \"no matching notes\" reply when nothing
        matches, and every answer ends with a Sources line naming
        the note/file each claim came from. No uncited claims from
        memory are ever returned.
        """
        from ..secondbrain import SecondBrain

        brain = brain if brain is not None else SecondBrain()
        answer, sources = brain.answer(query)
        if answer is None or not sources:
            return ("I couldn't find anything about that in your notes. "
                    "No sources matched, so I won't guess.")
        return f"{answer}\n\nSources: {', '.join(sources)}"

    # -- goals (3E.35) ------------------------------------------------
    def _row_to_goal(self, row: dict) -> Goal:
        milestones = [
            Milestone(title=str(m["title"]), done=bool(m["done"]))
            for m in row.get("milestones") or []
        ]
        deadline = None
        if row.get("deadline"):
            deadline = _dt.date.fromisoformat(str(row["deadline"])[:10])
        created = None
        if row.get("created_at"):
            try:
                created = _dt.date.fromisoformat(str(row["created_at"])[:10])
            except ValueError:
                created = None
        return Goal(
            title=str(row["title"]), target=float(row["target"]),
            current=float(row["current"] or 0),
            unit=str(row["unit"] or ""), deadline=deadline,
            milestones=milestones, created=created)

    def add_goal(self, title: str, target: float, unit: str = "",
                 deadline: _dt.date | None = None,
                 milestones: list[str] | None = None) -> Goal:
        if target <= 0:
            raise ValueError("goal target must be positive")
        goal_id = self.store.add_goal(
            title, target, unit,
            deadline.isoformat() if deadline else None,
            milestones or [])
        self.store.audit("goal.add", str(goal_id), title)
        row = self.store.get_goal(goal_id)
        if row is None:
            # Unreachable: the goal was just inserted above.
            raise RuntimeError(f"goal {goal_id} not found right after insert")
        return self._row_to_goal(row)

    def list_goals(self) -> list[Goal]:
        return [self._row_to_goal(r) for r in self.store.list_goals()]

    def goals_text(self, today: _dt.date | None = None) -> str:
        return goals_summary(self.list_goals(), today or _dt.date.today())

    def goal_report_text(self, goal_id: int,
                         today: _dt.date | None = None) -> str:
        row = self.store.get_goal(goal_id)
        if row is None:
            return f"No goal with id {goal_id}."
        goal = self._row_to_goal(row)
        report = goal_report(goal, today or _dt.date.today())
        return (
            f"{goal.title}: {report['progress_percent']}% "
            f"({goal.current:g}/{goal.target:g} {goal.unit}) — "
            f"{report['status']}; milestones "
            f"{report['milestones_done']}/{report['milestones_total']}; "
            + (f"{report['days_remaining']} days left."
               if report["days_remaining"] is not None else "no deadline.")
        )

    def add_goal_progress(self, goal_id: int, amount: float) -> Goal | None:
        row = self.store.get_goal(goal_id)
        if row is None or amount < 0:
            return None
        goal = self._row_to_goal(row).add_progress(amount)
        if not self.store.update_goal_current(goal_id, goal.current):
            return None
        return goal

    def complete_goal_milestone(self, goal_id: int, title: str) -> bool:
        row = self.store.get_goal(goal_id)
        if row is None:
            return False
        try:
            self._row_to_goal(row).complete_milestone(title)
        except ValueError:
            return False
        return self.store.set_milestone_done(goal_id, title)

    # -- productivity report (G10) ------------------------------------
    def productivity_report(self, days: int = 7,
                            today: _dt.date | None = None) -> dict:
        """Real counts from the store over the last ``days`` days."""
        today = today or _dt.date.today()
        start = (today - _dt.timedelta(days=days - 1)).isoformat()
        conn = self.store.conn

        def _count(sql: str, params=()) -> int:
            try:
                return int(conn.execute(sql, params).fetchone()[0])
            except (sqlite3.Error, AttributeError, TypeError, ValueError):
                # Table missing, count 0.
                return 0

        study_minutes = _count(
            "SELECT COALESCE(SUM(minutes), 0) FROM study_sessions "
            "WHERE substr(started, 1, 10) >= ?", (start,))
        deadlines_done = _count(
            "SELECT COUNT(*) FROM deadlines WHERE done = 1")
        deadlines_open = _count(
            "SELECT COUNT(*) FROM deadlines WHERE done = 0")
        reminders_done = _count(
            "SELECT COUNT(*) FROM reminders WHERE done = 1")
        reminders_open = _count(
            "SELECT COUNT(*) FROM reminders WHERE done = 0")
        habits_total = _count("SELECT COUNT(*) FROM habits")
        goals = self.list_goals()
        return {
            "days": days,
            "period_start": start,
            "period_end": today.isoformat(),
            "study_minutes": study_minutes,
            "deadlines_done": deadlines_done,
            "deadlines_open": deadlines_open,
            "reminders_done": reminders_done,
            "reminders_open": reminders_open,
            "habits_tracked": habits_total,
            "goals": [goal_report(g, today) for g in goals],
            "goals_average_percent": (
                round(sum(progress_percent(g) for g in goals) / len(goals), 1)
                if goals else 0.0),
        }

    def productivity_text(self, days: int = 7,
                          today: _dt.date | None = None) -> str:
        report = self.productivity_report(days, today)
        lines = [
            f"Productivity — last {report['days']} days "
            f"({report['period_start']} to {report['period_end']}):",
            f"Study time: {report['study_minutes']} minutes.",
            f"Deadlines: {report['deadlines_done']} done, "
            f"{report['deadlines_open']} still open.",
            f"Reminders: {report['reminders_done']} done, "
            f"{report['reminders_open']} still open.",
            f"Habits tracked: {report['habits_tracked']}.",
        ]
        if report["goals"]:
            lines.append(
                f"Goals: {len(report['goals'])} tracked, average "
                f"{report['goals_average_percent']}% complete.")
            for goal in report["goals"]:
                lines.append(
                    f"  {goal['title']}: {goal['progress_percent']}% — "
                    f"{goal['status']}.")
        else:
            lines.append("No goals tracked yet.")
        return "\n".join(lines)
