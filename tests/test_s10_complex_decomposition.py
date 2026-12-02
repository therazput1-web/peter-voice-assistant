"""Section 10, item 10.2 — complex task decomposition: measured evaluation.

The roadmap said decomposition exists via AgentLoop but complex
cases are untested. The scenarios here are genuinely complex:
4-5 steps (the loop's MAX_STEPS is 5), dependencies between steps
(a later step reads an earlier step's VERIFIED reply), conditional
branches (a step's behaviour changes on an earlier result), a
transient failure mid-chain, and a gated write step in the middle
of a plan. The human-readable record is
``evals/section10_complex_decomposition.json``; this file is the
executable form (fake tools, no model, no network).

Result (2 Dec 2026): 6/6 scenarios pass (D1, D2a, D2b, D3, D4, D5
decompose and complete as specified; D6 is refused by the 5-step
cap with no step run). No decomposition gap was found that the
loop's existing clause splitting + chained steps + gates do not
already cover — the finding of this evaluation is that complex
decomposition WORKS within the 5-step cap, and the cap itself is
the documented limit (a 6+ step request is refused, not split).
"""

from __future__ import annotations

from peter.agent import AgentLoop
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


def _previous(ctx) -> list[str]:
    return list(getattr(ctx, "previous_replies", []))


# ------------------------------------------------- D1: five-step chained lookup

def test_d1_five_step_chained_lookup_with_dependencies() -> None:
    """D1: capital -> weather-in-that-city -> convert the temperature
    -> calculate with the converted value -> summarise everything.
    Every step depends on an earlier verified reply."""

    def _capital(ctx, query):
        ctx.say("The capital of France is Paris.")

    def _weather(ctx, query):
        city = "Paris" if any("Paris" in r for r in _previous(ctx)) \
            else "unknown"
        ctx.say(f"Weather in {city} is 20 celsius.")

    def _convert(ctx, query):
        temp = "20 celsius" if any("20 celsius" in r for r in _previous(ctx)) \
            else "unknown"
        ctx.say(f"{temp} is 68 fahrenheit.")

    def _summarise(ctx, query):
        ctx.say("Summary: " + " | ".join(_previous(ctx)))

    loop = AgentLoop(ctx=FakeCtx(), auto_confirm=True, tools=[
        _tool("capital", ("capital of",), handler=_capital),
        _tool("weather", ("weather",), handler=_weather),
        _tool("convert", ("convert",), handler=_convert),
        _tool("summarise", ("summarise", "summarize"), handler=_summarise),
    ])
    run = loop.run(
        "what is the capital of France and what is the weather there "
        "and convert 20 celsius to fahrenheit and calculate 68 plus 32 "
        "and summarise it all"
    )
    assert run.status == "done"
    assert [s.tool for s in run.steps] == [
        "capital", "weather", "convert", "__arithmetic__", "summarise",
    ]
    assert all(s.verified for s in run.steps)
    assert "Paris" in run.steps[1].reply
    assert "68 fahrenheit" in run.steps[2].reply
    assert "The answer is 100." in run.steps[3].reply
    summary = run.steps[4].reply
    assert "Paris" in summary and "68" in summary and "100" in summary


# --------------------------------------- D2: conditional branch, both paths

def _suggest_handler(ctx, query):
    joined = " ".join(_previous(ctx))
    if "rainy" in joined:
        ctx.say("Stay indoors: read a book.")
    else:
        ctx.say("Go for a walk in the park.")


def _d2_loop(weather_reply: str) -> AgentLoop:
    def _weather(ctx, query):
        ctx.say(weather_reply)

    def _note(ctx, query):
        suggestion = _previous(ctx)[-1] if _previous(ctx) else "nothing"
        ctx.say(f"Noted: {suggestion}")

    return AgentLoop(ctx=FakeCtx(), auto_confirm=True, tools=[
        _tool("weather", ("weather",), handler=_weather),
        _tool("suggest", ("suggest",), handler=_suggest_handler),
        _tool("note", ("note",), handler=_note),
    ])


def test_d2a_conditional_branch_rainy_path() -> None:
    """D2a: the suggestion branches on the weather result (rainy)."""
    run = _d2_loop("Weather in London is rainy.").run(
        "what is the weather and suggest an activity and note the "
        "suggestion and calculate 2 plus 3"
    )
    assert run.status == "done"
    assert [s.tool for s in run.steps] == [
        "weather", "suggest", "note", "__arithmetic__",
    ]
    assert all(s.verified for s in run.steps)
    assert "indoors" in run.steps[1].reply
    assert "indoors" in run.steps[2].reply  # note recorded the branch taken
    assert "The answer is 5." in run.steps[3].reply


def test_d2b_conditional_branch_sunny_path() -> None:
    """D2b: the same plan branches the other way when the earlier
    result differs (sunny)."""
    run = _d2_loop("Weather in London is sunny.").run(
        "what is the weather and suggest an activity and note the "
        "suggestion and calculate 2 plus 3"
    )
    assert run.status == "done"
    assert "walk in the park" in run.steps[1].reply
    assert "walk in the park" in run.steps[2].reply


# --------------------------------------------- D3: fan-out, then join

def test_d3_five_step_fan_out_then_join() -> None:
    """D3: three independent lookups, then a step that joins all
    three verified replies, then an independent calculation."""
    def _summarise(ctx, query):
        ctx.say("Joined: " + " | ".join(_previous(ctx)))

    loop = AgentLoop(ctx=FakeCtx(), auto_confirm=True, tools=[
        _tool("time", ("tell me the time", "time"),
              handler=lambda ctx, q: ctx.say("It is 10:00.")),
        _tool("joke", ("joke",),
              handler=lambda ctx, q: ctx.say("Why did the chicken cross?")),
        _tool("date", ("date",),
              handler=lambda ctx, q: ctx.say("Today is 2 December 2026.")),
        _tool("summarise", ("summarise", "summarize"), handler=_summarise),
    ])
    run = loop.run(
        "tell me the time and tell me a joke and tell me the date "
        "and summarise the results and calculate 10 plus 5"
    )
    assert run.status == "done"
    assert [s.tool for s in run.steps] == [
        "time", "joke", "date", "summarise", "__arithmetic__",
    ]
    assert all(s.verified for s in run.steps)
    joined = run.steps[3].reply
    assert "10:00" in joined and "chicken" in joined and "December" in joined
    assert "The answer is 15." in run.steps[4].reply


# ----------------------------------- D4: transient failure mid-chain

def test_d4_transient_middle_failure_recovers_and_chain_continues() -> None:
    """D4: the middle step fails once, recovers on the single retry,
    and the downstream steps still use the correct values."""
    attempts: list[int] = []

    def _flaky_joke(ctx, query):
        if not attempts:
            attempts.append(1)
            raise RuntimeError("boom")
        ctx.say("Why did the chicken cross?")

    loop = AgentLoop(ctx=FakeCtx(), auto_confirm=True, tools=[
        _tool("time", ("tell me the time", "time"),
              handler=lambda ctx, q: ctx.say("It is 10:00.")),
        _tool("joke", ("joke",), handler=_flaky_joke),
        _tool("date", ("date",),
              handler=lambda ctx, q: ctx.say("Today is 2 December 2026.")),
    ])
    run = loop.run(
        "tell me the time and a joke and the date and calculate 7 plus 8"
    )
    assert run.status == "done"
    assert [s.tool for s in run.steps] == [
        "time", "joke", "date", "__arithmetic__",
    ]
    assert all(s.verified for s in run.steps)
    assert len(attempts) == 1  # one failure, one retry
    assert "The answer is 15." in run.steps[3].reply


# --------------------------- D5: gated write step in the middle of a plan

def test_d5_gated_write_step_mid_plan() -> None:
    """D5: a five-step plan with a write step second. The loop stops
    at the confirmation gate (the write never runs unapproved); after
    an explicit yes the write step runs, and the steps after it stay
    pending with their own clauses — nothing is dropped."""
    calls: list[str] = []

    def _save(ctx, query):
        calls.append(query)
        ctx.say("Note saved.")

    loop = AgentLoop(ctx=FakeCtx(), auto_confirm=False, tools=[
        _tool("time", ("tell me the time", "time"),
              handler=lambda ctx, q: ctx.say("It is 10:00.")),
        _tool("save_note", ("save a note",),
              permissions=("read", "write"), handler=_save),
        _tool("joke", ("joke",),
              handler=lambda ctx, q: ctx.say("Why did the chicken cross?")),
        _tool("date", ("date",),
              handler=lambda ctx, q: ctx.say("Today is 2 December 2026.")),
    ])
    run = loop.run(
        "tell me the time and save a note and tell me a joke and "
        "tell me the date and calculate 3 plus 4"
    )
    assert run.status == "awaiting_confirmation"
    assert [s.tool for s in run.steps] == ["time", "save_note"]
    assert run.steps[0].verified is True
    assert run.steps[1].status == "proposed"
    assert run.proposal is not None
    assert run.proposal["query"] == "save a note"
    assert calls == []  # write never ran before permission
    assert [t.name for t, _ in run.pending] == ["joke", "date",
                                                "__arithmetic__"]

    confirmed = loop.confirm_and_run(run)
    assert confirmed.status == "done"
    assert calls == ["save a note"]
    assert [s.tool for s in confirmed.steps] == ["time", "save_note"]
    assert confirmed.steps[1].verified is True
    # The steps after the confirmed one are still pending — the
    # caller drives them next (each with its own permission gate).
    assert [t.name for t, _ in confirmed.pending] == ["joke", "date",
                                                      "__arithmetic__"]


# ------------------------------------------------- D6: over the cap

def test_d6_six_step_request_refused_by_the_cap() -> None:
    """D6: six steps is over the 5-step cap: refused before any step
    runs, honestly, instead of silently dropping the sixth step."""
    calls: list[str] = []

    def _recording(ctx, query):
        calls.append(query)
        ctx.say("done")

    loop = AgentLoop(ctx=FakeCtx(), auto_confirm=True, tools=[
        _tool("time", ("tell me the time", "time"), handler=_recording),
        _tool("joke", ("joke",), handler=_recording),
        _tool("date", ("date",), handler=_recording),
        _tool("weather", ("weather",), handler=_recording),
        _tool("summarise", ("summarise",), handler=_recording),
    ])
    run = loop.run(
        "tell me the time and tell me a joke and tell me the date "
        "and tell me the weather and calculate 1 plus 2 and "
        "summarise it all"
    )
    assert run.status == "budget_exceeded"
    assert run.steps == []
    assert calls == []
