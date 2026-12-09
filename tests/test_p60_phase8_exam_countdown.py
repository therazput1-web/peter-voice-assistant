"""PETER 6.0 Phase 8 — exam_countdown dedicated registry Tool.

The countdown already existed as ``peter.deadlines.exam_countdown``
with ``exam_countdown_handler`` in ``peter.skills_study`` (reached
via the legacy router and via the ``date`` tool's exam dispatch);
this phase gives it a dedicated registry Tool (78 -> 79 tools) so
the router can score it directly. The handler is unchanged, so
every reply below is the same reply the legacy path gave.

Read-only (``read``): it reports the stored exam date and the days
left and changes no state — no confirmation or PIN gate applies.

Keyword note: the tool claims "exam countdown" and "what is my
exam date". "my exam date" and "exam kitne din" are deliberately
NOT keywords — each ties 0.9/0.9 with the ``date`` tool's bare
"date"/"din" in a short query and no router tie-break resolves
phrase-vs-full-confidence-bare-word, so the router would abstain;
both forms still reach this same handler through the ``date``
tool's exam dispatch, with the identical reply. The bare "exam
date" form stays with the legacy ``exam_set`` flow (rw08).

No microphone, speaker, model or internet is needed: every
Assistant here runs in text mode on temp dirs with the fictional
Alex profile.
"""

from __future__ import annotations

import datetime
import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from peter.assistant import Assistant  # noqa: E402
from peter.config import Config  # noqa: E402
from peter.deadlines import DEADLINES_FILE, set_exam  # noqa: E402
from peter.knowledge import PROFILE_ENV_VAR  # noqa: E402
from peter.router import route  # noqa: E402
from peter.skills_study import exam_countdown_handler, exam_set  # noqa: E402
from peter.strings import get as _tr  # noqa: E402
from peter.tools import all_tools, get_tool  # noqa: E402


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


def _set_exam(tmp_path, days_from_today: int) -> datetime.date:
    """Store an exam ``days_from_today`` away; return its date."""
    date = datetime.date.today() + datetime.timedelta(days=days_from_today)
    set_exam(os.path.join(str(tmp_path), DEADLINES_FILE), date)
    return date


def _exam_tool():
    """The registered tool (asserted present, so mypy sees Tool)."""
    tool = get_tool("exam_countdown")
    assert tool is not None
    return tool


# ----------------------------------------------------------------------
# Registration
# ----------------------------------------------------------------------

def test_exam_countdown_tool_registered_exactly_once() -> None:
    tool = get_tool("exam_countdown")
    assert tool is not None
    assert tool.handler is exam_countdown_handler
    assert tool.description == "Days left until the exam"
    assert "exam countdown" in tool.keywords
    assert "what is my exam date" in tool.keywords
    names = [t.name for t in all_tools()]
    assert names.count("exam_countdown") == 1
    assert len(names) == 79 and len(set(names)) == 79


def test_exam_countdown_tool_is_read_only() -> None:
    tool = get_tool("exam_countdown")
    assert tool is not None
    assert tool.permissions == ("read",)
    assert tool.read_only is True


# ----------------------------------------------------------------------
# Routing
# ----------------------------------------------------------------------

def test_exam_countdown_routes_to_the_tool() -> None:
    for query in ("exam countdown", "exam countdown please",
                  "my exam countdown", "what is my exam date"):
        result = route(query)
        assert result.tool is not None, query
        assert result.tool.name == "exam_countdown", query
        assert not result.ambiguous, query


def test_exam_date_forms_still_reach_the_countdown() -> None:
    """"my exam date" / "exam kitne din" route via the date tool,
    whose exam dispatch calls this same handler — the reply is
    identical, and the route stays unambiguous (see module docstring
    for why these forms are not keywords of this tool)."""
    for query in ("my exam date", "exam kitne din"):
        result = route(query)
        assert result.tool is not None, query
        assert result.tool.name == "date", query
        assert not result.ambiguous, query


def test_exam_set_form_stays_with_the_legacy_handler() -> None:
    assert route("exam on 15 january").tool is None
    from peter.skills import find_handler

    assert find_handler("exam on 15 january") is exam_set


def test_plain_date_still_routes_to_the_date_tool() -> None:
    result = route("what is the date")
    assert result.tool is not None and result.tool.name == "date"
    assert not result.ambiguous


# ----------------------------------------------------------------------
# Handler replies (via the tool's handler, FakeCtx + temp project dir)
# ----------------------------------------------------------------------

def test_tool_handler_reports_days_left(tmp_path) -> None:
    date = _set_exam(tmp_path, 10)
    ctx = FakeCtx(str(tmp_path))
    _exam_tool().handler(ctx, "exam countdown")
    assert ctx.said
    assert "10 days" in ctx.said[0]
    assert date.isoformat() in ctx.said[0]


def test_tool_handler_today_case(tmp_path) -> None:
    _set_exam(tmp_path, 0)
    ctx = FakeCtx(str(tmp_path))
    _exam_tool().handler(ctx, "exam countdown")
    assert ctx.said
    assert "today" in ctx.said[0].lower()


def test_tool_handler_no_exam_saved(tmp_path) -> None:
    ctx = FakeCtx(str(tmp_path))
    _exam_tool().handler(ctx, "exam countdown")
    assert ctx.said
    assert "No exam date saved yet" in ctx.said[0]


# ----------------------------------------------------------------------
# End to end through the real Assistant (benchmark rw09/rw38/rw39)
# ----------------------------------------------------------------------

def test_assistant_exam_countdown_end_to_end(tmp_path, monkeypatch) -> None:
    _set_exam(tmp_path, 10)
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("exam countdown")
    reply = "\n".join(said)
    assert "exam" in reply.lower()
    assert "10 days" in reply


def test_assistant_exam_date_forms_end_to_end(tmp_path, monkeypatch) -> None:
    _set_exam(tmp_path, 10)
    made, said = _assistant(tmp_path, monkeypatch)
    for query in ("my exam date", "what is my exam date"):
        before = len(said)
        made.handle(query)
        reply = "\n".join(said[before:])
        assert "exam" in reply.lower(), query
        assert "10 days" in reply, query
