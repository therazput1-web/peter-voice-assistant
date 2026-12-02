"""Real agent loop (Phase 2, A2.1 / 2C.15–2C.19; G4/G5)."""

import time

from peter.agent import AgentLoop
from peter.tools.registry import Tool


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


def _unlocked_pin_session(pin: str = "1234"):
    """A PIN session unlocked with ``pin`` (fictional test PIN)."""
    from peter.pin import PinSession, hash_pin

    session = PinSession()
    assert session.unlock(pin, hash_pin(pin))
    return session


def test_read_only_tool_executes() -> None:
    ctx = FakeCtx()
    loop = AgentLoop(ctx=ctx, tools=[_tool("time", ("time",))],
                     auto_confirm=True)
    run = loop.run("what is the time")
    assert run.status == "done"
    assert len(run.steps) == 1
    assert run.steps[0].tool == "time"
    assert run.steps[0].verified is True
    assert run.replies


def test_write_tool_needs_confirmation_then_runs() -> None:
    ctx = FakeCtx()
    loop = AgentLoop(ctx=ctx,
                     tools=[_tool("remember", ("remember",),
                                  permissions=("read", "write"))])
    run = loop.run("remember that my favourite colour is blue")
    assert run.status == "awaiting_confirmation"
    assert run.proposal["tool"] == "remember"
    assert ctx.said == []  # nothing executed yet
    confirmed = loop.confirm_and_run(run)
    assert confirmed.status == "done"
    assert confirmed.steps[0].status == "done"
    assert ctx.said


def test_compound_query_plans_two_steps() -> None:
    ctx = FakeCtx()
    loop = AgentLoop(ctx=ctx, tools=[
        _tool("time", ("time",)),
        _tool("joke", ("joke",)),
    ], auto_confirm=True)
    run = loop.run("tell me the time and a joke")
    assert run.status == "done"
    assert [s.tool for s in run.steps] == ["time", "joke"]


def test_unknown_query_asks_for_clarification() -> None:
    ctx = FakeCtx()
    loop = AgentLoop(ctx=ctx, tools=[_tool("time", ("time",))],
                     auto_confirm=True)
    run = loop.run("blorp zorp fizzle")
    assert run.status == "needs_clarification"
    assert run.clarification
    assert run.steps == []


def test_ambiguous_query_asks_which_one() -> None:
    ctx = FakeCtx()
    loop = AgentLoop(ctx=ctx, tools=[
        _tool("time", ("time",)),
        _tool("weather", ("weather",)),
    ], auto_confirm=True)
    run = loop.run("time weather")
    assert run.status == "needs_clarification"
    assert "time" in run.clarification and "weather" in run.clarification


def test_step_budget_exceeded() -> None:
    ctx = FakeCtx()
    loop = AgentLoop(ctx=ctx, tools=[_tool("time", ("time",))],
                     auto_confirm=True)
    run = loop.run("time and time and time and time and time and time")
    assert run.status == "budget_exceeded"


def test_cancel_stops_before_next_step() -> None:
    ctx = FakeCtx()
    calls = []

    def _slow(ctx, query):
        calls.append(query)
        ctx.say("slow done")

    loop = AgentLoop(ctx=ctx, tools=[
        _tool("time", ("time",), handler=_slow),
        _tool("joke", ("joke",)),
    ], auto_confirm=True)
    loop.cancel()  # cancelled before run starts: no step runs
    run = loop.run("tell me the time and a joke")
    # run() resets the flag, so a pre-run cancel is cleared; instead
    # cancel mid-plan via a handler that cancels the loop.
    assert run.status == "done"

    def _cancelling(ctx, query):
        calls.append(query)
        loop2.cancel()  # resolved at call time: loop2 exists by then
        ctx.say("first done")

    loop2 = AgentLoop(ctx=ctx, tools=[
        _tool("time", ("time",), handler=_cancelling),
        _tool("joke", ("joke",)),
    ], auto_confirm=True)
    run2 = loop2.run("tell me the time and a joke")
    assert run2.status == "cancelled"
    assert len(run2.steps) == 1


def test_step_timeout_is_recorded() -> None:
    ctx = FakeCtx()

    def _hang(ctx, query):
        time.sleep(2)
        ctx.say("too late")

    loop = AgentLoop(ctx=ctx, tools=[_tool("time", ("time",), handler=_hang)],
                     auto_confirm=True, step_timeout_s=0.2)
    run = loop.run("what is the time")
    assert run.status == "failed"
    assert run.steps[0].status == "timeout"


def test_failed_step_retries_then_clarifies() -> None:
    ctx = FakeCtx()
    attempts = []

    def _flaky(ctx, query):
        attempts.append(1)
        raise RuntimeError("boom")

    loop = AgentLoop(ctx=ctx, tools=[_tool("time", ("time",), handler=_flaky)],
                     auto_confirm=True)
    run = loop.run("what is the time")
    assert run.status == "needs_clarification"
    assert len(attempts) == 2  # first try + one retry
    assert run.steps[0].status == "failed"


def test_error_reply_is_not_verified() -> None:
    ctx = FakeCtx()

    def _sorry(ctx, query):
        ctx.say("sorry, that went wrong")

    loop = AgentLoop(ctx=ctx, tools=[_tool("time", ("time",), handler=_sorry)],
                     auto_confirm=True)
    run = loop.run("what is the time")
    assert run.status == "needs_clarification"
    assert run.steps[0].verified is False


def test_reference_plans_call_step(tmp_path) -> None:
    from peter.store import PeterStore

    store = PeterStore(str(tmp_path / "peter.db"))
    store.conn.execute(
        "INSERT INTO contacts(name, phone) VALUES ('Mom', '9876543210')"
    )
    store.conn.commit()
    ctx = FakeCtx()
    calls = []

    def _call(ctx, query):
        calls.append(query)
        ctx.say("calling Mom")

    loop = AgentLoop(ctx=ctx, store=store, tools=[
        _tool("call", ("call",), permissions=("read", "sensitive"),
              handler=_call),
    ], auto_confirm=True,
        # Phase 5.0 item 6.2: a sensitive step needs a configured +
        # unlocked PIN — the loop fails closed without one.
        pin_session=_unlocked_pin_session(), pin_configured=True)
    run = loop.run("usko call karo")
    assert run.status == "done"
    assert run.steps[0].tool == "call"
    assert calls
    store.close()


def test_hinglish_query_routes() -> None:
    ctx = FakeCtx()
    loop = AgentLoop(ctx=ctx, tools=[_tool("time", ("time",))],
                     auto_confirm=True)
    run = loop.run("time batao")
    assert run.status == "done"
    assert run.steps[0].tool == "time"


def test_empty_query_is_no_tool() -> None:
    loop = AgentLoop(ctx=FakeCtx(), tools=[], auto_confirm=True)
    run = loop.run("   ")
    assert run.status == "no_tool"


def test_trace_is_recorded(tmp_path) -> None:
    from peter.trace import TraceLogger

    trace_file = str(tmp_path / "traces.jsonl")
    ctx = FakeCtx()
    loop = AgentLoop(ctx=ctx, tools=[_tool("time", ("time",))],
                     auto_confirm=True,
                     tracer=TraceLogger(trace_file))
    run = loop.run("what is the time")
    assert run.status == "done"
    entries = TraceLogger(trace_file).read_all()
    assert len(entries) == 1
    assert entries[0]["agent_run"] is True
    assert entries[0]["steps"][0]["tool"] == "time"
