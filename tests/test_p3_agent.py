"""P3 items 72–74 — multi-step runs, pause/resume, live progress.

Item 72: AgentLoop supports MAX_STEPS=5 but was only tested at 2
steps. These tests prove 3-, 4- and 5-step runs end-to-end (mocked
tools, no model, no network) and that a 6-step request is still
refused with ``budget_exceeded`` — the cap stays 5 by design (see
``peter/agent.py``: plans longer than 5 compound error and the loop
has no replanning).

Item 73: pause() / resume() with state preserved mid-plan (steps
done, steps pending). Cancel still works and wins over a resume.

Item 74: live progress reporting — a caller subscribes a callback
and receives per-step events (step started/completed, current
step/total, status) plus run_started / run_finished.

Everything here runs against fakes — no model, no network.
"""

from peter.agent import AgentLoop
from peter.tools.registry import Tool


class FakeCtx:
    """Minimal ctx: records what handlers say."""

    def __init__(self):
        self.said: list[str] = []

    def say(self, text):
        self.said.append(str(text))

    def t(self, key, **kwargs):
        return key


def _tool(name, keywords, permissions=("read",), handler=None):
    def _default(ctx, query):
        ctx.say(f"{name} done")

    return Tool(name=name, description=f"{name} tool", keywords=keywords,
                permissions=permissions, handler=handler or _default)


def _loop(tools, **kwargs):
    kwargs.setdefault("auto_confirm", True)
    return AgentLoop(ctx=FakeCtx(), tools=tools, **kwargs)


# ------------------------------------------------------------- item 72

def test_three_step_run_completes_in_order() -> None:
    loop = _loop([
        _tool("time", ("time",)),
        _tool("joke", ("joke",)),
        _tool("news", ("news",)),
    ])
    run = loop.run("tell me the time and a joke and the news")
    assert run.status == "done"
    assert [s.tool for s in run.steps] == ["time", "joke", "news"]
    assert all(s.status == "done" and s.verified for s in run.steps)
    assert run.replies == ["time done", "joke done", "news done"]


def test_four_step_run_completes() -> None:
    loop = _loop([
        _tool("time", ("time",)),
        _tool("joke", ("joke",)),
        _tool("news", ("news",)),
        _tool("quote", ("quote",)),
    ])
    run = loop.run("time and joke and news and quote")
    assert run.status == "done"
    assert [s.tool for s in run.steps] == ["time", "joke", "news", "quote"]


def test_five_step_run_completes_at_the_cap() -> None:
    loop = _loop([
        _tool("time", ("time",)),
        _tool("joke", ("joke",)),
        _tool("news", ("news",)),
        _tool("quote", ("quote",)),
        _tool("date", ("date",)),
    ])
    run = loop.run("time and joke and news and quote and date")
    assert run.status == "done"
    assert len(run.steps) == 5
    assert [s.tool for s in run.steps] == [
        "time", "joke", "news", "quote", "date",
    ]


def test_six_step_request_is_still_refused() -> None:
    """The >5 refusal: the cap stays 5 by design (no replanning)."""
    loop = _loop([
        _tool("time", ("time",)),
        _tool("joke", ("joke",)),
        _tool("news", ("news",)),
        _tool("quote", ("quote",)),
        _tool("date", ("date",)),
    ])
    run = loop.run("time and joke and news and quote and date and time")
    assert run.status == "budget_exceeded"
    assert run.steps == []
    assert "5 steps" in run.clarification


def test_five_step_run_with_hinglish_connector() -> None:
    loop = _loop([
        _tool("time", ("time",)),
        _tool("joke", ("joke",)),
        _tool("news", ("news",)),
    ])
    run = loop.run("time batao aur joke aur news")
    assert run.status == "done"
    assert [s.tool for s in run.steps] == ["time", "joke", "news"]


# ------------------------------------------------------------- item 73

def test_pause_mid_plan_keeps_done_and_pending() -> None:
    ctx = FakeCtx()
    loop = AgentLoop(ctx=ctx, tools=[
        _tool("time", ("time",)),
        _tool("joke", ("joke",)),
        _tool("news", ("news",)),
    ], auto_confirm=True)

    def _pausing(ctx, query):
        loop.pause()  # pause requested from inside step 1
        ctx.say("time done")

    loop.tools[0] = _tool("time", ("time",), handler=_pausing)
    run = loop.run("time and joke and news")
    assert run.status == "paused"
    assert [s.tool for s in run.steps] == ["time"]
    assert run.steps[0].status == "done"
    # Steps pending are preserved in plan order, with confidence.
    assert [t.name for t, _ in run.pending] == ["joke", "news"]
    assert ctx.said == ["time done"]  # nothing after the pause ran


def test_resume_run_continues_pending_steps_in_order() -> None:
    ctx = FakeCtx()
    loop = AgentLoop(ctx=ctx, tools=[
        _tool("time", ("time",)),
        _tool("joke", ("joke",)),
        _tool("news", ("news",)),
    ], auto_confirm=True)

    def _pausing(ctx, query):
        loop.pause()
        ctx.say("time done")

    loop.tools[0] = _tool("time", ("time",), handler=_pausing)
    run = loop.run("time and joke and news")
    assert run.status == "paused"
    resumed = loop.resume_run(run)
    assert resumed is run  # the same run object is continued
    assert resumed.status == "done"
    assert [s.tool for s in resumed.steps] == ["time", "joke", "news"]
    assert resumed.pending == []
    assert resumed.replies == ["time done", "joke done", "news done"]


def test_pause_then_resume_flag_then_resume_run() -> None:
    ctx = FakeCtx()
    loop = AgentLoop(ctx=ctx, tools=[
        _tool("time", ("time",)),
        _tool("joke", ("joke",)),
    ], auto_confirm=True)

    def _pausing(ctx, query):
        loop.pause()
        ctx.say("time done")

    loop.tools[0] = _tool("time", ("time",), handler=_pausing)
    run = loop.run("time and joke")
    assert loop.paused is True
    loop.resume()  # clears the flag; the run still waits
    assert loop.paused is False
    assert run.status == "paused"  # resume() alone does not continue it
    resumed = loop.resume_run(run)
    assert resumed.status == "done"
    assert len(resumed.steps) == 2


def test_resume_run_on_a_finished_run_is_a_noop() -> None:
    loop = _loop([_tool("time", ("time",))])
    run = loop.run("what is the time")
    assert run.status == "done"
    assert loop.resume_run(run) is run
    assert len(run.steps) == 1


def test_pause_before_run_is_cleared_by_run() -> None:
    """A fresh run starts unpaused — pause only works mid-run."""
    loop = _loop([
        _tool("time", ("time",)),
        _tool("joke", ("joke",)),
    ])
    loop.pause()
    run = loop.run("time and joke")
    assert run.status == "done"
    assert len(run.steps) == 2


def test_cancel_after_pause_wins_over_resume() -> None:
    ctx = FakeCtx()
    loop = AgentLoop(ctx=ctx, tools=[
        _tool("time", ("time",)),
        _tool("joke", ("joke",)),
        _tool("news", ("news",)),
    ], auto_confirm=True)

    def _pausing(ctx, query):
        loop.pause()
        ctx.say("time done")

    loop.tools[0] = _tool("time", ("time",), handler=_pausing)
    run = loop.run("time and joke and news")
    assert run.status == "paused"
    loop.cancel()  # cancelled while paused
    resumed = loop.resume_run(run)
    assert resumed.status == "cancelled"
    # The pending steps never ran.
    assert [s.tool for s in resumed.steps] == ["time"]
    assert ctx.said == ["time done"]


def test_cancel_still_stops_before_next_step() -> None:
    """Cancel is unchanged by pause/resume (regression guard)."""
    ctx = FakeCtx()
    loop = AgentLoop(ctx=ctx, tools=[
        _tool("time", ("time",)),
        _tool("joke", ("joke",)),
    ], auto_confirm=True)

    def _cancelling(ctx, query):
        loop.cancel()
        ctx.say("time done")

    loop.tools[0] = _tool("time", ("time",), handler=_cancelling)
    run = loop.run("time and joke")
    assert run.status == "cancelled"
    assert len(run.steps) == 1
    assert [t.name for t, _ in run.pending] == ["joke"]


# ------------------------------------------------------------- item 74

def test_progress_callback_receives_step_events() -> None:
    events = []
    loop = _loop([
        _tool("time", ("time",)),
        _tool("joke", ("joke",)),
    ], on_progress=events.append)
    run = loop.run("time and joke")
    assert run.status == "done"
    kinds = [e["event"] for e in events]
    assert kinds == [
        "run_started",
        "step_started", "step_completed",
        "step_started", "step_completed",
        "run_finished",
    ]
    started = [e for e in events if e["event"] == "step_started"]
    assert [(e["step"], e["total"]) for e in started] == [(1, 2), (2, 2)]
    assert [e["tool"] for e in started] == ["time", "joke"]
    completed = [e for e in events if e["event"] == "step_completed"]
    assert [(e["step"], e["total"], e["status"]) for e in completed] == [
        (1, 2, "done"), (2, 2, "done"),
    ]
    assert all(e["verified"] is True for e in completed)
    finished = events[-1]
    assert finished["event"] == "run_finished"
    assert finished["status"] == "done"
    assert finished["completed"] == 2
    assert finished["total"] == 2


def test_progress_listener_added_and_removed() -> None:
    events = []
    loop = _loop([_tool("time", ("time",))])
    loop.add_progress_listener(events.append)
    loop.run("what is the time")
    assert events  # subscribed listener got events
    events.clear()
    loop.remove_progress_listener(events.append)
    # remove takes the same callable object, not a new closure:
    # re-subscribe properly, then remove, then run again.
    loop.add_progress_listener(events.append)
    assert loop._progress_listeners.count(events.append) == 1
    loop.remove_progress_listener(events.append)
    loop.run("what is the time")
    assert events == []


def test_progress_events_for_paused_run() -> None:
    events = []
    ctx = FakeCtx()
    loop = AgentLoop(ctx=ctx, tools=[
        _tool("time", ("time",)),
        _tool("joke", ("joke",)),
    ], auto_confirm=True, on_progress=events.append)

    def _pausing(ctx, query):
        loop.pause()
        ctx.say("time done")

    loop.tools[0] = _tool("time", ("time",), handler=_pausing)
    run = loop.run("time and joke")
    assert run.status == "paused"
    # Only step 1 started/completed; the run still finished (paused).
    assert [e["event"] for e in events] == [
        "run_started", "step_started", "step_completed", "run_finished",
    ]
    assert events[-1]["status"] == "paused"
    assert events[-1]["completed"] == 1
    # Resuming continues numbering: step 2 of 2, run_resumed first.
    events.clear()
    resumed = loop.resume_run(run)
    assert resumed.status == "done"
    assert [e["event"] for e in events] == [
        "run_resumed", "step_started", "step_completed", "run_finished",
    ]
    assert events[1]["step"] == 2 and events[1]["total"] == 2
    assert events[-1]["status"] == "done"


def test_progress_listener_that_raises_does_not_break_run() -> None:
    def _boom(event):
        raise RuntimeError("listener broke")

    events = []
    loop = _loop([
        _tool("time", ("time",)),
        _tool("joke", ("joke",)),
    ], on_progress=_boom)
    loop.add_progress_listener(events.append)
    run = loop.run("time and joke")
    assert run.status == "done"
    assert len(run.steps) == 2
    assert len(events) == 6  # the good listener still got everything


def test_progress_events_for_failed_step() -> None:
    events = []
    ctx = FakeCtx()

    def _flaky(ctx, query):
        raise RuntimeError("boom")

    loop = AgentLoop(ctx=ctx, tools=[
        _tool("time", ("time",), handler=_flaky),
    ], auto_confirm=True, on_progress=events.append)
    run = loop.run("what is the time")
    assert run.status == "needs_clarification"
    completed = [e for e in events if e["event"] == "step_completed"]
    assert len(completed) == 1
    assert completed[0]["status"] == "failed"
    assert completed[0]["verified"] is False
    assert events[-1]["event"] == "run_finished"
    assert events[-1]["status"] == "needs_clarification"
