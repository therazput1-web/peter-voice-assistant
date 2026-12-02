"""Real agent loop (Phase 2, A2.1 / 2C.15 / 3A.2; audit G4, G5).

Plan → act → observe → verify, over the SAME declarative tool layer
(``peter.tools``) the router uses — not a second implementation.

- **Plan.** The query is normalised (Hinglish, A2.10), references
  are resolved (A2.5), and the confidence router picks the tool(s).
  A compound query ("tell me the time and a joke") plans one step
  per clause, up to :attr:`MAX_STEPS`. A query the router cannot
  place confidently plans no step at all — the loop asks for
  clarification (A2.5) instead of guessing.
- **Act.** Each step calls the tool's handler with the assistant
  context. Read-only tools run at once; ``write`` / ``sensitive``
  tools need the user's confirmation first (A2.4 / 2C.16) — the loop
  returns a proposal instead of executing, and the caller confirms
  it (``confirm_and_run``) or the test passes ``auto_confirm=True``.
  Every step runs under a timeout (G4); a step that exceeds it is
  recorded as timed out and the run stops.
- **Observe.** Replies are captured per step (what the handler said),
  so the run result is a complete record, not a side effect.
- **Verify.** A step is verified when its handler produced a reply
  and no error phrase was spoken; write tools additionally verify
  against state when a verifier is registered for them (2C.17).
  A failed step is retried once, then the loop asks for
  clarification instead of looping forever.
- **PIN challenge (Phase 4.1, P2 item 43; Phase 5.0, 6.2 — FAIL
  CLOSED).** A ``sensitive`` tool additionally needs a PIN: the
  loop takes an optional :class:`peter.pin.PinSession` (Argon2id,
  5-minute unlock, as built in ``peter/pin.py``) and refuses to
  execute a sensitive step while it is locked — the run stops
  with status ``awaiting_pin`` and the step never runs. The gate
  is ALWAYS active for sensitive tools: when no PIN is configured
  (no session supplied, or ``pin_configured=False``) the step is
  refused with ``awaiting_pin`` and a clarification telling the
  user to set a PIN via the setup wizard — it never falls through
  to unprotected execution. A voiceprint / voice match alone never
  satisfies this gate (see ``peter.voice.profiles.voice_authorises``,
  always False). The gate is checked at execution time, *after*
  confirmation — a nonce says the user heard the proposal, it is
  not a PIN.
- **Clause threading (Phase 3, 3.8).** :meth:`plan` splits a compound
  query into clauses and :meth:`_execute_plan` passes EACH clause's
  own text to its step handler — never the full compound query to
  every handler (the ms37/ms38 defect: both ``convert`` steps saw
  the whole query, so the first conversion repeated and the second
  never ran). Plans stay ``(tool, confidence)`` pairs, so
  ``AgentRun.pending`` keeps its existing shape; the clause for a
  step is derived from the query by step index (offset by the steps
  already finished, so a resumed run keeps its clauses), and a
  proposal carries its own clause so :meth:`confirm_and_run`
  re-runs exactly that clause.
- **Internal plan steps (Phase 3, 3.8).** Arithmetic
  (``calculate 45 * 12``) and coin-flip (``flip a coin``) clauses
  are plannable as INTERNAL steps (``__arithmetic__`` /
  ``__coin_flip__``) — deterministic, stdlib-only executors defined
  in this module. They are NOT registry tools: the 77-tool registry
  is untouched (no new module, no new ``register`` call), and the
  internal tools never appear in ``AgentLoop.tools`` or in any
  agent's tool subset. Arithmetic reuses ``peter.core.safe_calculate``
  (digits/operators only, no code execution); the coin flip uses
  ``random.choice`` over ``heads``/``tails`` with the same reply
  words as the legacy coin skill.
- **Chained steps (Phase 3, 3.8).** A handler receives the verified
  replies of the earlier steps in its run on its capturing context
  (``ctx.previous_replies``) — a later step may look up Y from the
  result of step X. Only VERIFIED replies are exposed, and only to
  later steps in the same run; a failed step stops the chain, so
  nothing downstream ever builds on an unverified value.
- **Verify before proceeding (Phase 3, 3.8).** Every step is
  verified before the next dependent step runs; a failed
  verification stops the chain and reports the partial result
  honestly instead of continuing on a bad value. A failed step is
  retried once, then the run stops with ``needs_clarification`` —
  the missing step's output is never invented.
- **Budget + cancellation (G4/G5).** At most ``MAX_STEPS`` steps;
  :meth:`cancel` stops the run before the next step, and a cancelled
  run reports the steps it already finished.
- **Pause / resume (P3 item 73).** :meth:`pause` stops the run
  before the next step like :meth:`cancel`, but the steps not yet
  run are kept on the run (``AgentRun.pending``) so
  :meth:`resume_run` can continue them — steps done, steps pending
  and the run status are all preserved. A pause requested before a
  run starts is cleared by :meth:`run` (a fresh run starts
  unpaused); pause only takes effect mid-run, from a handler or
  another thread, exactly like cancellation.
- **Live progress (P3 item 74).** A caller may subscribe a progress
  callback (``on_progress`` / :meth:`add_progress_listener`) and
  receives one event per step (``step_started`` /
  ``step_completed`` with the 1-based step number, the planned
  total and the step status) plus ``run_started`` / ``run_resumed``
  / ``run_finished``. A listener that raises never breaks a run.
  This is the LIVE hook; the history/trace log is unchanged.
- **Step cap (P3 item 72).** ``MAX_STEPS`` stays 5 by design:
  plans longer than 5 steps compound error (each step's
  verification depends on the last) and the loop has no
  replanning, so a longer request is refused with
  ``budget_exceeded`` and the user splits it. Multi-step runs of
  3, 4 and 5 steps are proven by ``tests/test_p3_agent.py``.
- **Trace.** Every run is recorded through the Phase 1 trace log
  (``peter.trace``) — query, plan, per-step tool/confidence/
  verification, latency — replayable like a single turn.

The loop is deterministic: no model is needed to plan. When a model
is available the caller may ask it to propose a plan, but the loop
validates every proposed step against the registry allowlist before
acting — an unknown tool name is refused, never executed.
"""

from __future__ import annotations

import concurrent.futures
import random
import re
import time
from dataclasses import dataclass, field

from .core import safe_calculate
from .errors import ToolError
from .hinglish import normalize as _normalize_query
from .reference import RecentState, resolve as _resolve_reference
from .router import route as _route
from .tools.registry import Tool

#: Hard cap on steps per run (tracker 2C.15). A compound query that
#: needs more is refused with "budget_exceeded", not run forever.
MAX_STEPS = 5
#: Default per-step wall-clock budget (seconds; audit G4).
DEFAULT_STEP_TIMEOUT_S = 30.0
#: Phrases that mean the handler failed, even though it spoke.
_ERROR_PHRASES = (
    "went wrong", "could not", "couldn't", "can't", "sorry",
    "didn't understand", "i don't know", "not found", "failed",
    "not available in this environment",
)

#: Reference actions the resolver can return, mapped to the tool
#: that carries them out (the resolver says WHAT, the registry says HOW).
_REFERENCE_TOOLS = {
    "call": "call",
    "delete_expense": "expenses",
    "delete_deadline": "deadlines_list",
    "weather_city": "weather",
}


@dataclass
class AgentStep:
    """One executed (or proposed) step of a run."""

    tool: str
    confidence: float
    status: str  # "done" | "failed" | "timeout" | "proposed" | "skipped"
    reply: str = ""
    verified: bool = False
    detail: str = ""
    latency_ms: float = 0.0


@dataclass
class AgentRun:
    """The whole run: plan, steps, outcome."""

    query: str
    status: str  # "done" | "needs_clarification" | "awaiting_confirmation"
    # | "awaiting_pin" | "budget_exceeded" | "cancelled" | "paused"
    # | "failed" | "no_tool"
    steps: list[AgentStep] = field(default_factory=list)
    clarification: str = ""
    proposal: dict | None = None
    latency_ms: float = 0.0
    #: Steps not yet run, as ``(tool, confidence)`` pairs in plan
    #: order. Non-empty only when the run stopped at ``paused``
    #: (P3 item 73) or was cancelled mid-plan — :meth:`resume_run`
    #: continues exactly these, so nothing planned is lost.
    pending: list = field(default_factory=list)

    @property
    def replies(self) -> list[str]:
        """What Peter said, step by step."""
        return [s.reply for s in self.steps if s.reply]


class _CapturingCtx:
    """Wrap a ctx so handler replies are captured per step.

    Delegates everything except ``say`` to the wrapped context, and
    records every spoken reply. Handlers speak through ``ctx.say``,
    so this is the observation channel for the loop.
    """

    def __init__(self, ctx):
        self._ctx = ctx
        self.replies: list[str] = []
        #: Verified replies of the earlier steps in this run, in
        #: order (Phase 3, 3.8 — chained steps). Set by the loop
        #: before each step runs; empty for the first step. A
        #: handler may use these to look up Y from the result of
        #: step X. Only verified replies are ever put here — a
        #: failed step stops the chain before the next step runs,
        #: so nothing downstream builds on an unverified value.
        self.previous_replies: list[str] = []

    def say(self, text: str) -> None:
        self.replies.append(str(text))
        say = getattr(self._ctx, "say", None)
        if callable(say):
            say(text)

    def __getattr__(self, name: str):
        return getattr(self._ctx, name)


def _is_error_reply(reply: str) -> bool:
    low = (reply or "").lower()
    return any(phrase in low for phrase in _ERROR_PHRASES)


def _split_compound(query: str) -> list[str]:
    """Split "X and Y" / "X aur Y" into clauses.

    Only splits when both halves are non-empty; a single clause is
    returned unchanged. Splitting is lexical — the router still has
    to place each clause, and a clause it cannot place stops the
    run with a clarification instead of a guess. Every clause is
    split (no cap): the step budget, not the splitter, limits a run.
    """
    parts = re.split(r"\s+(?:and|aur)\s+", query)
    return [p.strip() for p in parts if p.strip()]


# ---------------------------------------------------------------------------
# Internal plan steps (Phase 3, 3.8) — arithmetic + coin flip.
#
# These two clause kinds are plannable by the loop but have NO tool in
# the 77-tool registry (there is no arithmetic tool and no coin tool
# there, by design: the Assistant answers them through its own
# ``_calculate`` branch / the legacy coin skill, not through the
# router). Making them registry tools would change the shipped tool
# set, so instead the loop plans them as INTERNAL steps: ``Tool``
# objects that live only in this module, are never registered
# (``peter.tools.registry`` is untouched), never appear in
# ``AgentLoop.tools`` or in any agent's tool subset, and are only
# ever executed by the loop itself, with the clause's own text.
# ---------------------------------------------------------------------------

#: Word operators / symbols an arithmetic clause must contain, so a
#: bare number ("5") or a date ("15 August 2027") is never mistaken
#: for a calculation.
_ARITHMETIC_OPERATORS = (
    "+", "-", "*", "/", "%",
    "plus", "minus", "times", "multiplied by", "divided by", "over",
)

#: Leading words stripped before the expression is evaluated.
_ARITHMETIC_LEADERS = ("calculate", "compute", "work out", "what is")

#: Phrases that name a coin flip (the legacy coin skill's triggers).
_COIN_FLIP_PHRASES = (
    "flip a coin", "toss a coin", "flip the coin", "toss the coin",
    "coin flip", "coin toss", "heads or tails",
)


def _extract_arithmetic_expression(clause: str) -> str | None:
    """The arithmetic expression in ``clause``, or None.

    Strips a leading ``calculate`` / ``what is`` and accepts the
    clause only when what remains is a safe expression: it must
    contain a digit and an operator, and :func:`safe_calculate`
    must accept it (digits/operators only — no code can sneak in).
    ``calculate tip ...`` / ``calculate emi ...`` / ``convert ...``
    / ``what is the time`` all fail here and fall through to the
    router, exactly as before.
    """
    text = (clause or "").strip().lower()
    for leader in _ARITHMETIC_LEADERS:
        if text.startswith(leader):
            text = text[len(leader):].strip()
            break
    if not text or not any(ch.isdigit() for ch in text):
        return None
    if not any(op in text for op in _ARITHMETIC_OPERATORS):
        return None
    try:
        safe_calculate(text)
    except ValueError:
        return None
    return text


def _is_coin_flip(clause: str) -> bool:
    """True when ``clause`` asks for a coin flip."""
    low = (clause or "").strip().lower()
    if any(phrase in low for phrase in _COIN_FLIP_PHRASES):
        return True
    return re.search(r"\bsikka\b", low) is not None


def _arithmetic_handler(ctx, query: str) -> None:
    """Internal step: say the answer to a simple calculation."""
    expression = _extract_arithmetic_expression(query)
    if expression is None:
        # Hinglish number words only exist after normalisation
        # ("do plus teen" -> "2 plus 3"): a single step always gets
        # the RAW query (see _clauses_for), so the handler retries
        # on the normalised form before giving up. Found while
        # fixing the execute-permission regression (2 Dec 2026):
        # plan() accepted the step but the handler could not parse
        # it, so the run fell to a clarification.
        expression = _extract_arithmetic_expression(_normalize_query(query))
    if expression is None:
        # Unreachable through plan() (the detector already accepted
        # this clause), but a handler must never crash the loop:
        # say so honestly instead of inventing an answer.
        ctx.say("Sorry, I could not calculate that.")
        return
    ctx.say(f"The answer is {safe_calculate(expression)}.")


def _coin_flip_handler(ctx, query: str) -> None:
    """Internal step: flip a coin (same reply words as the legacy skill)."""
    ctx.say("Heads!" if random.choice(["heads", "tails"]) == "heads"
            else "Tails!")


#: Internal plan-step tools. NOT registered — see the block comment
#: above. ``keywords`` is non-empty only because ``Tool`` requires
#: it; these tools are never scored by the router.
_ARITHMETIC_TOOL = Tool(
    name="__arithmetic__",
    description="Calculate simple arithmetic (internal AgentLoop plan step, not a registry tool)",
    keywords=("calculate",),
    permissions=("read",),
    handler=_arithmetic_handler,
)
_COIN_FLIP_TOOL = Tool(
    name="__coin_flip__",
    description="Flip a coin (internal AgentLoop plan step, not a registry tool)",
    keywords=("flip a coin",),
    permissions=("read",),
    handler=_coin_flip_handler,
)

#: Internal tools by name (``confirm_and_run`` looks here first, so
#: a proposed internal step — read-only, so it is never proposed in
#: practice — would still resolve instead of failing as unknown).
_INTERNAL_TOOLS = {
    _ARITHMETIC_TOOL.name: _ARITHMETIC_TOOL,
    _COIN_FLIP_TOOL.name: _COIN_FLIP_TOOL,
}


def _internal_step_for(clause: str) -> Tool | None:
    """The internal step for ``clause``, or None when it has none.

    Checked BEFORE the router in :meth:`AgentLoop.plan`: arithmetic
    wins over a generic ``what is`` (wiki) match, and a coin flip
    has no router match at all.
    """
    if _extract_arithmetic_expression(clause) is not None:
        return _ARITHMETIC_TOOL
    if _is_coin_flip(clause):
        return _COIN_FLIP_TOOL
    return None


def _clauses_for(query: str, total_steps: int) -> list[str] | None:
    """Per-step clause texts for ``query``, or None when unknown.

    Splits the normalised query and returns the clauses only when
    their count matches the planned step count — otherwise the
    caller falls back to passing the full query to every step (the
    old behaviour, kept for a single step and for plans whose shape
    the splitter cannot account for, e.g. a reference step).
    A single step ALWAYS gets the raw query: normalisation rewrites
    the pronouns a reference step's handler needs ("usko call karo"
    normalises to just "call"), so threading a normalised clause
    into a one-step plan would break it.
    """
    if total_steps <= 1:
        return None
    split = _split_compound(_normalize_query(query))
    if len(split) == total_steps:
        return split
    return None


class AgentLoop:
    """Plan → act → observe → verify, over the tool registry."""

    def __init__(self, ctx=None, store=None, context=None,
                 tools=None, max_steps: int = MAX_STEPS,
                 step_timeout_s: float = DEFAULT_STEP_TIMEOUT_S,
                 tracer=None, confirm_manager=None,
                 verifiers: dict | None = None,
                 auto_confirm: bool = False,
                 pin_session=None, pin_configured: bool | None = None,
                 on_progress=None):
        from .tools import all_tools as _all_tools

        self.ctx = ctx
        self.store = store
        self.context = context
        self.tools = list(tools) if tools is not None else _all_tools()
        self.max_steps = max_steps
        self.step_timeout_s = step_timeout_s
        self.tracer = tracer
        self.confirm_manager = confirm_manager
        # P2 item 43 / Phase 5.0 item 6.2: the Argon2id PIN session
        # (``peter.pin``), FAIL CLOSED. ``pin_configured`` says
        # whether a PIN hash exists; when it is not given it is
        # inferred from the session (a supplied session means a PIN
        # is configured, None means it is not). A sensitive tool
        # executes only when a PIN is configured AND the session is
        # unlocked. When no PIN is configured the run stops with
        # ``awaiting_pin`` and a set-a-PIN clarification — the nonce
        # confirmation alone never authorises a sensitive step, and
        # a voice match never does either.
        self.pin_session = pin_session
        self.pin_configured = (
            pin_session is not None if pin_configured is None
            else bool(pin_configured)
        )
        if verifiers is None:
            # Phase 3 (3B.12): computer tools verify against real
            # state by default (file exists, window open, ...). A
            # failed import leaves the loop with no verifiers rather
            # than breaking it.
            try:
                from .computer.verify import computer_verifiers

                verifiers = computer_verifiers()
            except (ImportError, OSError, RuntimeError, AttributeError, ValueError):
                # Verifiers are optional.
                verifiers = {}
        self.verifiers = dict(verifiers or {})
        self.auto_confirm = auto_confirm
        self._cancelled = False
        self._paused = False
        # P3 item 74: live progress listeners. Each is called with
        # one event dict per step (plus run_started / run_finished);
        # a listener that raises is ignored, never breaking a run.
        self._progress_listeners: list = []
        if on_progress is not None:
            self._progress_listeners.append(on_progress)

    def pin_gate(self) -> tuple[bool, str]:
        """(allowed, reason) for a sensitive step (Phase 5.0, 6.2).

        Fail closed in both refused states: no PIN configured, or
        the session locked/expired. A voice match is never consulted
        here — it cannot authorise a sensitive step.
        """
        if not self.pin_configured:
            return False, (
                "No PIN is set. Sensitive actions are refused until "
                "a PIN is set — run the setup wizard "
                "(python main.py setup) and set a PIN, then unlock "
                "with it and try again."
            )
        if self.pin_session is None:
            return False, (
                "No PIN session is available. Sensitive actions are "
                "refused — set a PIN via the setup wizard "
                "(python main.py setup) and try again."
            )
        if not self.pin_session.is_unlocked():
            return False, (
                "This needs your PIN first. Unlock with your PIN, "
                "then try again."
            )
        return True, ""

    # -- control ------------------------------------------------------
    def cancel(self) -> None:
        """Cancel the running task (G5); the run stops before the next step."""
        self._cancelled = True

    @property
    def cancelled(self) -> bool:
        return self._cancelled

    def pause(self) -> None:
        """Pause the running task (P3 item 73).

        The run stops before the next step; steps already finished
        stay finished and the rest are kept on the returned run
        (``AgentRun.pending``) for :meth:`resume_run`. A pause
        requested before a run starts is cleared by :meth:`run` —
        pause only takes effect mid-run, from a handler or another
        thread, exactly like :meth:`cancel`. Pausing does not cancel:
        a paused run is resumed, not restarted.
        """
        self._paused = True

    def resume(self) -> None:
        """Clear a pause request (P3 item 73).

        This only clears the flag; the paused run itself is
        continued by :meth:`resume_run` (or by passing the run
        back to the caller, which owns it).
        """
        self._paused = False

    @property
    def paused(self) -> bool:
        return self._paused

    # -- live progress ------------------------------------------------
    def add_progress_listener(self, callback) -> None:
        """Subscribe ``callback`` to live progress events (P3 item 74).

        The callback receives one dict per event: ``run_started`` /
        ``run_resumed`` / ``run_finished`` (with ``total``,
        ``completed`` and the run ``status``) and, per step,
        ``step_started`` / ``step_completed`` (with the 1-based
        ``step`` number, the planned ``total``, the ``tool`` name
        and the step ``status``). Registering the same callback
        twice subscribes it once.
        """
        if callback is not None and callback not in self._progress_listeners:
            self._progress_listeners.append(callback)

    def remove_progress_listener(self, callback) -> None:
        """Unsubscribe a progress callback (P3 item 74)."""
        if callback in self._progress_listeners:
            self._progress_listeners.remove(callback)

    def _emit_progress(self, event: dict) -> None:
        """Deliver one progress event; a failing listener is ignored."""
        for callback in list(self._progress_listeners):
            try:
                callback(event)
            except Exception:  # noqa: BLE001 - DELIBERATE broad: progress listeners are injected callbacks; ANY listener failure is ignored so a run is never broken (rule 9)
                pass

    # -- planning -----------------------------------------------------
    def plan(self, query: str) -> tuple[list[tuple], str]:
        """Plan steps for ``query``.

        Returns ``(steps, clarification)`` where ``steps`` is a list
        of ``(tool, confidence)`` and ``clarification`` is "" when a
        plan exists, else the question to ask the user.
        """
        # A2.5: a reference ("usko call karo") plans its own step.
        # Resolve on the RAW query: normalization rewrites the
        # pronouns ("usko" -> "that") the resolver needs to see.
        state = RecentState.from_store(self.store, self.context)
        reference = _resolve_reference(query, state, self.context)
        normalized = _normalize_query(query)
        if reference is not None:
            tool_name = _REFERENCE_TOOLS.get(reference["action"])
            if tool_name:
                # This loop's own tool list first (a test or a
                # specialised agent may substitute a handler), then
                # the global registry.
                tool = next(
                    (t for t in self.tools if t.name == tool_name), None
                )
                if tool is None:
                    from .tools.registry import get_tool

                    tool = get_tool(tool_name)
                if tool is not None:
                    return [(tool, 1.0)], ""
        # Phase 3, 3.8 (fixed 2 Dec 2026): split BOTH the as-spoken
        # query and its normalised form. Normalisation is lossy —
        # the fuzzy step "corrects" words that were already right
        # ("run diag" -> "run dice": diag is not in the wordlist,
        # dice is 2 edits away with the same Soundex), so a clause
        # that is routed ONLY in its normalised form loses the
        # exact keyword match and the run falls through to a
        # clarification. Each clause is therefore tried as-spoken
        # first, then normalised — the same original-first rule
        # :func:`peter.router.route` applies internally. The two
        # clause lists pair up by index (normalisation never
        # adds/removes "and"/"aur"); when they do not (a clause
        # that normalises to empty), fall back to the normalised
        # list alone, as before.
        norm_clauses = _split_compound(normalized)
        orig_clauses = _split_compound((query or "").strip().lower())
        if len(orig_clauses) == len(norm_clauses):
            clause_pairs = list(zip(orig_clauses, norm_clauses))
        else:
            clause_pairs = [(c, c) for c in norm_clauses]
        steps: list[tuple] = []
        for clause, norm_clause in clause_pairs:
            # Phase 3, 3.8: arithmetic / coin-flip clauses have no
            # registry tool, so they plan as internal steps (defined
            # above — the registry is untouched). Checked before the
            # router: "what is 5 plus 5" must calculate, not go to wiki.
            # The original form first ("2 plus 3"), then the
            # normalised form ("do plus teen" -> "2 plus 3" — the
            # Hindi number words only exist after normalisation).
            internal = _internal_step_for(clause)
            if internal is None and norm_clause != clause:
                internal = _internal_step_for(norm_clause)
            if internal is not None:
                steps.append((internal, 1.0))
                continue
            # Original form first ("run diag" matches its keyword),
            # normalised form as the fallback ("tine" -> time,
            # "samay kya hai" -> time).
            result = _route(clause, tools=self.tools)
            if result.tool is None and norm_clause != clause:
                result = _route(norm_clause, tools=self.tools)
            if result.tool is None:
                if result.ambiguous and result.candidates:
                    names = ", ".join(
                        t.name for t, _ in result.candidates[:2]
                    )
                    return [], (
                        f"Did you mean {names}? "
                        "Please say which one."
                    )
                return [], (
                    "I didn't understand that. Could you say it "
                    "another way?"
                )
            steps.append((result.tool, result.confidence))
        if len(steps) > self.max_steps:
            return [], ""
        return steps, ""

    # -- verification -------------------------------------------------
    def verify(self, tool_name: str, reply: str, before: dict) -> tuple[bool, str]:
        """Verify a step actually did what it claimed (2C.17).

        Default: a non-empty reply with no error phrase. A registered
        verifier (``verifiers[tool_name]``) gets ``(reply, before)``
        and returns ``(ok, detail)``; it may consult the store.
        """
        verifier = self.verifiers.get(tool_name)
        if verifier is not None:
            # A verifier is a callable returning (ok, detail).
            if callable(verifier):
                try:
                    ok, detail = verifier(reply, before)
                    return bool(ok), str(detail)
                except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: verifiers are injected callables; ANY verifier failure means the step could not be checked, so it must not pass
                    return False, f"verifier error: {exc}"
            return False, "verifier is not callable"
        if not (reply or "").strip():
            return False, "no reply from tool"
        if _is_error_reply(reply):
            return False, "tool reported an error"
        return True, "reply produced, no error reported"

    # -- execution ----------------------------------------------------
    def _run_step(self, tool, query: str,
                  previous_replies: list[str] | None = None) -> AgentStep:
        """Execute one step under the per-step timeout (G4).

        ``query`` is THIS step's clause text, never the full compound
        query (Phase 3, 3.8). ``previous_replies`` are the verified
        replies of the earlier steps in this run, exposed to the
        handler on its capturing context so a later step can build
        on an earlier result.
        """
        capturing = _CapturingCtx(self.ctx)
        capturing.previous_replies = list(previous_replies or [])
        # Phase 3 (3B.6): a step running here has already passed the
        # loop's confirmation gate (or auto_confirm, in tests) — the
        # handler may read this to allow its own destructive actions.
        capturing.agent_confirmed = bool(self.auto_confirm)
        started = time.monotonic()
        status = "done"
        detail = ""
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        try:
            future = pool.submit(tool.handler, capturing, query)
            future.result(timeout=self.step_timeout_s)
        except concurrent.futures.TimeoutError:
            status = "timeout"
            detail = f"step exceeded {self.step_timeout_s}s"
        except ToolError as exc:
            # Typed tool failure (item 133): the structured code names
            # the failure (not_found / invalid_args / not_permitted /
            # unavailable / failed); the message stays user-facing.
            status = "failed"
            detail = f"ToolError[{exc.tool}:{exc.code}]: {exc.message}"
        except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: tool handlers are arbitrary callables; ANY handler error is a step failure, never a run crash (rule 9)
            status = "failed"
            detail = f"{type(exc).__name__}: {exc}"
        finally:
            # Never wait for a timed-out step: the pool is dropped
            # (the stray thread finishes on its own).
            pool.shutdown(wait=False, cancel_futures=True)
        latency = (time.monotonic() - started) * 1000.0
        reply = " ".join(capturing.replies).strip()
        return AgentStep(
            tool=tool.name, confidence=0.0, status=status, reply=reply,
            detail=detail, latency_ms=round(latency, 1),
        )

    def _execute_plan(self, query: str, steps: list[tuple],
                      run: AgentRun | None = None,
                      step_queries: list[str] | None = None) -> AgentRun:
        """Run planned steps; returns the run (never raises).

        When ``run`` is given (from :meth:`resume_run`), the steps
        continue that run instead of starting a new one: finished
        steps stay finished, step numbers continue, and the planned
        ``total`` reported to progress listeners is the original
        plan's length.

        Clause threading (Phase 3, 3.8): each step receives its OWN
        clause's text (``step_queries`` when the caller supplies
        them, else the clauses split from ``query`` when their count
        matches the planned step count), indexed by step number so
        a resumed run keeps the right clause per step. When no
        clause list is known, a step gets the full ``query`` (the
        old behaviour, kept for a single step).
        """
        started = time.monotonic()
        if run is None:
            run = AgentRun(query=query, status="done")
            pending = list(steps)
        else:
            pending = list(run.pending)
            run.pending = []
            # The resumed pass starts clean: a terminal status is
            # set by the loop below (done / paused / cancelled / ...),
            # never inherited from the earlier part of the run.
            run.status = "done"
        total = len(run.steps) + len(pending)
        if step_queries is not None:
            step_texts: list[str] | None = list(step_queries)
        else:
            step_texts = _clauses_for(query, total)
        #: Verified replies of the steps already finished in this
        #: run (empty on a fresh run; the finished steps on a
        #: resumed one). Each later step's handler sees these on
        #: its capturing context (``ctx.previous_replies``) so it
        #: can build on an earlier result — chained steps, 3.8.
        previous_replies: list[str] = [
            s.reply for s in run.steps if s.verified and s.reply
        ]
        self._emit_progress({
            "event": "run_resumed" if run.steps else "run_started",
            "query": query, "total": total,
            "completed": len(run.steps),
        })
        try:
            while pending:
                tool, confidence = pending[0]
                step_no = len(run.steps) + 1
                # This step's own clause text (3.8): the clause at
                # this step's index in the plan, or the full query
                # when no clause list is known. ``len(run.steps)``
                # is the index because every iteration appends
                # exactly one step (done, failed, or proposed).
                step_query = query
                if (step_texts is not None
                        and len(run.steps) < len(step_texts)):
                    step_query = step_texts[len(run.steps)]
                if self._cancelled:
                    run.status = "cancelled"
                    run.pending = list(pending)
                    break
                if self._paused:
                    run.status = "paused"
                    run.pending = list(pending)
                    break
                if len(run.steps) >= self.max_steps:
                    run.status = "budget_exceeded"
                    break
                self._emit_progress({
                    "event": "step_started", "step": step_no,
                    "total": total, "tool": tool.name,
                    "status": "started",
                })
                # A2.4: write/sensitive tools need confirmation first.
                if not tool.read_only and not self.auto_confirm:
                    run.status = "awaiting_confirmation"
                    run.proposal = {
                        "tool": tool.name,
                        "query": step_query,
                        "note": (
                            f"Run {tool.name}? ({tool.description})"
                        ),
                    }
                    proposed = AgentStep(
                        tool=tool.name, confidence=confidence,
                        status="proposed",
                        detail="needs user confirmation",
                    )
                    run.steps.append(proposed)
                    pending.pop(0)
                    # Phase 3, 3.8: the steps after the proposed one
                    # are still pending — record them on the run
                    # (like cancel/pause do) instead of silently
                    # dropping the rest of the plan. The caller
                    # continues them after the user confirms.
                    run.pending = list(pending)
                    self._emit_progress({
                        "event": "step_completed", "step": step_no,
                        "total": total, "tool": tool.name,
                        "status": "proposed", "verified": False,
                    })
                    break
                # P2 item 43 / Phase 5.0 item 6.2: a sensitive tool
                # needs a PIN at execution time — after confirmation,
                # not instead of it. A nonce says the user heard the
                # proposal; it is not a PIN, ``auto_confirm`` does
                # not bypass this gate, and a voice match never
                # satisfies it. The gate FAILS CLOSED: no PIN
                # configured, or a locked/expired session, stops the
                # run with ``awaiting_pin`` and the step never runs.
                if "sensitive" in tool.permissions:
                    allowed, reason = self.pin_gate()
                    if not allowed:
                        run.status = "awaiting_pin"
                        run.clarification = reason
                        run.proposal = {
                            "tool": tool.name,
                            "query": step_query,
                            "note": (
                                f"Run {tool.name}? ({tool.description})"
                            ),
                        }
                        proposed = AgentStep(
                            tool=tool.name, confidence=confidence,
                            status="proposed",
                            detail="needs PIN unlock",
                        )
                        run.steps.append(proposed)
                        pending.pop(0)
                        # Phase 3, 3.8: as with awaiting_confirmation
                        # above — the rest of the plan stays pending on
                        # the run instead of being dropped.
                        run.pending = list(pending)
                        self._emit_progress({
                            "event": "step_completed", "step": step_no,
                            "total": total, "tool": tool.name,
                            "status": "proposed", "verified": False,
                        })
                        break
                pending.pop(0)
                step = self._run_step(tool, step_query, previous_replies)
                step.confidence = confidence
                # Verify, retry once on failure (2C.17), then clarify.
                verified, detail = self.verify(tool.name, step.reply, {})
                if step.status == "done" and verified:
                    step.verified = True
                    step.detail = detail
                    previous_replies.append(step.reply)
                elif step.status == "timeout":
                    step.detail = detail or step.detail
                    run.steps.append(step)
                    run.status = "failed"
                    run.clarification = (
                        f"The {tool.name} step timed out. "
                        "Please try again."
                    )
                    self._emit_progress({
                        "event": "step_completed", "step": step_no,
                        "total": total, "tool": tool.name,
                        "status": step.status,
                        "verified": step.verified,
                    })
                    break
                else:
                    retry = self._run_step(tool, step_query,
                                           previous_replies)
                    retry.confidence = confidence
                    verified, detail = self.verify(tool.name, retry.reply, {})
                    if retry.status == "done" and verified:
                        retry.verified = True
                        retry.detail = detail
                        previous_replies.append(retry.reply)
                        run.steps.append(retry)
                        self._emit_progress({
                            "event": "step_completed", "step": step_no,
                            "total": total, "tool": tool.name,
                            "status": retry.status,
                            "verified": retry.verified,
                        })
                        continue
                    retry.detail = detail or retry.detail
                    run.steps.append(retry)
                    run.status = "needs_clarification"
                    run.clarification = (
                        f"The {tool.name} step did not work "
                        f"({retry.detail}). Could you say it another way?"
                    )
                    self._emit_progress({
                        "event": "step_completed", "step": step_no,
                        "total": total, "tool": tool.name,
                        "status": retry.status,
                        "verified": retry.verified,
                    })
                    break
                run.steps.append(step)
                self._emit_progress({
                    "event": "step_completed", "step": step_no,
                    "total": total, "tool": tool.name,
                    "status": step.status,
                    "verified": step.verified,
                })
        finally:
            # Cumulative across a resume: a resumed run's latency
            # is the first part's plus this part's.
            run.latency_ms = round(
                run.latency_ms + (time.monotonic() - started) * 1000.0, 1
            )
            self._emit_progress({
                "event": "run_finished", "total": total,
                "completed": len(run.steps), "status": run.status,
            })
        return run

    def resume_run(self, run: AgentRun) -> AgentRun:
        """Continue a run that stopped at ``paused`` (P3 item 73).

        The steps in ``run.pending`` run in plan order, appended to
        the steps already finished — the run is continued, not
        restarted, so replies and step numbers stay in order. The
        pause flag is cleared here: resuming is the unpause. A run
        that is not paused (or has nothing pending) is returned
        unchanged; a run cancelled while paused stays cancelled and
        its pending steps never run. The trace log is not re-recorded
        (it already holds the run as first returned by :meth:`run`).
        """
        if run.status != "paused" or not run.pending:
            return run
        self._paused = False
        if self._cancelled:
            run.status = "cancelled"
            return run
        return self._execute_plan(run.query, [], run=run)

    def run(self, query: str) -> AgentRun:
        """Plan and execute ``query``; returns the run record."""
        started = time.monotonic()
        self._cancelled = False
        # A fresh run starts unpaused: a pause requested before the
        # run (or left over from an earlier one) does not apply.
        self._paused = False
        if not (query or "").strip():
            return AgentRun(query=query, status="no_tool",
                            clarification="Nothing to do.")
        steps, clarification = self.plan(query)
        if not steps:
            if len(_split_compound(_normalize_query(query))) > self.max_steps:
                run = AgentRun(query=query, status="budget_exceeded",
                               clarification=(
                                   "That needs more than "
                                   f"{self.max_steps} steps. Please split "
                                   "it into smaller requests."
                               ))
            else:
                run = AgentRun(query=query, status="needs_clarification",
                               clarification=clarification)
            run.latency_ms = round((time.monotonic() - started) * 1000.0, 1)
            self._record_trace(run)
            return run
        run = self._execute_plan(query, steps)
        self._record_trace(run)
        return run

    def confirm_and_run(self, run: AgentRun) -> AgentRun:
        """Execute a run that stopped at ``awaiting_confirmation``.

        The caller (Assistant) asks the user first; this method only
        runs after an explicit yes. The proposal step is re-run with
        confirmation satisfied, with exactly the clause the proposal
        carried (Phase 3, 3.8 — not the full compound query). A
        ``sensitive`` tool may still stop at ``awaiting_pin`` here
        when no PIN is configured or the PIN session is locked or
        expired (P2 item 43 / 6.2) — confirmation is not a PIN.
        """
        if run.status != "awaiting_confirmation" or not run.proposal:
            return run
        from .tools.registry import get_tool

        # Resolve the proposed tool from THIS loop's own tool list
        # first (the proposal was planned from those tools — a loop
        # built with substitute or subset tools must confirm the
        # tool it actually planned, not a same-named registry tool),
        # then the internal steps, then the global registry.
        tool = next(
            (t for t in self.tools if t.name == run.proposal["tool"]),
            None,
        )
        if tool is None:
            tool = _INTERNAL_TOOLS.get(run.proposal["tool"]) or get_tool(
                run.proposal["tool"]
            )
        if tool is None:
            run.status = "failed"
            run.clarification = "That tool no longer exists."
            return run
        self.auto_confirm = True
        try:
            confirmed = self._execute_plan(
                run.proposal["query"], [(tool, 1.0)],
                step_queries=[run.proposal["query"]],
            )
        finally:
            self.auto_confirm = False
        # Keep the proposal step out; the confirmed steps replace it.
        run.steps = [
            s for s in run.steps if s.status != "proposed"
        ] + confirmed.steps
        run.status = confirmed.status
        # Phase 5.0 item 6.2: carry the inner run's clarification
        # through — without this, an ``awaiting_pin`` stop lost its
        # reason (e.g. the set-a-PIN message) and the caller saw an
        # empty clarification.
        run.clarification = confirmed.clarification
        run.proposal = None
        return run

    def _record_trace(self, run: AgentRun) -> None:
        if self.tracer is None or not getattr(self.tracer, "enabled", False):
            return
        try:
            self.tracer.record({
                "query": run.query,
                "agent_run": True,
                "status": run.status,
                "steps": [
                    {
                        "tool": s.tool, "confidence": s.confidence,
                        "status": s.status, "verified": s.verified,
                        "detail": s.detail,
                        "latency_ms": s.latency_ms,
                    }
                    for s in run.steps
                ],
                "clarification": run.clarification,
                "latency_ms": {"total": run.latency_ms},
            })
        except Exception:  # noqa: BLE001 - DELIBERATE broad: tracing must never break a run
            pass
