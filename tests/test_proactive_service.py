"""Wiring tests for Phase 6 Proactive Intelligence (3E.29–3E.35, G9, G10).

The pure-logic modules are covered by tests/test_proactive_*.py;
these tests cover the wiring the coordinator owns: the store v3
migration (goals + reminders tables, data preserved on reopen),
planner inputs from real store rows, reminder scheduling through
the durable scheduler (snooze / done / recurrence), routine
learning from stored history, context records from real rows,
proactivity default (on_request), cited knowledge answers, goals
CRUD + status, and productivity reports from real counts.

All fixtures are fictional (sample user "Alex") and deterministic.
"""

import datetime as dt
import json

from peter.proactive.planner import build_day_plan
from peter.proactive.service import (
    ProactiveService,
    parse_reminder_request,
)
from peter.store import PeterStore

DAY = dt.date(2026, 12, 1)
NOW = dt.datetime(2026, 12, 1, 9, 0)


def _service(tmp_path):
    store = PeterStore(str(tmp_path / "peter.db"))
    history = str(tmp_path / "history.json")
    return ProactiveService(store=store, history_path=history), store


def _seed_deadline_habit(service, store):
    store.conn.execute(
        "INSERT INTO deadlines(title, due, created_at, done, kind) "
        "VALUES (?, ?, ?, 0, ?)",
        ("Submit assignment", "2026-12-01", "2026-11-30 09:00:00",
         "assignment"))
    store.conn.execute(
        "INSERT INTO deadlines(title, due, created_at, done, kind) "
        "VALUES (?, ?, ?, 0, ?)",
        ("DBMS exam", "2026-12-05", "2026-11-30 09:00:00", "exam"))
    store.conn.execute(
        "INSERT INTO habits(name, streak, data) VALUES (?, 0, ?)",
        ("exercise", json.dumps({"done": ["2026-11-30"]})))
    store.conn.commit()


# -- store v3 migration -------------------------------------------------
def test_store_v3_has_goals_and_reminders_tables(tmp_path) -> None:
    store = PeterStore(str(tmp_path / "peter.db"))
    assert store.meta_get("schema_version") == "4"
    tables = {r[0] for r in store.conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"goals", "goal_milestones", "reminders"} <= tables
    store.close()


def test_store_v3_reopen_preserves_goals_and_reminders(tmp_path) -> None:
    path = str(tmp_path / "peter.db")
    store = PeterStore(path)
    goal_id = store.add_goal("Read books", 12, "books", None, ["Book 1"])
    reminder_id = store.add_reminder("Call Alex", "2026-12-01 17:00:00")
    store.close()
    reopened = PeterStore(path)
    assert reopened.meta_get("schema_version") == "4"
    assert reopened.get_goal(goal_id)["title"] == "Read books"
    assert reopened.get_goal(goal_id)["milestones"][0]["title"] == "Book 1"
    assert reopened.get_reminder(reminder_id)["title"] == "Call Alex"
    reopened.close()


# -- planner wiring (3E.29) ---------------------------------------------
def test_plan_built_from_deadlines_and_habits(tmp_path) -> None:
    service, store = _service(tmp_path)
    _seed_deadline_habit(service, store)
    plan = service.build_plan(DAY)
    titles = [b.title for b in plan.blocks]
    assert "Submit assignment" in titles  # due today, first
    assert "DBMS exam" in titles
    assert "exercise" in titles
    assert not plan.unscheduled
    store.close()


def test_plan_without_calendar_optin_has_no_busy_blocks(tmp_path) -> None:
    service, store = _service(tmp_path)
    _seed_deadline_habit(service, store)
    plan = service.build_plan(DAY)
    assert all(b.kind != "busy" for b in plan.blocks)
    store.close()


def test_planner_busy_block_reserves_its_slot() -> None:
    start = dt.datetime(2026, 12, 1, 10, 0)
    end = dt.datetime(2026, 12, 1, 11, 0)
    from peter.proactive.planner import TaskInput

    plan = build_day_plan(
        DAY, tasks=[TaskInput("Write report", 60, due=DAY)],
        busy=[(start, end, "Dentist")])
    dentist = [b for b in plan.blocks if b.title == "Dentist"]
    assert len(dentist) == 1 and dentist[0].kind == "busy"
    report = [b for b in plan.blocks if b.title == "Write report"][0]
    assert report.start != start  # the task did not overlap the busy slot


def test_study_plan_uses_exam_deadlines(tmp_path) -> None:
    service, store = _service(tmp_path)
    _seed_deadline_habit(service, store)
    plan = service.build_study_plan(
        DAY, topics=[("DBMS joins", 45)])
    titles = [b.title for b in plan.blocks]
    assert "DBMS exam" in titles
    assert "Study: DBMS joins" in titles
    assert all(b.kind in ("study", "busy", "break") for b in plan.blocks)
    store.close()


# -- reminders (3E.30) ----------------------------------------------------
def test_parse_reminder_request() -> None:
    title, due, recurrence = parse_reminder_request(
        "remind me to call Alex at 17:00", NOW)
    assert title == "call Alex"  # the user's casing is preserved
    assert due == dt.datetime(2026, 12, 1, 17, 0)
    assert recurrence == "none"
    title, due, recurrence = parse_reminder_request(
        "remind me to drink water in 30 minutes daily", NOW)
    assert due == NOW + dt.timedelta(minutes=30)
    assert recurrence == "daily"
    assert parse_reminder_request("hello there", NOW) is None


def test_add_reminder_schedules_durable_job(tmp_path) -> None:
    service, store = _service(tmp_path)
    due = NOW + dt.timedelta(hours=2)
    reminder = service.add_reminder("Call Alex", due, "daily")
    assert reminder.reminder_id == "1"
    jobs = store.due_jobs("2026-12-01 12:00:00")
    assert len(jobs) == 1
    payload = json.loads(jobs[0]["payload"])
    assert payload["kind"] == "reminder"
    assert payload["title"] == "Call Alex"
    assert payload["recurrence"] == "daily"
    store.close()


def test_fire_job_speaks_then_marks_one_off_done(tmp_path) -> None:
    service, store = _service(tmp_path)
    due = NOW + dt.timedelta(minutes=10)
    reminder = service.add_reminder("Call Alex", due)
    payload = {"kind": "reminder", "reminder_id": reminder.reminder_id,
               "due": "2026-12-01 09:10:00", "text": "Reminder: Call Alex"}
    assert service.fire_job(payload, NOW + dt.timedelta(minutes=10)) == \
        "Reminder: Call Alex"
    assert store.get_reminder(1)["done"] == 1
    # A second firing of the same job stays quiet (already done).
    assert service.fire_job(payload, NOW + dt.timedelta(minutes=11)) is None
    store.close()


def test_fire_job_stays_quiet_after_snooze(tmp_path) -> None:
    service, store = _service(tmp_path)
    due = NOW + dt.timedelta(minutes=10)
    reminder = service.add_reminder("Call Alex", due)
    snoozed = service.snooze_reminder(1, 30)
    assert snoozed is not None
    assert snoozed.effective_due == dt.datetime(2026, 12, 1, 9, 40)
    stale = {"kind": "reminder", "reminder_id": reminder.reminder_id,
             "due": "2026-12-01 09:10:00", "text": "Reminder: Call Alex"}
    assert service.fire_job(stale, NOW + dt.timedelta(minutes=10)) is None
    fresh = {"kind": "reminder", "reminder_id": reminder.reminder_id,
             "due": "2026-12-01 09:40:00", "text": "Reminder: Call Alex"}
    assert service.fire_job(fresh, NOW + dt.timedelta(minutes=40)) == \
        "Reminder: Call Alex"
    store.close()


def test_recurring_reminder_reschedules_next_occurrence(tmp_path) -> None:
    service, store = _service(tmp_path)
    due = NOW + dt.timedelta(minutes=10)
    reminder = service.add_reminder("Drink water", due, "daily")
    payload = {"kind": "reminder", "reminder_id": reminder.reminder_id,
               "due": "2026-12-01 09:10:00"}
    assert service.fire_job(payload, NOW + dt.timedelta(minutes=10))
    jobs = store.conn.execute(
        "SELECT run_at FROM jobs WHERE status = 'pending'").fetchall()
    assert any(r[0] == "2026-12-02 09:10:00" for r in jobs)
    assert store.get_reminder(1)["done"] == 0  # recurring stays active
    store.close()


def test_complete_reminder_and_list(tmp_path) -> None:
    service, store = _service(tmp_path)
    service.add_reminder("Call Alex", NOW + dt.timedelta(hours=1))
    assert service.complete_reminder(1) is True
    assert service.complete_reminder(99) is False
    assert service.list_reminders() == []
    assert "No active reminders" in service.reminders_text(NOW)
    store.close()


# -- routines (3E.31) ------------------------------------------------------
def test_routines_learned_only_above_threshold(tmp_path) -> None:
    service, store = _service(tmp_path)
    history = []
    for day in (28, 29, 30):
        history.append({"time": f"2026-11-{day} 07:05",
                        "command": "weather in Delhi"})
    history.append({"time": "2026-11-30 18:00", "command": "play music"})
    with open(service.history_path, "w", encoding="utf-8") as handle:
        json.dump(history, handle)
    result = service.learn_routines(min_occurrences=3)
    actions = [p.action for p in result["patterns"]]
    assert "weather in" in actions
    assert "play music" not in actions
    assert "play music" in result["too_few"]
    rows = store.conn.execute(
        "SELECT pattern, count FROM routine_patterns").fetchall()
    assert any(r[0] == "weather in" and r[1] == 3 for r in rows)
    assert "weather in" in service.routines_text()
    store.close()


def test_routines_empty_history_is_honest(tmp_path) -> None:
    service, store = _service(tmp_path)
    assert service.routines_text() == \
        "No routine records to learn from."
    store.close()


# -- context + suggestions (3E.32, 3E.33) ----------------------------------
def test_context_records_come_from_real_rows(tmp_path) -> None:
    service, store = _service(tmp_path)
    store.conn.execute(
        "INSERT INTO deadlines(title, due, created_at, done, kind) "
        "VALUES (?, ?, ?, 0, ?)",
        ("Submit assignment", "2026-12-01", "2026-11-30 09:00:00",
         "assignment"))
    store.conn.execute(
        "INSERT INTO study_sessions(started, minutes, topic) "
        "VALUES (?, 45, ?)", ("2026-11-30 18:00:00", "DBMS"))
    store.conn.commit()
    records = service.recent_activity(now=NOW)
    ids = [r.record_id for r in records]
    assert "deadline:1" in ids and "study:1" in ids
    store.close()


def test_suggestions_cite_their_source(tmp_path) -> None:
    service, store = _service(tmp_path)
    store.conn.execute(
        "INSERT INTO deadlines(title, due, created_at, done, kind) "
        "VALUES (?, ?, ?, 0, ?)",
        ("Submit assignment", "2026-12-01", "2026-11-30 09:00:00",
         "assignment"))
    store.conn.commit()
    found = service.suggestions(now=NOW)
    assert found
    assert all(item.source_record_id for item in found)
    assert "deadline:1" in service.suggestions_text(now=NOW)
    store.close()


def test_proactivity_default_is_on_request(tmp_path) -> None:
    service, store = _service(tmp_path)
    assert service.proactivity_mode() == "on_request"
    suggestions, speak = service.presentable_suggestions(now=NOW)
    assert suggestions == [] and speak is False
    assert service.set_proactivity_mode("show") is True
    assert service.set_proactivity_mode("always") is False
    assert service.proactivity_mode() == "show"
    store.close()


# -- knowledge assistant (3E.34) -------------------------------------------
class _FakeBrain:
    def __init__(self, answer, sources):
        self._answer = answer
        self._sources = sources

    def answer(self, query):
        return self._answer, self._sources


def test_knowledge_answer_always_cites_sources(tmp_path) -> None:
    service, store = _service(tmp_path)
    brain = _FakeBrain("DBMS is a Database Management System.",
                       ["notes/dbms.txt"])
    reply = service.ask_knowledge("what is DBMS", brain=brain)
    assert "DBMS is a Database Management System." in reply
    assert "Sources: notes/dbms.txt" in reply
    store.close()


def test_knowledge_no_match_is_honest(tmp_path) -> None:
    service, store = _service(tmp_path)
    reply = service.ask_knowledge("quantum flux", brain=_FakeBrain(None, []))
    assert "couldn't find anything" in reply
    assert "won't guess" in reply
    store.close()


# -- goals (3E.35) -----------------------------------------------------------
def test_goal_crud_and_status(tmp_path) -> None:
    service, store = _service(tmp_path)
    goal = service.add_goal(
        "Read books", 12, "books",
        deadline=dt.date(2026, 12, 31),
        milestones=["Finish book 1", "Finish book 2"])
    assert goal.title == "Read books"
    assert service.add_goal_progress(1, 6) is not None
    assert service.complete_goal_milestone(1, "Finish book 1") is True
    assert service.complete_goal_milestone(1, "No such milestone") is False
    text = service.goals_text(today=dt.date(2026, 12, 1))
    assert "Read books: 50.0%" in text
    assert "milestones 1/2" in text
    report = service.goal_report_text(1, today=dt.date(2026, 12, 1))
    assert "50.0%" in report and "30 days left" in report
    assert service.goal_report_text(99) == "No goal with id 99."
    store.close()


def test_goal_rejects_bad_target(tmp_path) -> None:
    service, store = _service(tmp_path)
    try:
        service.add_goal("Bad goal", 0)
    except ValueError:
        pass
    else:
        raise AssertionError("zero target must raise")
    store.close()


# -- productivity report (G10) ----------------------------------------------
def test_productivity_report_counts_real_rows(tmp_path) -> None:
    service, store = _service(tmp_path)
    store.conn.execute(
        "INSERT INTO study_sessions(started, minutes, topic) "
        "VALUES (?, 45, ?)", ("2026-11-30 18:00:00", "DBMS"))
    store.conn.execute(
        "INSERT INTO deadlines(title, due, created_at, done, kind) "
        "VALUES (?, ?, ?, 1, ?)",
        ("Done task", "2026-11-29", "2026-11-28 09:00:00", "assignment"))
    store.conn.commit()
    service.add_goal("Read books", 10, "books")
    report = service.productivity_report(days=7, today=DAY)
    assert report["study_minutes"] == 45
    assert report["deadlines_done"] == 1
    assert report["reminders_open"] == 0
    assert len(report["goals"]) == 1
    text = service.productivity_text(days=7, today=DAY)
    assert "Study time: 45 minutes." in text
    assert "Deadlines: 1 done" in text
    store.close()
