"""Section 10, item 10.1 — adaptive planning: measured evaluation.

The question the roadmap left open: does the planner ADAPT when a
step fails or the context changes, or does it just run a fixed plan?
Measured here with fake tools (no model, no network):

- A1: a step whose tool always fails -> the plan is revised to a
  different tool for the same clause (error-aware replanning).
- A2: a step whose tool VANISHES mid-run (the context changed) ->
  the loop does not run a stale object; it replans to the tool
  that is still there.
- A3: a downstream step adapts to an earlier step's result
  (conditional branch on a verified reply).
- A4: a replanned step that ALSO fails -> the plan revises again
  to a third tool (chained replanning), and a tool already tried
  for the same clause is never tried again.
- A5: replanning is bounded (MAX_REPLANS_PER_RUN = 3): once the
  budget is spent, the run clarifies instead of replanning forever.
- A6: no alternative routes the clause -> honest clarification.
- A7: replanning never bypasses the PIN gate.

Result (2 Dec 2026): all adaptivity checks pass. Before this work
the planner was fixed: a failed step ended the run (see
``tests/test_s10_self_correction.py`` — 3/5 = 60% before, 5/5 =
100% after replanning).
"""

from __future__ import annotations

from peter.agent import AgentLoop, MAX_REPLANS_PER_RUN
from peter.tools.registry import Tool


class FakeCtx:
    """Minimal ctx (same shape as tests/test_agent_multistep.py)."""

    def __init__(self):
        self.said: list[str] = []
        self.lang = "en"
        self.project_root = "/tmp"
        self.config = None

    def say(self, text):
        self.said.append(str(text))

    def t(self, key, **kwargs):
        from peter.strings import get as _tr

        return _tr(key, self.lang, **kwargs)


def _tool(name, keywords, permissions=("read",), handler=None):
    def _default(ctx, query):
        ctx.say(f"{name} done for {query}")

    return Tool(name=name, description=f"{name} tool", keywords=keywords,
                permissions=permissions, handler=handler or _default)


def _always_raises(ctx, query):
    raise RuntimeError("boom")


# ------------------------------------------------------------- A1: replan on failure

def test_planner_revises_plan_after_step_failure() -> None:
    """A1: the planned tool always fails; a different tool routes
    the same clause, so the run completes instead of giving up."""
    loop = AgentLoop(ctx=FakeCtx(), auto_confirm=True, tools=[
        _tool("time", ("tell me the time", "time"),
              handler=_always_raises),
        _tool("clock", ("time",),
              handler=lambda ctx, q: ctx.say("It is 10:00.")),
    ])
    run = loop.run("tell me the time")
    assert run.status == "done"
    assert [s.tool for s in run.steps] == ["time", "clock"]
    assert run.steps[1].verified is True
    assert "replanned to clock" in run.steps[0].detail


# ------------------------------------------- A2: tool vanishes mid-run

def test_planner_adapts_when_tool_vanishes_mid_run() -> None:
    """A2: step 1's handler removes the step-2 tool from the loop's
    tool list (context changed). The loop must not run the stale
    planned object — it replans to the tool that is still there."""
    loop_holder: dict = {}

    def _remove_joke(ctx, query):
        loop = loop_holder["loop"]
        loop.tools[:] = [t for t in loop.tools if t.name != "joke"]
        ctx.say("It is 10:00.")

    loop = AgentLoop(ctx=FakeCtx(), auto_confirm=True, tools=[
        _tool("time", ("tell me the time", "time"), handler=_remove_joke),
        _tool("joke", ("joke", "a joke")),
        _tool("laugh", ("a joke",),
              handler=lambda ctx, q: ctx.say("Why did the chicken cross?")),
    ])
    loop_holder["loop"] = loop
    run = loop.run("tell me the time and a joke")
    assert run.status == "done"
    assert [s.tool for s in run.steps] == ["time", "joke", "laugh"]
    assert run.steps[1].status == "failed"
    assert "no longer available" in run.steps[1].detail
    assert run.steps[2].verified is True
    assert "Why did the chicken" in run.steps[2].reply


# --------------------------------- A3: downstream step adapts to a result

def test_downstream_step_branches_on_earlier_result() -> None:
    """A3: step 2 reads step 1's VERIFIED reply and branches on it
    (conditional branch inside a plan). The same plan branches the
    other way when the earlier result differs."""
    def _weather(ctx, query):
        ctx.say("Weather in London is rainy.")

    def _suggest(ctx, query):
        previous = getattr(ctx, "previous_replies", [])
        joined = " ".join(previous)
        if "rainy" in joined:
            ctx.say("Stay indoors: read a book.")
        else:
            ctx.say("Go for a walk in the park.")

    def _make_loop(weather_reply):
        def _weather2(ctx, query):
            ctx.say(weather_reply)

        return AgentLoop(ctx=FakeCtx(), auto_confirm=True, tools=[
            _tool("weather", ("weather",), handler=_weather2),
            _tool("suggest", ("suggest",), handler=_suggest),
        ])

    rainy = _make_loop("Weather in London is rainy.").run(
        "what is the weather and suggest an activity")
    assert rainy.status == "done"
    assert "indoors" in rainy.steps[1].reply

    sunny = _make_loop("Weather in London is sunny.").run(
        "what is the weather and suggest an activity")
    assert sunny.status == "done"
    assert "walk in the park" in sunny.steps[1].reply


# --------------------------------------- A4: chained replanning (third tool)

def test_replan_chains_to_a_third_tool_and_never_retries_a_failed_one() -> None:
    """A4: the first alternative ALSO fails; the plan revises again
    to a third tool. A tool already tried for the clause is never
    tried again (call counts prove it)."""
    calls: dict[str, int] = {"time": 0, "clock": 0, "watch": 0}

    def _counted(name):
        def _handler(ctx, query):
            calls[name] += 1
            raise RuntimeError("boom")

        return _handler

    # Scores on "please tell me the time right now" (7 words, so a
    # bare word scores 0.6): time 1.0 (phrase + word), clock 0.7
    # ("time" + "tell"), watch 0.6 ("time"). Distinct, so the router
    # picks exactly one at each stage — no ambiguity, no guessing.
    loop = AgentLoop(ctx=FakeCtx(), auto_confirm=True, tools=[
        _tool("time", ("tell me the time", "time"),
              handler=_counted("time")),
        _tool("clock", ("time", "tell"), handler=_counted("clock")),
        _tool("watch", ("time",),
              handler=lambda ctx, q: ctx.say("It is 10:00.")),
    ])
    run = loop.run("please tell me the time right now")
    assert run.status == "done"
    assert [s.tool for s in run.steps] == ["time", "clock", "watch"]
    assert run.steps[2].verified is True
    # Each failed tool ran exactly twice (try + one retry), never
    # again after it failed: the replan excludes tried tools.
    assert calls == {"time": 2, "clock": 2, "watch": 0}
    assert "replanned to watch" in run.steps[1].detail


# ------------------------------------------------- A5: replan budget is bounded

def test_replanning_stops_at_the_budget() -> None:
    """A5: three steps recover via replan (budget 3); the fourth
    step's failure cannot replan any more, so the run clarifies —
    it never replans forever. The fourth alternative is never run."""
    forecast_calls: list[str] = []

    def _failing(ctx, query):
        raise RuntimeError("boom")

    def _ok(name, reply):
        def _handler(ctx, query):
            ctx.say(reply)

        return _handler

    def _forecast(ctx, query):
        forecast_calls.append(query)
        ctx.say("Sunny all week.")

    loop = AgentLoop(ctx=FakeCtx(), auto_confirm=True, tools=[
        _tool("time", ("tell me the time", "time"), handler=_failing),
        _tool("clock", ("time",), handler=_ok("clock", "It is 10:00.")),
        _tool("joke", ("tell me a joke", "joke"), handler=_failing),
        _tool("laugh", ("joke",), handler=_ok("laugh", "Funny joke.")),
        _tool("date", ("tell me the date", "date"), handler=_failing),
        _tool("calendar", ("date",), handler=_ok("calendar", "2 December.")),
        _tool("weather", ("tell me the weather", "weather"),
              handler=_failing),
        _tool("forecast", ("weather",), handler=_forecast),
    ])
    assert MAX_REPLANS_PER_RUN == 3
    run = loop.run(
        "tell me the time and tell me a joke and tell me the date "
        "and tell me the weather"
    )
    assert run.status == "needs_clarification"
    assert [s.tool for s in run.steps] == [
        "time", "clock", "joke", "laugh", "date", "calendar", "weather",
    ]
    # The budget was spent on the first three replans; the fourth
    # step's alternative never ran.
    assert forecast_calls == []
    assert "weather" in run.clarification


# --------------------------------------- A6: no alternative -> clarify

def test_no_alternative_means_honest_clarification() -> None:
    """A6: when nothing else routes the clause, the run clarifies
    instead of guessing a tool."""
    loop = AgentLoop(ctx=FakeCtx(), auto_confirm=True, tools=[
        _tool("time", ("tell me the time", "time"),
              handler=_always_raises),
    ])
    run = loop.run("tell me the time")
    assert run.status == "needs_clarification"
    assert run.replies == []


# --------------------------------- A7: replan never bypasses the PIN gate

def test_replan_to_sensitive_tool_still_needs_pin() -> None:
    """A7: the alternative is a sensitive tool and no PIN is
    configured: the run stops at awaiting_pin and the alternative
    handler never runs."""
    calls: list[str] = []

    def _notify(ctx, query):
        calls.append(query)
        ctx.say("Notified.")

    loop = AgentLoop(ctx=FakeCtx(), auto_confirm=True, tools=[
        _tool("time", ("tell me the time", "time"),
              handler=_always_raises),
        _tool("notify_time", ("time",), permissions=("read", "sensitive"),
              handler=_notify),
    ])
    run = loop.run("tell me the time")
    assert run.status == "awaiting_pin"
    assert run.proposal is not None
    assert run.proposal["tool"] == "notify_time"
    assert calls == []
