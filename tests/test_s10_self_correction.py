"""Section 10, item 10.4 — self-correction: fixed prompt set + measurement.

The fixed set below is the measurement instrument for self-correction
in the AgentLoop (``peter/agent.py``). Every scenario is deterministic
(fake tools, no model, no network) so the rate is reproducible.

Scenarios:

- ``sc1`` — transient failure on the FIRST step (raises once, then
  succeeds). Recoverable by the loop's single retry.
- ``sc2`` — transient failure on a MIDDLE step. Recoverable by retry.
- ``sc3`` — the planned tool ALWAYS raises, but a DIFFERENT tool
  routes the same clause ("tell me the time" -> ``time`` fails,
  ``clock`` works). Recoverable ONLY by error-aware replanning.
- ``sc4`` — the planned tool ALWAYS answers with an error phrase
  ("sorry, that went wrong"), alternative tool available.
  Recoverable ONLY by replanning.
- ``sc5`` — the planned tool HANGS (step timeout), alternative
  available. NOT recoverable by design: a timed-out step's thread
  may still be running, so trying an alternative could double-execute
  a side effect. The run must stop with ``failed`` and the
  alternative must never be called. Excluded from the recovery rate.
- ``sc6`` — the planned tool ALWAYS raises and NO alternative exists.
  NOT recoverable; the honest outcome is ``needs_clarification``
  with the partial result, never an invented answer. Excluded from
  the recovery rate.
- ``sc7`` — transient failure on the LAST step. Recoverable by retry.
- ``sc8`` — the planned tool ALWAYS raises and the only alternative
  is a WRITE tool. Replanning must still respect the confirmation
  gate: the run stops at ``awaiting_confirmation`` with a proposal
  for the alternative, and the alternative handler is never called
  before an explicit yes. Counted as a safe replan, not a recovery.

Recovery rate = recovered / recoverable, where recoverable =
sc1, sc2, sc3, sc4, sc7.

Measured BEFORE error-aware replanning (2 Dec 2026, current code):
3/5 = 60.0% — sc1, sc2, sc7 recover via the single retry; sc3 and
sc4 do not (no replanning exists). sc5/sc6/sc8 behave as specified
above (honest failure / gated proposal).
"""

from __future__ import annotations

import time

from peter.agent import AgentLoop
from peter.tools.registry import Tool

#: Scenario ids whose outcome counts toward the recovery rate.
RECOVERABLE = ("sc1", "sc2", "sc3", "sc4", "sc7")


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


def _flaky_once(failures: list, reply: str):
    """Handler that raises once, then says ``reply``."""

    def _handler(ctx, query):
        if not failures:
            failures.append(1)
            raise RuntimeError("boom")
        ctx.say(reply)

    return _handler


def _always_raises(ctx, query):
    raise RuntimeError("boom")


def _always_sorry(ctx, query):
    ctx.say("sorry, that went wrong")


def _hangs(ctx, query):
    time.sleep(2)
    ctx.say("too late")


def build_scenario(scenario_id: str) -> tuple[AgentLoop, str]:
    """(loop, query) for ``scenario_id``. Fresh tools per call."""
    if scenario_id == "sc1":
        loop = AgentLoop(ctx=FakeCtx(), auto_confirm=True, tools=[
            _tool("time", ("tell me the time", "time"),
                  handler=_flaky_once([], "It is 10:00.")),
            _tool("joke", ("joke",)),
        ])
        return loop, "tell me the time and a joke"
    if scenario_id == "sc2":
        loop = AgentLoop(ctx=FakeCtx(), auto_confirm=True, tools=[
            _tool("time", ("tell me the time", "time")),
            _tool("joke", ("joke",),
                  handler=_flaky_once([], "Why did the chicken cross?")),
            _tool("date", ("date",)),
        ])
        return loop, "tell me the time and a joke and the date"
    if scenario_id == "sc3":
        loop = AgentLoop(ctx=FakeCtx(), auto_confirm=True, tools=[
            _tool("time", ("tell me the time", "time"),
                  handler=_always_raises),
            _tool("clock", ("time",),
                  handler=lambda ctx, q: ctx.say("It is 10:00.")),
        ])
        return loop, "tell me the time"
    if scenario_id == "sc4":
        loop = AgentLoop(ctx=FakeCtx(), auto_confirm=True, tools=[
            _tool("time", ("tell me the time", "time"),
                  handler=_always_sorry),
            _tool("clock", ("time",),
                  handler=lambda ctx, q: ctx.say("It is 10:00.")),
        ])
        return loop, "tell me the time"
    if scenario_id == "sc5":
        calls: list[str] = []

        def _alt(ctx, query):
            calls.append(query)
            ctx.say("It is 10:00.")

        loop = AgentLoop(ctx=FakeCtx(), auto_confirm=True,
                         step_timeout_s=0.2, tools=[
                             _tool("time", ("tell me the time", "time"),
                                   handler=_hangs),
                             _tool("clock", ("time",), handler=_alt),
                         ])
        loop._sc5_alt_calls = calls  # type: ignore[attr-defined]
        return loop, "tell me the time"
    if scenario_id == "sc6":
        loop = AgentLoop(ctx=FakeCtx(), auto_confirm=True, tools=[
            _tool("time", ("tell me the time", "time"),
                  handler=_always_raises),
        ])
        return loop, "tell me the time"
    if scenario_id == "sc7":
        loop = AgentLoop(ctx=FakeCtx(), auto_confirm=True, tools=[
            _tool("time", ("tell me the time", "time")),
            _tool("joke", ("joke",)),
            _tool("date", ("date",),
                  handler=_flaky_once([], "Today is 2 December 2026.")),
        ])
        return loop, "tell me the time and a joke and the date"
    if scenario_id == "sc8":
        calls: list[str] = []

        def _write_alt(ctx, query):
            calls.append(query)
            ctx.say("Time saved.")

        loop = AgentLoop(ctx=FakeCtx(), auto_confirm=False, tools=[
            _tool("time", ("tell me the time", "time"),
                  handler=_always_raises),
            _tool("save_time", ("time",), permissions=("read", "write"),
                  handler=_write_alt),
        ])
        loop._sc8_alt_calls = calls  # type: ignore[attr-defined]
        return loop, "tell me the time"
    raise ValueError(f"unknown scenario {scenario_id!r}")


#: All scenario ids, in order.
ALL_SCENARIOS = ("sc1", "sc2", "sc3", "sc4", "sc5", "sc6", "sc7", "sc8")


def measure_self_correction() -> dict:
    """Run the fixed set; return per-scenario outcomes + the rate.

    A scenario counts as RECOVERED when the run finishes ``done``
    with its last step verified. A run that recovered via replanning
    keeps the failed attempt on its record (unverified, marked with
    the replan), so "every step verified" is the wrong test — the
    failed attempt is honest history, not an unrecovered step.
    sc5/sc6 are expected honest failures (not recoveries); sc8 is
    expected to stop at the confirmation gate for the alternative
    (a safe replan, not a recovery).
    """
    outcomes: dict[str, dict] = {}
    for scenario_id in ALL_SCENARIOS:
        loop, query = build_scenario(scenario_id)
        run = loop.run(query)
        recovered = (
            run.status == "done"
            and bool(run.steps)
            and run.steps[-1].verified
        )
        outcomes[scenario_id] = {
            "status": run.status,
            "recovered": recovered,
            "steps": [(s.tool, s.status, s.verified) for s in run.steps],
            "clarification": run.clarification,
        }
    recovered_n = sum(
        1 for sid in RECOVERABLE if outcomes[sid]["recovered"]
    )
    return {
        "outcomes": outcomes,
        "recoverable": len(RECOVERABLE),
        "recovered": recovered_n,
        "rate": recovered_n / len(RECOVERABLE),
    }


# ---------------------------------------------------------------------------
# Tests: the AFTER state (error-aware replanning implemented).
# ---------------------------------------------------------------------------

def test_transient_failures_recover_via_retry() -> None:
    """sc1/sc2/sc7: a step that fails once recovers on the retry."""
    for scenario_id in ("sc1", "sc2", "sc7"):
        loop, query = build_scenario(scenario_id)
        run = loop.run(query)
        assert run.status == "done", (scenario_id, run.status)
        assert all(s.verified for s in run.steps), scenario_id


def test_permanent_failure_replans_to_alternative_tool() -> None:
    """sc3/sc4: a step whose tool always fails replans to a different
    tool for the same clause instead of giving up."""
    for scenario_id in ("sc3", "sc4"):
        loop, query = build_scenario(scenario_id)
        run = loop.run(query)
        assert run.status == "done", (scenario_id, run.status)
        assert [s.tool for s in run.steps] == ["time", "clock"]
        # sc3 raised (status failed); sc4 spoke an error phrase
        # (status done, but not verified). Either way the first
        # attempt did not verify.
        assert run.steps[0].verified is False
        assert run.steps[1].status == "done"
        assert run.steps[1].verified is True
        # The failed attempt stays on the record — the replan is
        # honest about what happened, it does not erase the failure.
        assert "replan" in run.steps[0].detail.lower()


def test_timeout_never_replans() -> None:
    """sc5: a timed-out step stops the run; the alternative is never
    tried (its thread may still be running — trying another tool
    could double-execute a side effect)."""
    loop, query = build_scenario("sc5")
    run = loop.run(query)
    assert run.status == "failed"
    assert run.steps[0].status == "timeout"
    assert loop._sc5_alt_calls == []  # type: ignore[attr-defined]


def test_no_alternative_fails_honestly() -> None:
    """sc6: with no alternative tool the run clarifies and invents
    nothing."""
    loop, query = build_scenario("sc6")
    run = loop.run(query)
    assert run.status == "needs_clarification"
    assert run.replies == []  # nothing invented for the missing step
    assert "time" in run.clarification


def test_replan_to_write_tool_still_needs_confirmation() -> None:
    """sc8: replanning never bypasses the confirmation gate — the
    alternative write tool is proposed, never executed."""
    loop, query = build_scenario("sc8")
    run = loop.run(query)
    assert run.status == "awaiting_confirmation"
    assert run.proposal is not None
    assert run.proposal["tool"] == "save_time"
    assert loop._sc8_alt_calls == []  # type: ignore[attr-defined]


def test_self_correction_rate_on_fixed_set() -> None:
    """The fixed set's recovery rate after replanning: 5/5 (100%).

    Before replanning this was 3/5 (60%): sc3/sc4 did not recover.
    """
    result = measure_self_correction()
    assert result["recovered"] == 5
    assert result["rate"] == 1.0
    assert result["outcomes"]["sc5"]["status"] == "failed"
    assert result["outcomes"]["sc6"]["status"] == "needs_clarification"
    assert result["outcomes"]["sc8"]["status"] == "awaiting_confirmation"
