"""PETER 5.0 Section 10, item 10.20 — self-verification.

The loop's original verification only asked "did the handler speak,
and did it sound like an error?". Strengthened (``peter/verification.py``,
wired into ``AgentLoop.verify``): every tool result is now verified
against the step's OWN clause — type/shape checks, plausibility
checks, and per-tool shape checkers — and a failed verification
halts the chain (retry, then clarify). A registered verifier passing
no longer exempts the reply from these checks.
"""

import pytest

from peter.agent import AgentLoop
from peter.tools.registry import Tool
from peter.verification import (
    MAX_REPLY_CHARS,
    RESULT_CHECKERS,
    register_checker,
    verify_result,
)


class FakeCtx:
    """Minimal ctx: records what handlers say, answers t() plainly."""

    def __init__(self):
        self.said: list[str] = []
        self.config = None
        self.project_root = "/tmp"

    def say(self, text):
        self.said.append(str(text))

    def t(self, key, **kwargs):
        return key + (f" {kwargs}" if kwargs else "")


def _tool(name, keywords, permissions=("read",), handler=None):
    def _default(ctx, query):
        ctx.say(f"{name} done for {query}")

    return Tool(name=name, description=f"{name} tool", keywords=keywords,
                permissions=permissions, handler=handler or _default)


@pytest.fixture()
def _restore_checkers():
    saved = dict(RESULT_CHECKERS)
    yield
    RESULT_CHECKERS.clear()
    RESULT_CHECKERS.update(saved)


# --- verify_result ----------------------------------------------------------


def test_good_reply_verifies() -> None:
    assert verify_result("time", "It is 06:30 PM.",
                         "what is the time")[0] is True


def test_empty_and_non_string_replies_fail() -> None:
    assert verify_result("time", "", "what is the time")[0] is False
    assert verify_result("time", "   ", "what is the time")[0] is False
    assert verify_result("time", None, "what is the time")[0] is False
    assert verify_result("time", 42, "what is the time")[0] is False


def test_error_phrase_still_fails() -> None:
    ok, reason = verify_result("joke", "sorry, that went wrong",
                               "tell me a joke")
    assert ok is False and "error" in reason


def test_echo_of_the_request_is_not_an_answer() -> None:
    ok, reason = verify_result("time", "what is the time",
                               "what is the time")
    assert ok is False and "echoes" in reason
    # Punctuation/case differences do not hide an echo.
    ok, _ = verify_result("time", "What is the time?",
                          "what is the time")
    assert ok is False
    # But a real answer that merely contains the query passes.
    assert verify_result(
        "time", "The time is 06:30 PM.", "what is the time")[0] is True


def test_echo_check_needs_the_request() -> None:
    # Old callers pass no query: every other check still runs.
    assert verify_result("time", "It is 06:30 PM.")[0] is True
    assert verify_result("time", "", "")[0] is False


def test_bare_empty_values_are_not_answers() -> None:
    for reply in ("None", "null", "{}", "[]"):
        assert verify_result("time", reply, "what is the time")[0] is False
    # A bare number IS an answer (a conversion result).
    assert verify_result("convert", "3.11", "convert 5 km to miles")[0] is True


def test_implausibly_long_reply_fails() -> None:
    long_reply = "x" * (MAX_REPLY_CHARS + 1)
    ok, reason = verify_result("time", long_reply, "what is the time")
    assert ok is False and "long" in reason
    assert verify_result("time", "x" * MAX_REPLY_CHARS,
                         "what is the time")[0] is True


def test_arithmetic_checker_needs_a_number() -> None:
    assert verify_result("__arithmetic__",
                         "The answer is 540.", "calculate 45 * 12")[0] is True
    ok, reason = verify_result("__arithmetic__", "I cannot do that.",
                               "calculate 45 * 12")
    assert ok is False and "number" in reason


def test_coin_flip_checker_needs_heads_or_tails() -> None:
    assert verify_result("__coin_flip__", "Heads!", "flip a coin")[0] is True
    assert verify_result("__coin_flip__", "Tails!", "flip a coin")[0] is True
    assert verify_result("__coin_flip__", "Maybe.",
                         "flip a coin")[0] is False


def test_custom_checker_and_checker_error(_restore_checkers) -> None:
    register_checker("time",
                     lambda reply, query: ("06:30" in reply, "no clock time"))
    assert verify_result("time", "It is 06:30 PM.",
                         "what is the time")[0] is True
    assert verify_result("time", "It is late.",
                         "what is the time")[0] is False
    def _raising_checker(reply, query):
        raise RuntimeError("checker blew up")

    register_checker("time", _raising_checker)
    ok, reason = verify_result("time", "It is 06:30 PM.",
                               "what is the time")
    assert ok is False and "checker error" in reason


# --- loop level -------------------------------------------------------------


def test_parroted_reply_halts_the_chain() -> None:
    calls = {"date": 0}

    def _parrot(ctx, query):
        ctx.say(query)  # echoes the request instead of answering

    def _date(ctx, query):
        calls["date"] += 1
        ctx.say("today is Monday")

    loop = AgentLoop(ctx=FakeCtx(), tools=[
        _tool("time", ("time",), handler=_parrot),
        _tool("date", ("date",), handler=_date),
    ], auto_confirm=True)
    run = loop.run("tell me the time and tell me the date")
    assert run.status == "needs_clarification"
    assert run.steps[0].verified is False
    assert "echoes" in run.steps[0].detail
    assert calls["date"] == 0  # the chain halted; step 2 never ran


def test_none_reply_halts_the_chain() -> None:
    def _none(ctx, query):
        ctx.say("None")

    loop = AgentLoop(ctx=FakeCtx(), tools=[
        _tool("time", ("time",), handler=_none),
        _tool("date", ("date",)),
    ], auto_confirm=True)
    run = loop.run("tell me the time and tell me the date")
    assert run.status == "needs_clarification"
    assert run.steps[0].verified is False


def test_registered_verifier_pass_does_not_exempt_echo() -> None:
    def _parrot(ctx, query):
        ctx.say(query)

    loop = AgentLoop(
        ctx=FakeCtx(),
        tools=[_tool("time", ("time",), handler=_parrot)],
        auto_confirm=True,
        verifiers={"time": lambda reply, before: (True, "state ok")})
    run = loop.run("what is the time")
    assert run.status == "needs_clarification"
    assert run.steps[0].verified is False


def test_registered_verifier_pass_with_real_answer_still_passes() -> None:
    loop = AgentLoop(
        ctx=FakeCtx(),
        tools=[_tool("time", ("time",))],
        auto_confirm=True,
        verifiers={"time": lambda reply, before: (True, "state ok")})
    run = loop.run("what is the time")
    assert run.status == "done"
    assert run.steps[0].verified is True


def test_shape_checker_failure_halts_the_chain(_restore_checkers) -> None:
    register_checker("time",
                     lambda reply, query: ("06:30" in reply, "no clock time"))

    def _vague(ctx, query):
        ctx.say("It is late.")

    loop = AgentLoop(ctx=FakeCtx(), tools=[
        _tool("time", ("time",), handler=_vague),
        _tool("date", ("date",)),
    ], auto_confirm=True)
    run = loop.run("tell me the time and tell me the date")
    assert run.status == "needs_clarification"
    assert run.steps[0].verified is False
    assert "no clock time" in run.steps[0].detail


def test_arithmetic_step_verifies_its_number() -> None:
    loop = AgentLoop(ctx=FakeCtx(), tools=[_tool("time", ("time",))],
                     auto_confirm=True)
    run = loop.run("calculate 45 * 12")
    assert run.status == "done"
    assert run.steps[0].tool == "__arithmetic__"
    assert run.steps[0].verified is True
    assert "540" in run.steps[0].reply
