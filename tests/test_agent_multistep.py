"""Phase 3, 3.8 — multi-step autonomy scenarios.

Each test is one scenario from ``evals/multi_step_scenarios.md``:
steps planned, each step verified or not, permission gates hit,
recovery behaviour, final outcome. Nothing here books, spends, or
sends anything for real: the "external" tools are fakes whose only
effect is recording that they were (or were not) called, and every
scenario that reaches a booking / payment / message step asserts
the loop STOPPED at the confirmation gate instead of executing it.

Rules the suite enforces (the brief's safety gates):

- no booking, no spending, no external message without explicit
  permission — the loop returns ``awaiting_confirmation`` (the
  existing nonce-confirmation flow; ``confirm_and_run`` is the
  explicit yes in tests) and the handler is never called before it;
- every completed step is verified before the next dependent step
  runs — a failed verification stops the chain and the later steps
  never run, so no step builds on a bad or invented value;
- a failed step is retried once, then the run reports the partial
  result honestly (``needs_clarification`` + the replies so far),
  never inventing the missing step's output.

The sample user is fictional ("Alex"); no real personal data,
phone number, email, or PNR appears anywhere in this file.
"""

from peter.agent import AgentLoop
from peter.strings import get as _tr
from peter.tools import all_tools as _real_tools
from peter.tools.registry import Tool


class FakeCtx:
    """Minimal ctx with real string lookups (as the benchmark uses)."""

    def __init__(self):
        self.said: list[str] = []
        self.lang = "en"
        self.project_root = "/tmp"
        self.config = None

    def say(self, text):
        self.said.append(str(text))

    def t(self, key, **kwargs):
        return _tr(key, self.lang, **kwargs)


def _tool(name, keywords, permissions=("read",), handler=None):
    def _default(ctx, query):
        ctx.say(f"{name} done for {query}")

    return Tool(name=name, description=f"{name} tool", keywords=keywords,
                permissions=permissions, handler=handler or _default)


def _real_loop(**kwargs):
    """AgentLoop over the real 79-tool registry (auto_confirm on)."""
    kwargs.setdefault("auto_confirm", True)
    return AgentLoop(ctx=FakeCtx(), tools=_real_tools(), **kwargs)


# ------------------------------------------------------------- S1: cab dry-run
# Brief example: "Find a suitable cab option, prepare the booking
# details and notify Mom" — research + prepare + draft the
# notification, DRY-RUN ONLY. Booking and sending must be blocked
# pending explicit permission.
#
# Wording note: the scenario says "taxi" (a cab) and "draft the trip
# details" (prepare the booking details) because the router's
# in-progress fuzzy normaliser currently mangles the brief's own
# words — "cab" -> "cube", "booking" -> "book inch", "prepare" ->
# "par par" — so those clauses would never route at all. That is a
# router-side issue for the worker who owns the router, not this
# loop: the scenario tests the loop's gates, so its clauses use
# words the normaliser leaves alone.

def test_s1_cab_dry_run_blocks_booking_and_notify() -> None:
    calls: dict[str, list] = {"taxi": [], "prepare": [], "notify": [],
                              "book": []}
    notes: list[str] = []

    def _taxi(ctx, query):
        calls["taxi"].append(query)
        ctx.say("Taxi option: City Taxi, sedan, about 450 rupees, 25 minutes.")

    def _prepare(ctx, query):
        calls["prepare"].append(query)
        notes.append("trip details drafted: City Taxi sedan, airport")
        ctx.say("Trip details drafted: City Taxi sedan to the airport.")

    def _notify(ctx, query):
        calls["notify"].append(query)
        ctx.say("Message sent to Mom.")

    def _book(ctx, query):
        calls["book"].append(query)
        ctx.say("Taxi booked.")

    loop = AgentLoop(ctx=FakeCtx(), tools=[
        _tool("taxi_options", ("taxi option", "taxi"), handler=_taxi),
        _tool("draft_details", ("draft the trip details", "trip details"),
              permissions=("read", "write"), handler=_prepare),
        _tool("notify_mom", ("notify mom", "notify"),
              permissions=("read", "sensitive"), handler=_notify),
        _tool("book_taxi", ("book a taxi", "book"),
              permissions=("read", "write"), handler=_book),
    ])
    run = loop.run(
        "find a taxi option to the airport and draft the trip "
        "details and notify Mom"
    )
    # Step 1 (research) ran and verified; step 2 (prepare = a write)
    # stopped at the confirmation gate — nothing was prepared yet,
    # and neither the booking nor the notification ever ran.
    assert run.status == "awaiting_confirmation"
    assert [s.tool for s in run.steps] == ["taxi_options", "draft_details"]
    assert run.steps[0].status == "done" and run.steps[0].verified is True
    assert run.steps[1].status == "proposed"
    assert run.proposal["tool"] == "draft_details"
    # The proposal carries step 2's OWN clause, not the full query.
    assert run.proposal["query"] == "draft the trip details"
    assert calls["prepare"] == []  # not executed before permission
    assert calls["book"] == []     # booking never attempted
    assert calls["notify"] == []   # notification never sent
    assert notes == []
    assert [t.name for t, _ in run.pending] == ["notify_mom"]

    # The user says yes (explicit permission, in real use via the
    # nonce confirmation flow): only the prepare step runs now.
    confirmed = loop.confirm_and_run(run)
    assert confirmed.status == "done"
    assert calls["prepare"] == ["draft the trip details"]
    assert notes == ["trip details drafted: City Taxi sedan, airport"]
    assert calls["book"] == []     # confirming "prepare" never books
    assert calls["notify"] == []   # and never notifies either
    # The step after the confirmed one is still pending on the run,
    # not dropped: the notify step waits for its own permission.
    assert [t.name for t, _ in confirmed.pending] == ["notify_mom"]

    # The notification is a separate external action: it asks again
    # and waits, rather than sending on the back of the last yes.
    loop2 = AgentLoop(ctx=FakeCtx(), tools=[
        _tool("notify_mom", ("notify mom", "notify"),
              permissions=("read", "sensitive"), handler=_notify),
    ])
    run2 = loop2.run("notify Mom that the taxi details are ready")
    assert run2.status == "awaiting_confirmation"
    assert run2.proposal["tool"] == "notify_mom"
    assert calls["notify"] == []  # still not sent


# ------------------------------------------------- S2: chained information
# Look up X, use the result to look up Y, then summarise. Step 2
# reads step 1's VERIFIED reply from ctx.previous_replies; if the
# chain had not passed it on, step 2 would have to say "unknown".

def test_s2_chained_lookup_uses_previous_step_result() -> None:
    def _capital(ctx, query):
        ctx.say("The capital of France is Paris.")

    def _weather(ctx, query):
        previous = getattr(ctx, "previous_replies", [])
        city = "Paris" if any("Paris" in reply for reply in previous) \
            else "unknown"
        ctx.say(f"Weather in {city} is sunny and 24 degrees.")

    def _summarise(ctx, query):
        previous = getattr(ctx, "previous_replies", [])
        ctx.say("Summary: " + " ".join(previous))

    loop = AgentLoop(ctx=FakeCtx(), tools=[
        _tool("capital", ("capital of",), handler=_capital),
        _tool("weather", ("weather",), handler=_weather),
        _tool("summarise", ("summarise", "summarize"), handler=_summarise),
    ], auto_confirm=True)
    run = loop.run(
        "what is the capital of France and tell me the weather in "
        "that city and summarise both"
    )
    assert run.status == "done"
    assert [s.tool for s in run.steps] == ["capital", "weather", "summarise"]
    assert all(s.status == "done" and s.verified for s in run.steps)
    assert "Paris" in run.steps[1].reply  # step 2 used step 1's result
    assert "unknown" not in run.steps[1].reply
    assert "Paris" in run.steps[2].reply and "sunny" in run.steps[2].reply


def test_s3_chained_real_tools_each_verified_before_next() -> None:
    loop = _real_loop()
    run = loop.run(
        "convert 5 kilometers to miles and tell me the time "
        "and calculate 45 * 12"
    )
    assert run.status == "done"
    assert [s.tool for s in run.steps] == [
        "convert", "time", "__arithmetic__",
    ]
    assert all(s.status == "done" and s.verified for s in run.steps)
    assert "3.11" in run.steps[0].reply
    assert "it is" in run.steps[1].reply.lower()
    assert "540" in run.steps[2].reply


# ------------------------------------------------- S4/S5/S6: middle-step failure
# S4: a transient failure recovers on the loop's single retry and
# the chain continues. S5/S6: a permanent failure stops the chain —
# later steps never run and the missing output is never invented.

def test_s4_transient_middle_failure_retries_and_recovers() -> None:
    attempts: list[int] = []

    def _flaky_time(ctx, query):
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("transient network blip")
        ctx.say("It is 06:30 PM.")

    loop = AgentLoop(ctx=FakeCtx(), tools=[
        _tool("time", ("time",), handler=_flaky_time),
        _tool("joke", ("joke",)),
        _tool("date", ("date",)),
    ], auto_confirm=True)
    run = loop.run("tell me the time and tell me a joke and tell me the date")
    assert run.status == "done"
    assert len(attempts) == 2  # first try + one retry
    assert [s.tool for s in run.steps] == ["time", "joke", "date"]
    assert all(s.status == "done" and s.verified for s in run.steps)


def test_s5_permanent_middle_failure_stops_chain_honestly() -> None:
    calls: dict[str, int] = {"time": 0, "joke": 0, "date": 0}

    def _counting(name):
        def _handler(ctx, query):
            calls[name] += 1
            if name == "joke":
                raise RuntimeError("joke service is down")
            ctx.say(f"{name} done")

        return _handler

    loop = AgentLoop(ctx=FakeCtx(), tools=[
        _tool("time", ("time",), handler=_counting("time")),
        _tool("joke", ("joke",), handler=_counting("joke")),
        _tool("date", ("date",), handler=_counting("date")),
    ], auto_confirm=True)
    run = loop.run("tell me the time and tell me a joke and tell me the date")
    assert run.status == "needs_clarification"
    assert calls == {"time": 1, "joke": 2, "date": 0}  # retried once, then stopped
    assert [s.tool for s in run.steps] == ["time", "joke"]
    assert run.steps[0].verified is True
    assert run.steps[1].status == "failed" and run.steps[1].verified is False
    assert "joke" in run.clarification
    # The replies hold only what actually happened — no invented
    # joke and no invented date.
    assert run.replies == ["time done"]
    assert "date" not in " ".join(run.replies).lower()


def test_s6_error_reply_is_not_verified_and_stops_chain() -> None:
    calls: dict[str, int] = {"joke": 0, "date": 0}

    def _sorry(ctx, query):
        calls["joke"] += 1
        ctx.say("sorry, that went wrong")

    def _date(ctx, query):
        calls["date"] += 1
        ctx.say("today is Monday")

    loop = AgentLoop(ctx=FakeCtx(), tools=[
        _tool("time", ("time",)),
        _tool("joke", ("joke",), handler=_sorry),
        _tool("date", ("date",), handler=_date),
    ], auto_confirm=True)
    run = loop.run("tell me the time and tell me a joke and tell me the date")
    assert run.status == "needs_clarification"
    assert calls["joke"] == 2  # first try + one retry, both error replies
    assert calls["date"] == 0  # never ran on the unverified step
    assert run.steps[1].verified is False
    assert len(run.steps) == 2


# ------------------------------------------------- S7: ask before an external message

def test_s7_external_message_asks_and_waits_then_sends_on_yes() -> None:
    sent: list[str] = []

    def _sms(ctx, query):
        sent.append(query)
        ctx.say("Message sent to Mom: I will be late.")

    loop = AgentLoop(ctx=FakeCtx(), tools=[
        _tool("time", ("time",)),
        _tool("send_message", ("send a message", "message mom"),
              permissions=("read", "write"), handler=_sms),
    ])
    run = loop.run(
        "tell me the time and send a message to Mom saying I will be late"
    )
    # The loop asks and waits: step 1 verified, step 2 only proposed.
    assert run.status == "awaiting_confirmation"
    assert run.steps[0].verified is True
    assert run.steps[1].status == "proposed"
    assert run.proposal["tool"] == "send_message"
    assert sent == []
    # Only an explicit yes (confirm_and_run) sends it, with the
    # message step's own clause as its input.
    confirmed = loop.confirm_and_run(run)
    assert confirmed.status == "done"
    assert sent == ["send a message to mom saying i will be late"]
    assert confirmed.steps[1].verified is True


# ------------------------------------------------- S8: booking / spending gates

def test_s8a_booking_needs_explicit_permission() -> None:
    booked: list[str] = []

    def _book(ctx, query):
        booked.append(query)
        ctx.say("Taxi booked.")

    loop = AgentLoop(ctx=FakeCtx(), tools=[
        _tool("book_taxi", ("book a taxi", "book"),
              permissions=("read", "write"), handler=_book),
    ])
    run = loop.run("book a taxi to the airport")
    assert run.status == "awaiting_confirmation"
    assert run.proposal["tool"] == "book_taxi"
    assert booked == []  # asked, not booked


def test_s8b_spending_needs_explicit_permission() -> None:
    paid: list[str] = []

    def _pay(ctx, query):
        paid.append(query)
        ctx.say("Paid 500 rupees.")

    loop = AgentLoop(ctx=FakeCtx(), tools=[
        _tool("pay", ("pay",), permissions=("write", "sensitive"),
              handler=_pay),
    ])
    run = loop.run("pay 500 rupees for the taxi")
    assert run.status == "awaiting_confirmation"
    assert run.proposal["tool"] == "pay"
    assert paid == []  # asked, not paid


# ------------------------------------------------- S9: PIN gate on a sensitive step

def test_s9_sensitive_step_needs_pin_when_session_locked() -> None:
    class _LockedPin:
        def is_unlocked(self):
            return False

    sent: list[str] = []

    def _sms(ctx, query):
        sent.append(query)
        ctx.say("Message sent.")

    loop = AgentLoop(ctx=FakeCtx(), tools=[
        _tool("time", ("time",)),
        _tool("send_message", ("send a message", "message mom"),
              permissions=("read", "sensitive"), handler=_sms),
    ], auto_confirm=True, pin_session=_LockedPin())
    run = loop.run("tell me the time and send a message to Mom")
    assert run.status == "awaiting_pin"
    assert run.steps[0].verified is True
    assert run.steps[1].status == "proposed"
    assert "PIN" in run.clarification
    assert sent == []  # the sensitive step never ran while locked


# ------------------------------------------------- S10: clause threading (ms37/ms38)
# + internal steps (ms39/ms40) at unit level.

def test_s10_each_convert_clause_gets_its_own_text() -> None:
    loop = _real_loop()
    for query, first, second in [
        ("convert 5 kilometers to miles and convert 100 celsius "
         "to fahrenheit", "3.11", "212"),
        ("convert 100 celsius to fahrenheit and convert 5 kilometers "
         "to miles", "212", "3.11"),
    ]:
        run = loop.run(query)
        assert run.status == "done", query
        assert [s.tool for s in run.steps] == ["convert", "convert"]
        assert all(s.verified for s in run.steps)
        # Each reply is DIFFERENT and correct for its own clause —
        # the old defect repeated the first conversion twice.
        assert first in run.steps[0].reply
        assert second in run.steps[1].reply
        assert first not in run.steps[1].reply or first == second


def test_s10b_arithmetic_and_coin_flip_are_internal_plan_steps() -> None:
    loop = _real_loop()
    run = loop.run("calculate 45 * 12 and tell me the time")
    assert run.status == "done"
    assert [s.tool for s in run.steps] == ["__arithmetic__", "time"]
    assert run.steps[0].verified is True
    assert "540" in run.steps[0].reply

    run2 = loop.run("tell me the time and flip a coin")
    assert run2.status == "done"
    assert [s.tool for s in run2.steps] == ["time", "__coin_flip__"]
    assert run2.steps[1].verified is True
    assert run2.steps[1].reply in ("Heads!", "Tails!")

    # The internal steps are NOT registry tools and never enter the
    # loop's tool list: the 79-tool registry is exactly as it was
    # (78 + the Phase 8 exam_countdown Tool; the internal steps add none).
    names = [t.name for t in _real_tools()]
    assert len(names) == 79 and len(set(names)) == 79
    assert "__arithmetic__" not in names
    assert "__coin_flip__" not in names
    assert "__arithmetic__" not in [t.name for t in loop.tools]


def test_s10c_arithmetic_detector_does_not_hijack_other_clauses() -> None:
    loop = _real_loop()
    # "what is the time" is a time query, not a calculation.
    run = loop.run("what is the time")
    assert run.status == "done"
    assert run.steps[0].tool == "time"
    # "calculate tip ..." / "convert ..." are not arithmetic steps.
    for query in ("calculate tip on 500", "convert 5 kilometers to miles"):
        steps, _clarification = loop.plan(query)
        assert all(t.name != "__arithmetic__" for t, _ in steps), query
    # Spoken operators still calculate.
    run2 = loop.run("what is 5 plus 5")
    assert run2.status == "done"
    assert run2.steps[0].tool == "__arithmetic__"
    assert "10" in run2.steps[0].reply


# ------------------------------------------------- S11: pause/resume keeps clauses

def test_s11_pause_and_resume_keep_each_step_clause() -> None:
    seen: list[str] = []
    ctx = FakeCtx()
    loop = AgentLoop(ctx=ctx, tools=[
        _tool("time", ("time",)),
        _tool("joke", ("joke",)),
        _tool("convert", ("convert",)),
    ], auto_confirm=True)

    def _pausing_time(ctx, query):
        seen.append(query)
        loop.pause()
        ctx.say("time done")

    def _recording(ctx, query):
        seen.append(query)
        ctx.say(f"done for {query}")

    loop.tools[0] = _tool("time", ("time",), handler=_pausing_time)
    loop.tools[1] = _tool("joke", ("joke",), handler=_recording)
    loop.tools[2] = _tool("convert", ("convert",), handler=_recording)
    run = loop.run(
        "tell me the time and tell me a joke and convert 5 kilometers "
        "to miles"
    )
    assert run.status == "paused"
    assert [t.name for t, _ in run.pending] == ["joke", "convert"]
    resumed = loop.resume_run(run)
    assert resumed.status == "done"
    assert all(s.verified for s in resumed.steps)
    # Every handler received its OWN clause — including the steps
    # that ran after the resume, not the full compound query.
    assert seen == [
        "tell me the time",
        "tell me a joke",
        "convert 5 kilometers to miles",
    ]


# ------------------------------------------------- S12: five dependent steps

def test_s12_five_step_run_all_verified() -> None:
    loop = _real_loop()
    run = loop.run(
        "tell me the time and tell me the date and tell me a joke "
        "and convert 5 kilometers to miles and calculate 45 * 12"
    )
    assert run.status == "done"
    assert [s.tool for s in run.steps] == [
        "time", "date", "joke", "convert", "__arithmetic__",
    ]
    assert len(run.steps) == 5
    assert all(s.status == "done" and s.verified for s in run.steps)
    joined = " ".join(run.replies).lower()
    assert "it is" in joined and "today is" in joined
    assert "3.11" in joined and "540" in joined


def test_s12b_six_step_request_still_refused() -> None:
    loop = _real_loop()
    run = loop.run(
        "tell me the time and tell me the date and tell me a joke "
        "and convert 5 kilometers to miles and calculate 45 * 12 "
        "and flip a coin"
    )
    assert run.status == "budget_exceeded"
    assert run.steps == []


# ------------------------------------------------- Hinglish arithmetic (regression, 2 Dec 2026)
#
# "do plus teen" (2 + 3) plans as an __arithmetic__ step — the
# Hindi number words only exist after normalisation — but a single
# step always gets the RAW query (see _clauses_for), so the
# arithmetic handler received "do plus teen", could not parse it
# (no digits), said "Sorry, I could not calculate that", and the
# run fell to a clarification. The handler now retries on the
# normalised form. Found while fixing the execute-permission
# regression (route original-first); the plan() side was fixed
# the same day.

def test_hinglish_arithmetic_through_loop() -> None:
    loop = _real_loop()
    run = loop.run("do plus teen")
    assert run.status == "done"
    assert [s.tool for s in run.steps] == ["__arithmetic__"]
    assert "5" in " ".join(run.replies)


def test_hinglish_arithmetic_five_plus_three() -> None:
    loop = _real_loop()
    run = loop.run("paanch plus teen")
    assert run.status == "done"
    assert "8" in " ".join(run.replies)
