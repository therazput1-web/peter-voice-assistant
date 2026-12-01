"""Tool + voice-path tests for Phase 6 Proactive Intelligence.

Each new tool is exercised through its handler with a fake ctx
carrying a real tmp ``PeterStore``: planner, smart reminders
(including snooze/done via voice), routines, suggestions,
knowledge with sources, goals, and the productivity report.
Router checks confirm the new tools win their own phrases and
do not steal the older reminder / notes tools' phrases.
"""

import datetime as dt

from peter.router import route
from peter.store import PeterStore
from peter.tools import all_tools, get_tool


class _Ctx:
    def __init__(self, store, project_root, history_path):
        self.store = store
        self.project_root = project_root
        self.history_path = history_path
        self.said = []

    def say(self, text):
        self.said.append(str(text))


def _ctx(tmp_path):
    store = PeterStore(str(tmp_path / "peter.db"))
    return _Ctx(store, str(tmp_path), str(tmp_path / "history.json"))


def _seed(ctx):
    store = ctx.store
    store.conn.execute(
        "INSERT INTO deadlines(title, due, created_at, done, kind) "
        "VALUES (?, ?, ?, 0, ?)",
        ("Submit assignment", "2026-12-01", "2026-11-30 09:00:00",
         "assignment"))
    store.conn.execute(
        "INSERT INTO habits(name, streak, data) VALUES (?, 0, ?)",
        ("exercise", '{"done": []}'))
    store.conn.commit()


def test_registry_has_76_tools_with_new_phase6_tools() -> None:
    assert len(all_tools()) == 77
    for name in ("day_plan", "smart_reminder", "routines_learn",
                 "suggestions", "knowledge_ask", "goal_track",
                 "productivity_report"):
        assert get_tool(name) is not None


def test_day_plan_tool(tmp_path) -> None:
    ctx = _ctx(tmp_path)
    _seed(ctx)
    get_tool("day_plan").handler(ctx, "plan my day")
    assert ctx.said
    assert "Submit assignment" in ctx.said[0]
    assert "exercise" in ctx.said[0]
    ctx.store.close()


def test_study_plan_tool(tmp_path) -> None:
    ctx = _ctx(tmp_path)
    _seed(ctx)
    get_tool("day_plan").handler(ctx, "study plan")
    assert "Submit assignment" in ctx.said[0]
    ctx.store.close()


def test_smart_reminder_add_list_snooze_done(tmp_path) -> None:
    ctx = _ctx(tmp_path)
    tool = get_tool("smart_reminder")
    tool.handler(ctx, "remind me to call Alex tomorrow at 17:00")
    assert "Reminder set" in ctx.said[-1]
    assert "Call Alex" in ctx.said[-1] or "call alex" in ctx.said[-1].lower()
    tool.handler(ctx, "show my smart reminders")
    assert "call alex" in ctx.said[-1].lower()
    tool.handler(ctx, "snooze reminder 1 by 15")
    assert "Snoozed" in ctx.said[-1]
    tool.handler(ctx, "mark reminder 1 done")
    assert "marked done" in ctx.said[-1]
    tool.handler(ctx, "show my smart reminders")
    assert "No active reminders" in ctx.said[-1]
    ctx.store.close()


def test_smart_reminder_needs_a_title(tmp_path) -> None:
    ctx = _ctx(tmp_path)
    get_tool("smart_reminder").handler(ctx, "remind me")
    assert "Tell me what to remind" in ctx.said[-1]
    ctx.store.close()


def test_routines_tool_empty_is_honest(tmp_path) -> None:
    ctx = _ctx(tmp_path)
    get_tool("routines_learn").handler(ctx, "what are my routines")
    assert "No routine records to learn from" in ctx.said[-1]
    ctx.store.close()


def test_suggestions_tool_empty_is_honest(tmp_path) -> None:
    ctx = _ctx(tmp_path)
    get_tool("suggestions").handler(ctx, "what should i do next")
    assert "Nothing to suggest" in ctx.said[-1]
    ctx.store.close()


def test_suggestions_tool_cites_source(tmp_path) -> None:
    ctx = _ctx(tmp_path)
    today = dt.date.today().isoformat()
    ctx.store.conn.execute(
        "INSERT INTO deadlines(title, due, created_at, done, kind) "
        "VALUES (?, ?, ?, 0, ?)",
        ("Submit assignment", today, "2026-11-30 09:00:00",
         "assignment"))
    ctx.store.conn.commit()
    get_tool("suggestions").handler(ctx, "what should i do next")
    assert "deadline:1" in ctx.said[-1]
    ctx.store.close()


def test_knowledge_tool_cites_sources(tmp_path, monkeypatch):
    ctx = _ctx(tmp_path)

    class _Brain:
        def answer(self, query):
            return "DBMS is a Database Management System.", ["notes/dbms.txt"]

    # The service imports SecondBrain lazily inside ask_knowledge;
    # patch the module attribute it resolves from.
    import peter.secondbrain as _sb

    monkeypatch.setattr(_sb, "SecondBrain", lambda *a, **k: _Brain())
    get_tool("knowledge_ask").handler(ctx, "ask my notes about DBMS")
    assert "Sources: notes/dbms.txt" in ctx.said[-1]
    ctx.store.close()


def test_knowledge_tool_no_match_is_honest(tmp_path, monkeypatch):
    ctx = _ctx(tmp_path)
    import peter.secondbrain as _sb

    class _EmptyBrain:
        def answer(self, query):
            return None, []

    monkeypatch.setattr(_sb, "SecondBrain", lambda *a, **k: _EmptyBrain())
    get_tool("knowledge_ask").handler(ctx, "ask my notes about flux")
    assert "couldn't find anything" in ctx.said[-1]
    ctx.store.close()


def test_goal_tool_add_progress_report(tmp_path) -> None:
    ctx = _ctx(tmp_path)
    tool = get_tool("goal_track")
    tool.handler(ctx, "add a goal read 12 books target 12 books")
    assert "Goal added" in ctx.said[-1]
    tool.handler(ctx, "my goals")
    assert "read 12 books" in ctx.said[-1].lower()
    tool.handler(ctx, "add progress 1 6")
    assert "50.0%" in ctx.said[-1]
    tool.handler(ctx, "goal 1")
    assert "50.0%" in ctx.said[-1]
    ctx.store.close()


def test_productivity_tool(tmp_path) -> None:
    ctx = _ctx(tmp_path)
    get_tool("productivity_report").handler(ctx, "productivity report")
    assert "Productivity" in ctx.said[-1]
    assert "Study time:" in ctx.said[-1]
    ctx.store.close()


def test_router_routes_phase6_phrases() -> None:
    assert route("plan my day").tool.name == "day_plan"
    assert route("what should i do next").tool.name == "suggestions"
    assert route("productivity report").tool.name == "productivity_report"
    assert route("my goals").tool.name == "goal_track"
    # The older tools keep their own phrases.
    assert route("remind me every day at 8 am to drink water").tool.name \
        == "schedule_reminder"
    assert route("search my notes for DBMS").tool.name == "search_notes"
