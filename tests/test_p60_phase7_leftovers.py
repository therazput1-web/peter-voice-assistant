"""PETER 6.0 Phase 7 — benchmark leftovers.

ms67/ms68: ``__prime__`` / ``__sqrt__`` internal plan steps in
``peter/agent.py`` (same shape as ``__arithmetic__`` /
``__coin_flip__``: deterministic, stdlib-only, NOT registry tools).
ms75/ms76: the ``good_morning`` registry Tool (77 -> 78 tools) so the
agent loop can place the "good morning" clause next to the time
clause; its handler forwards translate requests to the translate
skill (benchmark tf04 guard).
rw11: the ``timetable_today`` command in ``peter/skills.py`` answers
from the real stored timetable.json, never inventing classes.
rw38/rw39: ``exam_countdown`` owns the "my exam date" form
(``peter/skills_study.py`` keywords + the ``date`` tool dispatcher
in ``peter/tools/date.py`` — the router claims the query for the
date tool first).
rw40: the show/list branch in ``expenses_handler``.

No microphone, speaker, model or internet is needed: the
morning-briefing news/weather fetchers are stubbed where the
good-morning handler runs, and every Assistant here runs in text
mode on temp dirs with the fictional Alex profile.
"""

from __future__ import annotations

import datetime
import json
import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from evals.benchmarks.run_benchmark import score_reply  # noqa: E402
from peter.agent import (  # noqa: E402
    AgentLoop,
    _extract_prime_number,
    _extract_sqrt_number,
    _is_prime,
)
from peter.assistant import Assistant  # noqa: E402
from peter.config import Config  # noqa: E402
from peter.knowledge import PROFILE_ENV_VAR  # noqa: E402
from peter.router import route  # noqa: E402
from peter.skills import expenses_handler, find_handler, timetable_today  # noqa: E402
from peter.skills_study import exam_countdown_handler, exam_set  # noqa: E402
from peter.strings import get as _tr  # noqa: E402
from peter.tools import all_tools as _real_tools  # noqa: E402
from peter.tools import get_tool  # noqa: E402
from peter.tools.good_morning import _good_morning_handler  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS_PATH = os.path.join(ROOT, "evals", "benchmarks", "prompts.json")


def _load_prompts():
    with open(PROMPTS_PATH, encoding="utf-8") as fh:
        return json.load(fh)


class FakeCtx:
    """Minimal ctx with real string lookups (as the benchmark uses)."""

    def __init__(self, project_root="/tmp"):
        self.said: list[str] = []
        self.lang = "en"
        self.project_root = project_root
        self.config = SimpleNamespace(display_name="Alex",
                                      default_city="")

    def say(self, text):
        self.said.append(str(text))

    def t(self, key, **kwargs):
        return _tr(key, self.lang, **kwargs)


def _assistant(tmp_path, monkeypatch):
    monkeypatch.setenv(PROFILE_ENV_VAR, str(tmp_path / "profile"))
    made = Assistant(Config.load(None), project_root=str(tmp_path),
                     text_mode=True)
    said: list[str] = []
    made.say = said.append  # type: ignore[method-assign]
    return made, said


def _real_loop(project_root="/tmp", **kwargs):
    """AgentLoop over the real registry (auto_confirm on)."""
    kwargs.setdefault("auto_confirm", True)
    return AgentLoop(ctx=FakeCtx(project_root), tools=_real_tools(),
                     **kwargs)


def _stub_briefing_fetchers(monkeypatch):
    """Morning-briefing news/weather without the network."""
    monkeypatch.setattr("peter.skills._fetch_news_titles",
                        lambda limit=3: [])
    monkeypatch.setattr("peter.skills._fetch_weather_text",
                        lambda city: None)


# ----------------------------------------------------------------------
# ms67 — prime detector
# ----------------------------------------------------------------------

def test_prime_detector_extracts_the_number() -> None:
    assert _extract_prime_number("is 17 a prime number") == 17
    assert _extract_prime_number("17 is a prime number") == 17
    assert _extract_prime_number("is 17 prime") == 17
    assert _extract_prime_number("is 18 a prime number") == 18


def test_prime_detector_ignores_other_clauses() -> None:
    assert _extract_prime_number("what is the time") is None
    assert _extract_prime_number("square root of 144") is None
    assert _extract_prime_number("calculate 45 * 12") is None
    # "prime minister" is not a prime check.
    assert _extract_prime_number("is 17 a prime minister") is None


def test_is_prime_values() -> None:
    assert _is_prime(2) and _is_prime(3) and _is_prime(17)
    assert not _is_prime(0) and not _is_prime(1)
    assert not _is_prime(18) and not _is_prime(25)


def test_loop_ms67_prime_and_time() -> None:
    loop = _real_loop()
    run = loop.run("is 17 a prime number and tell me the time")
    assert run.status == "done", run
    assert [s.tool for s in run.steps] == ["__prime__", "time"]
    assert all(s.verified for s in run.steps)
    assert "17 is a prime number" in run.steps[0].reply
    assert "It is" in run.steps[1].reply


def test_loop_ms67_composite_number() -> None:
    loop = _real_loop()
    run = loop.run("is 18 a prime number and tell me the time")
    assert run.status == "done", run
    assert [s.tool for s in run.steps] == ["__prime__", "time"]
    assert "18 is not a prime number" in run.steps[0].reply


# ----------------------------------------------------------------------
# ms68 — square-root detector
# ----------------------------------------------------------------------

def test_sqrt_detector_extracts_the_number() -> None:
    assert _extract_sqrt_number("square root of 144") == 144
    assert _extract_sqrt_number("what is the square root of 144") == 144
    assert _extract_sqrt_number("sqrt of 2") == 2


def test_sqrt_detector_ignores_other_clauses() -> None:
    assert _extract_sqrt_number("what is the time") is None
    assert _extract_sqrt_number("is 17 a prime number") is None
    assert _extract_sqrt_number("calculate 45 * 12") is None


def test_loop_ms68_sqrt_and_date() -> None:
    loop = _real_loop()
    run = loop.run("square root of 144 and tell me the date")
    assert run.status == "done", run
    assert [s.tool for s in run.steps] == ["__sqrt__", "date"]
    assert all(s.verified for s in run.steps)
    assert "The square root of 144 is 12." in run.steps[0].reply
    assert "Today is" in run.steps[1].reply


def test_loop_prime_and_sqrt_are_internal_plan_steps() -> None:
    """Internal steps are NOT registry tools and never enter the loop.

    The registry grew 77 -> 78 in Phase 7 (the good_morning Tool)
    and 78 -> 79 in Phase 8 (the exam_countdown Tool); the four
    internal steps are still not in it.
    """
    loop = _real_loop()
    names = [t.name for t in _real_tools()]
    assert len(names) == 79 and len(set(names)) == 79
    for internal in ("__arithmetic__", "__coin_flip__", "__prime__",
                     "__sqrt__"):
        assert internal not in names
        assert internal not in [t.name for t in loop.tools]


# ----------------------------------------------------------------------
# ms75/ms76 — good_morning registry Tool
# ----------------------------------------------------------------------

def test_good_morning_tool_registered_and_routed() -> None:
    tool = get_tool("good_morning")
    assert tool is not None
    assert tool.handler is _good_morning_handler
    assert "good morning" in tool.keywords
    result = route("good morning")
    assert result.tool is not None and result.tool.name == "good_morning"
    assert not result.ambiguous
    # The multi-turn greeting reaches it too (benchmark mt21).
    result = route("good morning peter")
    assert result.tool is not None and result.tool.name == "good_morning"


def test_loop_ms75_ms76_good_morning_and_time(tmp_path, monkeypatch) -> None:
    _stub_briefing_fetchers(monkeypatch)
    loop = _real_loop(str(tmp_path))
    for query in ("good morning and tell me the time",
                  "tell me the time and good morning"):
        run = loop.run(query)
        assert run.status == "done", query
        assert [s.tool for s in run.steps] == (
            ["good_morning", "time"] if query.startswith("good")
            else ["time", "good_morning"]
        ), query
        assert all(s.verified for s in run.steps), query
        joined = "\n".join(run.replies)
        assert "Good morning" in joined, query
        assert "It is" in joined, query


def test_good_morning_handler_forwards_translate_requests(monkeypatch) -> None:
    """tf04: "translate good morning to hindi" reaches translate.

    The router claims the query for good_morning (phrase 0.9 beats
    bare "translate" 0.6), so the tool's handler forwards it — the
    end-to-end reply is the translate skill's, not the briefing's.
    """
    calls: list[str] = []

    def _fake_translate(ctx, query):
        calls.append(query)
        ctx.say("could not reach the translation service")

    monkeypatch.setattr("peter.skills.translate", _fake_translate)
    ctx = FakeCtx()
    _good_morning_handler(ctx, "translate good morning to hindi")
    assert calls == ["translate good morning to hindi"]
    assert ctx.said == ["could not reach the translation service"]


def test_good_morning_handler_still_greets(monkeypatch) -> None:
    _stub_briefing_fetchers(monkeypatch)
    ctx = FakeCtx()
    _good_morning_handler(ctx, "good morning")
    assert ctx.said and "Good morning" in ctx.said[0]


# ----------------------------------------------------------------------
# rw11 — timetable
# ----------------------------------------------------------------------

def test_timetable_empty_answers_honestly(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("what is on my timetable today")
    reply = "\n".join(said)
    assert "timetable" in reply.lower()
    assert "empty" in reply.lower()
    assert find_handler("what is on my timetable today") is timetable_today


def test_timetable_lists_todays_classes(tmp_path, monkeypatch) -> None:
    weekday = datetime.datetime.now().strftime("%A").lower()
    with open(tmp_path / "timetable.json", "w", encoding="utf-8") as fh:
        json.dump({weekday: [{"time": "09:00", "subject": "DBMS"},
                             {"time": "10:00", "subject": "Python"}]}, fh)
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("what is on my timetable today")
    reply = "\n".join(said)
    assert "timetable" in reply.lower()
    assert "DBMS" in reply and "Python" in reply


def test_timetable_no_classes_today(tmp_path, monkeypatch) -> None:
    weekday = datetime.datetime.now().strftime("%A").lower()
    other = "monday" if weekday != "monday" else "tuesday"
    with open(tmp_path / "timetable.json", "w", encoding="utf-8") as fh:
        json.dump({other: [{"time": "09:00", "subject": "DBMS"}]}, fh)
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("what is on my timetable today")
    reply = "\n".join(said)
    assert "timetable" in reply.lower()
    assert "No classes" in reply
    assert "DBMS" not in reply


# ----------------------------------------------------------------------
# rw38/rw39 — exam date
# ----------------------------------------------------------------------

def test_exam_date_routes_to_countdown() -> None:
    assert find_handler("my exam date") is exam_countdown_handler
    assert find_handler("what is my exam date") is exam_countdown_handler
    # The set form stays with exam_set (rw08).
    assert find_handler("exam on 15 january") is exam_set


def test_exam_date_answers_with_exam(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    for query in ("my exam date", "what is my exam date"):
        before = len(said)
        made.handle(query)
        reply = "\n".join(said[before:])
        assert "exam" in reply.lower(), query


def test_exam_set_then_query(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("exam on 15 january")
    before = len(said)
    made.handle("my exam date")
    reply = "\n".join(said[before:])
    assert "exam" in reply.lower()
    assert "15" in reply


def test_date_tool_still_answers_plain_date() -> None:
    ctx = FakeCtx()
    get_tool("date").handler(ctx, "what is the date")
    assert ctx.said and "Today is" in ctx.said[0]


def test_date_tool_dispatches_exam_questions() -> None:
    ctx = FakeCtx()
    get_tool("date").handler(ctx, "my exam date")
    assert ctx.said and "exam" in ctx.said[0].lower()


# ----------------------------------------------------------------------
# rw40 — show expenses
# ----------------------------------------------------------------------

def test_show_expenses_empty(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("show my expenses")
    reply = "\n".join(said)
    assert "spent" in reply.lower()
    assert "not spent anything yet" in reply.lower()


def test_show_expenses_lists_recorded(tmp_path, monkeypatch) -> None:
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("kharcha 100 chai")
    made.handle("kharcha 250 books")
    before = len(said)
    made.handle("show my expenses")
    reply = "\n".join(said[before:])
    assert "spent" in reply.lower()
    assert "chai" in reply and "books" in reply
    assert "350" in reply


def test_show_expenses_handler_direct(tmp_path) -> None:
    ctx = FakeCtx(str(tmp_path))
    expenses_handler(ctx, "show my expenses")
    assert ctx.said and "spent" in ctx.said[0].lower()


# ----------------------------------------------------------------------
# End-to-end: the eight leftover prompts score through the runner
# ----------------------------------------------------------------------

TARGET_IDS = ("ms67", "ms68", "ms75", "ms76",
              "rw11", "rw38", "rw39", "rw40")


@pytest.mark.parametrize("prompt_id", TARGET_IDS)
def test_leftover_prompt_passes_end_to_end(tmp_path, monkeypatch,
                                           prompt_id) -> None:
    prompts = {p["id"]: p for p in _load_prompts()}
    prompt = prompts[prompt_id]
    made, said = _assistant(tmp_path, monkeypatch)
    _stub_briefing_fetchers(monkeypatch)
    monkeypatch.setattr("builtins.input", _raise_eof)
    if prompt.get("agent_loop"):
        loop = AgentLoop(ctx=made, store=made.store,
                         pin_session=getattr(made, "pin_session", None),
                         pin_configured=getattr(made, "pin_configured", False))
        run = loop.run(prompt["prompt"])
        reply = "\n".join(run.replies)
        passed, detail = score_reply(prompt, reply)
        assert run.status == "done", (prompt_id, run.status, reply)
        assert passed, (prompt_id, detail, reply)
    else:
        made.handle(prompt["prompt"])
        reply = "\n".join(said)
        passed, detail = score_reply(prompt, reply)
        assert passed, (prompt_id, detail, reply)


def _raise_eof(prompt: str = "") -> str:
    """stdin is EOF (benchmark runs redirect stdin from /dev/null)."""
    raise EOFError("EOF when reading a line")
