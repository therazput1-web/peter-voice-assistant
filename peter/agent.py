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
  Since 10.20 the reply ALSO passes self-verification against the
  step's own clause (``peter.verification``: type/shape checks,
  plausibility checks, per-tool shape checkers) — a parroted
  request or an empty value never verifies, even when a registered
  verifier passed.
  A failed step is retried up to ``max_retries`` times (default 1),
  then the loop asks for clarification instead of looping forever.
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
- **Internal plan steps (Phase 3, 3.8; Phase 7, 6.0).** Arithmetic
  (``calculate 45 * 12``) and coin-flip (``flip a coin``) clauses
  are plannable as INTERNAL steps (``__arithmetic__`` /
  ``__coin_flip__``) — deterministic, stdlib-only executors defined
  in this module. They are NOT registry tools: the 79-tool registry
  is untouched by them (no new module, no new ``register`` call for
  the internal steps), and the internal tools never appear in
  ``AgentLoop.tools`` or in any agent's tool subset. Arithmetic
  reuses ``peter.core.safe_calculate``
  (digits/operators only, no code execution); the coin flip uses
  ``random.choice`` over ``heads``/``tails`` with the same reply
  words as the legacy coin skill. Phase 7 adds the same shape for
  prime checks (``is 17 a prime number`` -> ``__prime__``) and
  square roots (``square root of 144`` -> ``__sqrt__``): trial
  division and ``math.sqrt`` / ``math.isqrt``, both deterministic
  and stdlib-only, verified by the ``_check_number`` shape checker
  in ``peter.verification`` (both replies name a number).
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
  retried up to ``max_retries`` times (default 1), then the run
  stops with ``needs_clarification`` —
  the missing step's output is never invented.
- **Error-aware replanning (PETER 5.0, Section 10, 10.1/10.4).**
  When a step fails its retry, the loop re-routes the step's clause
  with the failed tool excluded: if a DIFFERENT tool routes cleanly,
  the plan is revised and that tool runs the same clause instead —
  the run adapts instead of giving up. A replan never bypasses the
  gates: a write/sensitive alternative still stops at
  ``awaiting_confirmation`` / ``awaiting_pin``. At most
  :data:`MAX_REPLANS_PER_RUN` replans per run, and a tool already
  tried for the same clause is never tried again. A timed-out step
  is never replanned: its thread may still be running, so an
  alternative could double-execute a side effect. The failed
  attempt stays on the run record, marked with the replan, so the
  recovery is honest about what happened.
- **Live tool resolution (10.1).** A planned step is re-resolved by
  name against the loop's current tool list at execution time: if
  the tool vanished since planning (context changed), the step is
  treated as failed and replanned, not run from a stale object.
- **Run recording (10.7).** A caller may pass ``run_recorder`` (a
  callable taking the run); it is called after every step and at
  the end of the run, so a crash at any step boundary leaves a
  resumable record on disk (see ``peter/resumable.py``). A recorder
  that raises never breaks a run.
- **Budget + cancellation (G4/G5).** At most ``MAX_STEPS`` steps;
  :meth:`cancel` stops the run before the next step, and a cancelled
  run reports the steps it already finished.
- **Execution budgets (PETER 5.0, 10.19).** Each run carries an
  :class:`peter.budgets.ExecutionBudget` (max steps, max wall-clock
  time, max tool calls — defaults 5 / 300s / 15). The budget is
  checked before every step and before every retry; a run that
  exceeds it stops with ``budget_exceeded`` and a reason naming
  the exhausted dimension. Budgets are configurable per loop and
  never silently disabled: a dimension is ``None`` only by an
  explicit opt-out, and a zero/negative value is rejected.
- **Zero-trust tool execution (PETER 5.0, 10.21).** When the loop
  carries a :class:`peter.zero_trust.ZeroTrustGate`, every tool
  call is checked against the context's explicit allow-list (plus
  a confirmation requirement for ``write`` / ``execute`` /
  ``sensitive`` tools and argument validation) before it runs —
  after the confirmation and PIN gates, never instead of them. A
  call without permission is refused, logged, and stops the run
  with ``failed``.
- **Failure recovery (PETER 5.0, 10.17).** A failed step is retried
  up to ``max_retries`` times (default 1 — the long-standing
  contract: first try + one retry), with exponential backoff between
  attempts when ``retry_backoff_s`` is set (delay ``base *
  2**(attempt-1)``, injected ``retry_sleep`` so tests never wait).
  When the retries are exhausted, a registered read-only fallback
  tool (``fallbacks={tool: fallback}``) runs once with the same
  clause; a fallback that verifies replaces the failed step. A
  fallback is NEVER a write / execute / sensitive tool and never
  the tool itself, so recovery cannot smuggle a state change past
  the confirmation / PIN gates — those gates run before the step,
  and the fallback path only ever executes read-only tools. A
  timed-out step is NOT retried: a hang is fail-fast by design
  (G4), and retrying it would double the wall time for a handler
  that already proved slow. Permanent failures still stop the chain
  honestly (``needs_clarification``) — recovery never invents a
  result.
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
  verification depends on the last), so a longer request is refused
  with ``budget_exceeded`` and the user splits it. Error-aware
  replanning (10.1/10.4) revises a step's tool after a failure; it
  does not extend the cap — a replan replaces a failed step, it
  never adds a sixth planned step. Multi-step runs of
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
import math
import random
import re
import time
import uuid
from dataclasses import dataclass, field

from . import emergency as _emergency
from .budgets import DEFAULT_BUDGET, BudgetTracker, ExecutionBudget
from .core import safe_calculate
from .errors import ToolError
from .hinglish import normalize as _normalize_query
from .reference import RecentState
from .reference import resolve as _resolve_reference
from .router import route as _route
from .tools.registry import Tool

#: Hard cap on steps per run (tracker 2C.15). A compound query that
#: needs more is refused with "budget_exceeded", not run forever.
MAX_STEPS = 5
#: Default per-step wall-clock budget (seconds; audit G4).
DEFAULT_STEP_TIMEOUT_S = 30.0
#: Max error-aware replans per run (Section 10, 10.1/10.4). A replan
#: revises the plan after a failed step; the cap bounds the extra
#: work a run can do and stops replan ping-pong between tools.
MAX_REPLANS_PER_RUN = 3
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


#: Formal PETER 6.0 §12 task lifecycle states.
TASK_STATES = (
    "PENDING",
    "PLANNING",
    "WAITING_PERMISSION",
    "RUNNING",
    "WAITING_USER",
    "PAUSED",
    "COMPLETED",
    "FAILED",
    "CANCELLED",
)

_STATUS_TO_TASK_STATE = {
    "done": "COMPLETED",
    "awaiting_confirmation": "WAITING_PERMISSION",
    "awaiting_pin": "WAITING_PERMISSION",
    "needs_clarification": "WAITING_USER",
    "paused": "PAUSED",
    "cancelled": "CANCELLED",
    "budget_exceeded": "FAILED",
    "failed": "FAILED",
    "no_tool": "FAILED",
}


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
    #: PETER 6.0 §12 orchestrator task identifier + lifecycle stage trace
    #: (PLAN -> VALIDATE -> AUTHORIZE -> ACT -> OBSERVE -> VERIFY -> REPORT).
    task_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    stage_history: list[str] = field(default_factory=list)

    @property
    def task_state(self) -> str:
        """Formal PETER 6.0 TaskState mapped from ``status``."""
        return _STATUS_TO_TASK_STATE.get(self.status, "RUNNING")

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

    def __init__(self, ctx, delegate_say: bool = True):
        self._ctx = ctx
        #: 10.15: when False, replies are captured but NOT spoken
        #: through the wrapped ctx — parallel steps share one ctx,
        #: and speaking from several threads at once would garble
        #: the output. The loop replays the captured replies in
        #: plan order from the run record instead.
        self.delegate_say = delegate_say
        self.replies: list[str] = []
        #: Set by the agent loop before a step runs (Phase 3, 3B.6):
        #: True when the step already passed the confirmation gate.
        self.agent_confirmed = False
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
        if not self.delegate_say:
            return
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
# the 79-tool registry (there is no arithmetic tool and no coin tool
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


#: A prime-check clause: "is 17 a prime number" / "17 is prime" /
#: "is 17 prime". The number must come first or right after "is",
#: and the clause must end at the prime phrase (a trailing "and"
#: was already split off by :func:`_split_compound`), so "is 17 a
#: prime minister" never plans as a prime check.
_PRIME_RE = re.compile(
    r"(?:^|\bis\s+)(?P<num>\d+)\s+(?:is\s+)?(?:a\s+)?prime"
    r"(?:\s+number)?\s*[?.!]*$",
    re.IGNORECASE,
)

#: A square-root clause: "square root of 144" / "sqrt of 2".
_SQRT_RE = re.compile(
    r"(?:square\s+root|sqrt)\s+of\s+(?P<num>\d+(?:\.\d+)?)",
    re.IGNORECASE,
)


def _extract_prime_number(clause: str) -> int | None:
    """The integer a prime-check clause asks about, or None."""
    match = _PRIME_RE.search((clause or "").strip().lower())
    if match is None:
        return None
    try:
        return int(match.group("num"))
    except ValueError:
        return None


def _extract_sqrt_number(clause: str) -> float | None:
    """The number a square-root clause asks about, or None."""
    match = _SQRT_RE.search((clause or "").strip().lower())
    if match is None:
        return None
    try:
        return float(match.group("num"))
    except ValueError:
        return None


def _is_prime(number: int) -> bool:
    """Deterministic primality check (trial division, stdlib only)."""
    if number < 2:
        return False
    if number % 2 == 0:
        return number == 2
    divisor = 3
    while divisor * divisor <= number:
        if number % divisor == 0:
            return False
        divisor += 2
    return True


def _prime_handler(ctx, query: str) -> None:
    """Internal step: say whether a number is prime."""
    number = _extract_prime_number(query)
    if number is None:
        # Same normalisation retry as the arithmetic handler: the
        # Hindi number words only exist after normalisation.
        number = _extract_prime_number(_normalize_query(query))
    if number is None:
        # Unreachable through plan() (the detector already accepted
        # this clause), but a handler must never crash the loop:
        # say so honestly instead of inventing an answer.
        ctx.say("Sorry, I could not check that.")
        return
    if _is_prime(number):
        ctx.say(f"{number} is a prime number.")
    else:
        ctx.say(f"{number} is not a prime number.")


def _sqrt_handler(ctx, query: str) -> None:
    """Internal step: say the square root of a number."""
    number = _extract_sqrt_number(query)
    if number is None:
        number = _extract_sqrt_number(_normalize_query(query))
    if number is None:
        # Unreachable through plan(); see _prime_handler.
        ctx.say("Sorry, I could not calculate that.")
        return
    root = math.sqrt(number)
    if root == int(root):
        ctx.say(f"The square root of {number:g} is {int(root)}.")
    else:
        ctx.say(f"The square root of {number:g} is {root:.4f}.")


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
_PRIME_TOOL = Tool(
    name="__prime__",
    description="Check whether a number is prime (internal AgentLoop plan step, not a registry tool)",
    keywords=("prime number",),
    permissions=("read",),
    handler=_prime_handler,
)
_SQRT_TOOL = Tool(
    name="__sqrt__",
    description="Square root of a number (internal AgentLoop plan step, not a registry tool)",
    keywords=("square root",),
    permissions=("read",),
    handler=_sqrt_handler,
)

#: Internal tools by name (``confirm_and_run`` looks here first, so
#: a proposed internal step — read-only, so it is never proposed in
#: practice — would still resolve instead of failing as unknown).
_INTERNAL_TOOLS = {
    _ARITHMETIC_TOOL.name: _ARITHMETIC_TOOL,
    _COIN_FLIP_TOOL.name: _COIN_FLIP_TOOL,
    _PRIME_TOOL.name: _PRIME_TOOL,
    _SQRT_TOOL.name: _SQRT_TOOL,
}


def _internal_step_for(clause: str) -> Tool | None:
    """The internal step for ``clause``, or None when it has none.

    Checked BEFORE the router in :meth:`AgentLoop.plan`: arithmetic
    wins over a generic ``what is`` (wiki) match, and a coin flip
    has no router match at all. Prime and square-root clauses are
    checked after arithmetic (their text has no arithmetic operator,
    so there is no overlap) and before the router.
    """
    if _extract_arithmetic_expression(clause) is not None:
        return _ARITHMETIC_TOOL
    if _is_coin_flip(clause):
        return _COIN_FLIP_TOOL
    if _extract_prime_number(clause) is not None:
        return _PRIME_TOOL
    if _extract_sqrt_number(clause) is not None:
        return _SQRT_TOOL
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
                 on_progress=None, run_recorder=None,
                 max_retries: int = 1,
                 retry_backoff_s: float = 0.0,
                 retry_sleep=None,
                 fallbacks: dict | None = None,
                 checkpoint_store=None,
                 budget: ExecutionBudget | None = None,
                 zero_trust=None):
        from .tools import all_tools as _all_tools

        self.ctx = ctx
        self.store = store
        self.context = context
        self.tools = list(tools) if tools is not None else _all_tools()
        self.max_steps = max_steps
        self.step_timeout_s = step_timeout_s
        # 10.17: failure-recovery policy. Defaults preserve the
        # long-standing contract exactly (one retry, no delay, no
        # fallback); callers opt into stronger recovery explicitly.
        if max_retries < 0:
            raise ValueError("max_retries must be >= 0")
        if retry_backoff_s < 0:
            raise ValueError("retry_backoff_s must be >= 0")
        self.max_retries = max_retries
        self.retry_backoff_s = retry_backoff_s
        self._retry_sleep = retry_sleep or time.sleep
        self.fallbacks = dict(fallbacks or {})
        # 10.18: the checkpoint store for :meth:`resume_checkpoint`
        # (a :class:`peter.checkpoints.CheckpointStore`, or None).
        # Recording itself uses the existing ``run_recorder`` hook —
        # pass ``store.recorder(task_id)`` as the recorder.
        self.checkpoint_store = checkpoint_store
        # 10.19: the per-task execution budget (defaults enforced
        # unless the caller passes another; never silently disabled).
        self.budget = budget if budget is not None else DEFAULT_BUDGET
        #: Live accounting for the current run; created fresh by
        #: :meth:`run` / :meth:`run_parallel`, never reset by a
        #: resume, so a runaway task cannot escape its budget by
        #: being paused and resumed.
        self._budget_tracker: BudgetTracker | None = None
        # 10.21: the zero-trust gate for this loop's context (a
        # :class:`peter.zero_trust.ZeroTrustGate`, or None for no
        # extra enforcement beyond the confirmation / PIN gates).
        self.zero_trust = zero_trust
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
        # Section 10, 10.7: an optional callable taking the run,
        # invoked after every step and at the end of the run so a
        # crash at any step boundary leaves a resumable record.
        # ``peter.resumable.StepRecorder`` is the implementation.
        # A recorder that raises never breaks a run (see
        # :meth:`_record_run`).
        self.run_recorder = run_recorder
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
        # PETER 6.0 (G3): a brute-force lockout refuses the step
        # even for the correct PIN, until it expires. The getattr
        # guard is for test doubles that predate the lockout API.
        is_locked_out = getattr(self.pin_session, "is_locked_out", None)
        if callable(is_locked_out) and is_locked_out():
            remaining = int(self.pin_session.lockout_remaining_s())
            return False, (
                "Too many wrong PIN attempts. The PIN is locked for "
                f"{remaining} more seconds — try again after that."
            )
        if not self.pin_session.is_unlocked():
            return False, (
                "This needs your PIN first. Unlock with your PIN, "
                "then try again."
            )
        return True, ""

    # -- adaptive planning (Section 10, 10.1/10.4/10.7) --------------
    def _record_run(self, run: AgentRun) -> None:
        """Call the run recorder, if any; a failing recorder is ignored."""
        if self.run_recorder is None:
            return
        try:
            self.run_recorder(run)
        except Exception:  # noqa: BLE001 - DELIBERATE broad: recording must never break a run
            pass

    def _live_tool(self, tool):
        """The current tool object for a planned step, or None.

        Re-resolved by name against this loop's tool list (plus the
        internal plan steps, which are never in the list): a plan
        made before the context changed must not run a stale tool
        object. Internal steps resolve from ``_INTERNAL_TOOLS``.
        """
        if tool.name in _INTERNAL_TOOLS:
            return _INTERNAL_TOOLS[tool.name]
        return next((t for t in self.tools if t.name == tool.name), None)

    def _replan_step(self, clause: str, exclude: set[str]) -> tuple | None:
        """Alternative tool for ``clause`` after the excluded tools failed.

        Re-routes the clause with every tool in ``exclude`` removed
        from the candidate list. Returns ``(tool, confidence)`` when
        a DIFFERENT tool routes cleanly, else None. An ambiguous or
        below-threshold route never replans — the run clarifies
        instead of guessing.
        """
        candidates = [t for t in self.tools if t.name not in exclude]
        result = _route(clause, tools=candidates)
        if result.tool is None:
            return None
        return (result.tool, result.confidence)

    def _queue_replan(self, run: AgentRun, pending: list,
                      step_texts: list[str] | None, clause: str,
                      exclude: set[str]) -> tuple | None:
        """Queue a revised step for ``clause``; (tool, conf) or None.

        The caller appends the failed step to ``run.steps`` FIRST.
        This inserts the failed step's clause into ``step_texts``
        (when known) at the failed step's index, so the alternative
        step receives the same clause, and pushes the alternative
        onto the front of ``pending``. The alternative goes through
        the normal loop on the next iteration, so the confirmation
        and PIN gates still apply to it.
        """
        alternative = self._replan_step(clause, exclude)
        if alternative is None:
            return None
        if step_texts is not None:
            step_texts.insert(len(run.steps), clause)
        pending.insert(0, alternative)
        return alternative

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
    def verify(self, tool_name: str, reply: str, before: dict,
               query: str = "") -> tuple[bool, str]:
        """Verify a step actually did what it claimed (2C.17 + 10.20).

        Default: a non-empty reply with no error phrase. A registered
        verifier (``verifiers[tool_name]``) gets ``(reply, before)``
        and returns ``(ok, detail)``; it may consult the store.
        Either way, the reply ALSO passes the self-verification in
        :func:`peter.verification.verify_result` against the step's
        own clause (``query``) — type/shape checks, plausibility
        checks, and any per-tool shape checker. A registered verifier
        passing does not exempt the reply from those checks: a
        verifier can confirm the state changed while the reply itself
        is still a parroted request or an empty value.
        """
        verifier = self.verifiers.get(tool_name)
        if verifier is not None:
            # A verifier is a callable returning (ok, detail).
            if callable(verifier):
                try:
                    ok, detail = verifier(reply, before)
                except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: verifiers are injected callables; ANY verifier failure means the step could not be checked, so it must not pass
                    return False, f"verifier error: {exc}"
                if not ok:
                    return False, str(detail)
            else:
                return False, "verifier is not callable"
        else:
            if not (reply or "").strip():
                return False, "no reply from tool"
            if _is_error_reply(reply):
                return False, "tool reported an error"
        from .verification import verify_result

        return verify_result(tool_name, reply, query)

    def _try_fallback(self, tool, query: str,
                      previous_replies: list[str] | None = None,
                      ) -> AgentStep | None:
        """Run the registered fallback tool for ``tool`` (10.17).

        Last-resort recovery, after retries (and the 10.1/10.4
        replanner) found nothing: the operator-configured fallback
        runs once with the same clause. Only a READ-ONLY fallback
        is ever run, and never the tool itself — a fallback must not
        change state, need a PIN, or loop back into another
        fallback, so recovery cannot smuggle a state change past
        the confirmation / PIN gates. Returns the verified fallback
        step, or None when no fallback applies or the fallback did
        not verify (the caller then clarifies honestly).
        """
        fallback_name = self.fallbacks.get(tool.name)
        if not fallback_name or fallback_name == tool.name:
            return None
        fallback = next(
            (t for t in self.tools if t.name == fallback_name), None
        )
        if fallback is None:
            return None
        if not fallback.read_only:
            return None
        # 10.19: a fallback is still a tool call — never run one
        # when the tool-call budget is already spent.
        if (self._budget_tracker is not None
                and self._budget_tracker.calls_exceeded()):
            return None
        step = self._run_step(fallback, query, previous_replies)
        verified, detail = self.verify(fallback.name, step.reply, {},
                                       query)
        if step.status == "done" and verified:
            step.verified = True
            step.detail = f"fallback for {tool.name}: {detail}"
            return step
        return None

    # -- execution ----------------------------------------------------
    def _run_step(self, tool, query: str,
                  previous_replies: list[str] | None = None,
                  delegate_say: bool = True) -> AgentStep:
        """Execute one step under the per-step timeout (G4).

        ``query`` is THIS step's clause text, never the full compound
        query (Phase 3, 3.8). ``previous_replies`` are the verified
        replies of the earlier steps in this run, exposed to the
        handler on its capturing context so a later step can build
        on an earlier result. ``delegate_say=False`` (10.15) captures
        replies without speaking them through the shared ctx — for
        parallel steps, whose shared ctx must not be spoken to from
        several threads at once.
        """
        capturing = _CapturingCtx(self.ctx, delegate_say=delegate_say)
        # 10.19: every tool invocation counts against the task's
        # tool-call budget (attempts and retries included).
        if self._budget_tracker is not None:
            self._budget_tracker.note_call()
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
            run.stage_history.append("PLAN")
            pending = list(steps)
        else:
            pending = list(run.pending)
            run.pending = []
            # The resumed pass starts clean: a terminal status is
            # set by the loop below (done / paused / cancelled / ...),
            # never inherited from the earlier part of the run.
            run.status = "done"
            run.stage_history.append("RESUME")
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
        #: Error-aware replanning state (10.1/10.4): tools already
        #: tried and failed per clause, and how many replans this
        #: run has used (capped at MAX_REPLANS_PER_RUN).
        replan_attempted: dict[str, set[str]] = {}
        replans_done = 0
        self._emit_progress({
            "event": "run_resumed" if run.steps else "run_started",
            "query": query, "total": total,
            "completed": len(run.steps),
        })
        try:
            while pending:
                tool, confidence = pending[0]
                step_no = len(run.steps) + 1
                # Recomputed per iteration: a replan inserts a step,
                # so the planned total grows by one (10.1/10.4).
                total = len(run.steps) + len(pending)
                # Live pending (10.7): the run always knows the steps
                # still to come, so a recorder called after any step
                # saves a resumable record — a crash at a step
                # boundary loses at most the in-flight step. A
                # returned run still only has pending steps when it
                # stopped at paused / cancelled / a proposal, as
                # documented on AgentRun.
                run.pending = list(pending)
                # This step's own clause text (3.8): the clause at
                # this step's index in the plan, or the full query
                # when no clause list is known. ``len(run.steps)``
                # is the index because every iteration appends
                # exactly one step (done, failed, or proposed).
                step_query = query
                if (step_texts is not None
                        and len(run.steps) < len(step_texts)):
                    step_query = step_texts[len(run.steps)]
                if _emergency.is_engaged():
                    run.status = "cancelled"
                    run.clarification = (
                        "Emergency stop is engaged — task halted."
                    )
                    run.pending = list(pending)
                    run.stage_history.append("REPORT")
                    break
                if self._cancelled:
                    run.status = "cancelled"
                    run.pending = list(pending)
                    run.stage_history.append("REPORT")
                    break
                if self._paused:
                    run.status = "paused"
                    run.pending = list(pending)
                    break
                if "VALIDATE" not in run.stage_history:
                    run.stage_history.append("VALIDATE")
                if "AUTHORIZE" not in run.stage_history:
                    run.stage_history.append("AUTHORIZE")
                # The cap counts plan positions, not executions: a
                # failed attempt that was replanned does not consume
                # the budget — the replan replaces it (10.1/10.4).
                # Without this, a run with replans would hit the cap
                # on its own recovery attempts. (A run without
                # replans is unchanged: a failed step ends the run
                # before this check can matter again.)
                completed = sum(
                    1 for s in run.steps if s.status != "failed"
                )
                if completed >= self.max_steps:
                    run.status = "budget_exceeded"
                    run.clarification = (
                        f"step budget exceeded: {completed} steps "
                        f"completed (max {self.max_steps})"
                    )
                    break
                # 10.19: per-task execution budget (wall clock, tool
                # calls, and a stricter step cap than the loop's own
                # when the caller set one). Checked before every
                # step, so a runaway task stops here, not after
                # another step runs.
                if self._budget_tracker is not None:
                    ok, reason = self._budget_tracker.check(completed)
                    if not ok:
                        run.status = "budget_exceeded"
                        run.clarification = reason
                        break
                # Live tool resolution (10.1): the planned tool may
                # have vanished since planning (context changed). A
                # stale object is never run; the step counts as
                # failed and is replanned like any other failed
                # step, or the run clarifies when no alternative
                # routes the clause.
                live = self._live_tool(tool)
                if live is None:
                    pending.pop(0)
                    attempted = replan_attempted.setdefault(step_query, set())
                    attempted.add(tool.name)
                    failed = AgentStep(
                        tool=tool.name, confidence=confidence,
                        status="failed",
                        detail="tool is no longer available",
                    )
                    run.steps.append(failed)
                    self._record_run(run)
                    alternative = None
                    if replans_done < MAX_REPLANS_PER_RUN:
                        alternative = self._queue_replan(
                            run, pending, step_texts, step_query, attempted
                        )
                    if alternative is not None:
                        replans_done += 1
                        total = len(run.steps) + len(pending)
                        failed.detail = (
                            "tool is no longer available; replanned to "
                            f"{alternative[0].name}"
                        )
                        # Record the revised plan at once (10.7): a
                        # crash before the next step must not lose
                        # the replan decision.
                        run.pending = list(pending)
                        self._record_run(run)
                        self._emit_progress({
                            "event": "step_completed", "step": step_no,
                            "total": total, "tool": tool.name,
                            "status": "failed", "verified": False,
                        })
                        continue
                    run.status = "needs_clarification"
                    run.clarification = (
                        f"The {tool.name} step is no longer available. "
                        "Could you say it another way?"
                    )
                    self._emit_progress({
                        "event": "step_completed", "step": step_no,
                        "total": total, "tool": tool.name,
                        "status": "failed", "verified": False,
                    })
                    break
                tool = live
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
                    self._record_run(run)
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
                        self._record_run(run)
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
                # Live pending (10.7): the record written after this
                # step must already exclude it, so a crash during the
                # NEXT step resumes from the step after this one.
                run.pending = list(pending)
                # 10.21: zero-trust enforcement — every tool call is
                # checked against the context's explicit permission
                # before it runs. This runs AFTER the confirmation
                # and PIN gates, never instead of them: a refused
                # call stops the run with "failed" and the reason.
                if self.zero_trust is not None:
                    allowed, zt_reason = self.zero_trust.check(
                        tool, {}, confirmed=self.auto_confirm)
                    if not allowed:
                        refused = AgentStep(
                            tool=tool.name, confidence=confidence,
                            status="failed",
                            detail=f"zero-trust refusal: {zt_reason}",
                        )
                        run.steps.append(refused)
                        self._record_run(run)
                        run.status = "failed"
                        run.clarification = (
                            "Refused by zero-trust policy: "
                            f"{zt_reason}"
                        )
                        self._emit_progress({
                            "event": "step_completed", "step": step_no,
                            "total": total, "tool": tool.name,
                            "status": "failed", "verified": False,
                        })
                        break
                step = self._run_step(tool, step_query, previous_replies)
                step.confidence = confidence
                # Verify, retry once on failure (2C.17), then clarify.
                verified, detail = self.verify(tool.name, step.reply, {},
                                               step_query)
                if step.status == "done" and verified:
                    step.verified = True
                    step.detail = detail
                    previous_replies.append(step.reply)
                elif step.status == "timeout":
                    step.detail = detail or step.detail
                    run.steps.append(step)
                    self._record_run(run)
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
                    # 10.17: retry with exponential backoff, up to
                    # ``max_retries`` attempts (default 1 — the
                    # long-standing single retry). The delay before
                    # retry N is ``retry_backoff_s * 2**(N-1)``. A
                    # retry that TIMES OUT stops the loop at once:
                    # its thread may still be running, so neither
                    # another retry nor a replan may follow it (the
                    # same fail-fast rule as a first-attempt timeout).
                    # ``retry`` ends as the last attempt, exactly as
                    # the old single-retry code left it, so the
                    # replan / clarify path below is unchanged.
                    retry = step
                    budget_hit = False
                    budget_reason = ""
                    for attempt in range(1, self.max_retries + 1):
                        # 10.19: no further call when the tool-call
                        # budget is spent — the run stops below with
                        # budget_exceeded instead of retrying.
                        if (self._budget_tracker is not None
                                and self._budget_tracker.calls_exceeded()):
                            budget_hit = True
                            budget_reason = (
                                "tool-call budget exceeded: "
                                f"{self._budget_tracker.calls} calls "
                                f"(max {self.budget.max_tool_calls})")
                            break
                        if self.retry_backoff_s > 0:
                            self._retry_sleep(
                                self.retry_backoff_s * (2 ** (attempt - 1)))
                        retry = self._run_step(tool, step_query,
                                               previous_replies)
                        retry.confidence = confidence
                        verified, detail = self.verify(
                            tool.name, retry.reply, {}, step_query)
                        if retry.status == "done" and verified:
                            break
                        if retry.status == "timeout":
                            break
                    if budget_hit:
                        retry.detail = detail or retry.detail
                        run.steps.append(retry)
                        self._record_run(run)
                        run.status = "budget_exceeded"
                        run.clarification = budget_reason
                        self._emit_progress({
                            "event": "step_completed", "step": step_no,
                            "total": total, "tool": tool.name,
                            "status": retry.status,
                            "verified": retry.verified,
                        })
                        break
                    if retry.status == "timeout":
                        retry.detail = detail or retry.detail
                        run.steps.append(retry)
                        self._record_run(run)
                        run.status = "failed"
                        run.clarification = (
                            f"The {tool.name} step timed out. "
                            "Please try again."
                        )
                        self._emit_progress({
                            "event": "step_completed", "step": step_no,
                            "total": total, "tool": tool.name,
                            "status": retry.status,
                            "verified": retry.verified,
                        })
                        break
                    if retry.status == "done" and verified:
                        retry.verified = True
                        retry.detail = detail
                        previous_replies.append(retry.reply)
                        run.steps.append(retry)
                        self._record_run(run)
                        self._emit_progress({
                            "event": "step_completed", "step": step_no,
                            "total": total, "tool": tool.name,
                            "status": retry.status,
                            "verified": retry.verified,
                        })
                        continue
                    retry.detail = detail or retry.detail
                    run.steps.append(retry)
                    self._record_run(run)
                    # Error-aware replanning (10.1/10.4): the step
                    # failed twice; try a DIFFERENT tool for the
                    # same clause instead of giving up. Bounded:
                    # at most MAX_REPLANS_PER_RUN per run, and a
                    # tool already tried for this clause is never
                    # tried again. The alternative goes through the
                    # normal loop on the next iteration, so the
                    # confirmation and PIN gates still apply to it.
                    # A timed-out step never reaches here (it stops
                    # the run above): its thread may still be
                    # running, so an alternative could
                    # double-execute a side effect.
                    attempted = replan_attempted.setdefault(step_query, set())
                    attempted.add(tool.name)
                    alternative = None
                    if replans_done < MAX_REPLANS_PER_RUN:
                        alternative = self._queue_replan(
                            run, pending, step_texts, step_query, attempted
                        )
                    if alternative is not None:
                        replans_done += 1
                        total = len(run.steps) + len(pending)
                        retry.detail = (
                            f"{retry.detail}; replanned to "
                            f"{alternative[0].name}"
                        )
                        # Record the revised plan at once (10.7): a
                        # crash before the next step must not lose
                        # the replan decision.
                        run.pending = list(pending)
                        self._record_run(run)
                        self._emit_progress({
                            "event": "step_completed", "step": step_no,
                            "total": total, "tool": tool.name,
                            "status": retry.status,
                            "verified": retry.verified,
                        })
                        continue
                    # 10.17: last resort — an operator-configured
                    # read-only fallback for this tool (``fallbacks``).
                    # Only reached when retries AND the replanner
                    # found nothing; a fallback that verifies
                    # replaces the failed step.
                    fallback_step = self._try_fallback(
                        tool, step_query, previous_replies)
                    if fallback_step is not None:
                        fallback_step.confidence = confidence
                        previous_replies.append(fallback_step.reply)
                        run.steps.append(fallback_step)
                        self._record_run(run)
                        self._emit_progress({
                            "event": "step_completed", "step": step_no,
                            "total": total, "tool": fallback_step.tool,
                            "status": fallback_step.status,
                            "verified": fallback_step.verified,
                        })
                        continue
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
                self._record_run(run)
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
            # Final pending (10.7): the loop's local ``pending`` is
            # the truth at exit — the iteration-top value still
            # holds the step that just ran (or was refused), so
            # refresh it here. A finished run records pending == [].
            run.pending = list(pending)
            # Final record: a paused/cancelled run's pending steps
            # are on the record, so the run is resumable (10.7).
            self._record_run(run)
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

    def resume_checkpoint(self, task_id: str) -> AgentRun | None:
        """Resume a checkpointed run after an interruption (10.18).

        Rebuilds the run from the last checkpoint for ``task_id``
        (see :class:`peter.checkpoints.CheckpointStore`) and
        continues its pending steps. Returns None when there is no
        checkpoint (or no store). A run with nothing pending is
        returned as-is, and a run that stopped at a confirmation or
        PIN gate is NEVER resumed past the gate — it is returned
        as-is, so resuming cannot skip a permission the user has
        not given. A pending tool that no longer resolves is
        recorded as a failed step, never silently dropped.
        """
        if self.checkpoint_store is None:
            return None
        checkpoint = self.checkpoint_store.load(task_id)
        if checkpoint is None:
            return None

        def _resolve(name: str):
            tool = next(
                (t for t in self.tools if t.name == name), None)
            if tool is None:
                tool = _INTERNAL_TOOLS.get(name)
            if tool is None:
                from .tools.registry import get_tool

                tool = get_tool(name)
            return tool

        run = checkpoint.to_run(_resolve)
        if not run.pending:
            return run
        if run.status not in ("paused", "cancelled"):
            # Includes "awaiting_confirmation" / "awaiting_pin":
            # the gate must be satisfied by the user first.
            return run
        run.status = "paused"
        # Keep recording to the same checkpoint while resuming (so
        # it ends "done" instead of staying "paused"), chained with
        # any recorder the caller already set.
        previous_recorder = self.run_recorder
        self.run_recorder = self.checkpoint_store.recorder(
            task_id, previous_recorder)
        try:
            return self.resume_run(run)
        finally:
            self.run_recorder = previous_recorder

    def run(self, query: str) -> AgentRun:
        """Plan and execute ``query``; returns the run record."""
        started = time.monotonic()
        self._cancelled = False
        # A fresh run starts unpaused: a pause requested before the
        # run (or left over from an earlier one) does not apply.
        self._paused = False
        # 10.19: a fresh run gets a fresh budget tracker. A resume
        # (resume_run / confirm_and_run) does NOT reset it — the
        # run's wall clock and call count are cumulative.
        self._budget_tracker = BudgetTracker(self.budget)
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

    def run_parallel(self, query: str,
                     max_workers: int | None = None) -> AgentRun:
        """Plan and execute independent steps concurrently (10.15).

        The plan's steps run in one bounded batch
        (:class:`peter.parallel.ParallelExecutor`) when — and only
        when — every step is read-only. Anything else falls back to
        the sequential :meth:`run`: a ``write`` / ``execute`` /
        ``sensitive`` step changes shared state or needs the user's
        confirmation, so it is never parallelised, and neither is a
        plan with a stale tool or no plan at all.

        Parallel steps run with empty ``previous_replies`` (no
        chaining: a step cannot build on a sibling's result that
        has not finished yet) and with ``delegate_say=False`` (their
        replies are captured per step and replayed in plan order
        from the run record, never spoken from several threads at
        once). Each step gets one attempt in the batch; a step that
        fails verification is retried SEQUENTIALLY with this loop's
        retry policy (``max_retries`` + backoff), and the run
        clarifies if that also fails. A failure in one step never
        corrupts the others: every step's outcome is recorded in
        plan order, and a failed step's siblings keep their
        verified results.
        """
        from .parallel import (
            DEFAULT_MAX_WORKERS,
            ParallelExecutor,
            steps_are_independent,
        )

        started = time.monotonic()
        self._cancelled = False
        self._paused = False
        # 10.19: a fresh run gets a fresh budget tracker.
        self._budget_tracker = BudgetTracker(self.budget)
        if not (query or "").strip():
            return AgentRun(query=query, status="no_tool",
                            clarification="Nothing to do.")
        steps, _clarification = self.plan(query)
        if not steps:
            return self.run(query)
        independent, _reason = steps_are_independent(steps)
        if not independent:
            return self.run(query)
        if any(self._live_tool(tool) is None for tool, _ in steps):
            return self.run(query)
        # 10.19: the batch is one indivisible unit — when the planned
        # steps alone would spend the remaining call budget, run
        # sequentially instead (where the budget is enforced per step).
        remaining = self._budget_tracker.calls_remaining()
        if remaining is not None and len(steps) > remaining:
            return self.run(query)
        # 10.21: a refused step means the plan itself is not
        # permitted in this context — run sequentially instead, where
        # the gate is enforced per step and the run stops at the
        # refusal with a clear record.
        if self.zero_trust is not None:
            for tool, _confidence in steps:
                allowed, _reason = self.zero_trust.check(
                    tool, {}, confirmed=self.auto_confirm)
                if not allowed:
                    return self.run(query)
        step_texts = _clauses_for(query, len(steps))
        total = len(steps)
        run = AgentRun(query=query, status="done")
        self._emit_progress({"event": "run_started", "query": query,
                             "total": total, "completed": 0})
        executor = ParallelExecutor(
            max_workers=max_workers or DEFAULT_MAX_WORKERS,
            timeout_s=self.step_timeout_s)

        def _call(index: int, tool, step_query: str):
            self._emit_progress({"event": "step_started", "step": index + 1,
                                 "total": total, "tool": tool.name,
                                 "status": "started"})
            return self._run_step(tool, step_query, [],
                                  delegate_say=False)

        outcomes = executor.run_all([
            (lambda i=i, t=t: _call(
                i, t, (step_texts[i] if step_texts is not None
                       and i < len(step_texts) else query)))
            for i, (t, _c) in enumerate(steps)
        ])
        failed: list[tuple[int, AgentStep]] = []
        timed_out: AgentStep | None = None
        for index, ((tool, confidence), outcome) in enumerate(
                zip(steps, outcomes)):
            if outcome.ok and isinstance(outcome.value, AgentStep):
                step = outcome.value
            else:
                # The batch itself timed out on this call (its thread
                # may still be running): record it as a timeout, not
                # a plain failure, so the fail-fast rule below applies.
                step = AgentStep(
                    tool=tool.name, confidence=confidence,
                    status=("timeout" if outcome.error == "timeout"
                            else "failed"),
                    detail=(outcome.error or "parallel step failed"),
                )
            step.confidence = confidence
            if step.status == "timeout":
                # Fail-fast (G4), like the sequential loop: a hung
                # step is never retried, replanned or fallbacked.
                if timed_out is None:
                    timed_out = step
                run.steps.append(step)
                self._emit_progress({
                    "event": "step_completed", "step": index + 1,
                    "total": total, "tool": tool.name,
                    "status": step.status, "verified": False,
                })
                continue
            step_query = (step_texts[index]
                          if step_texts is not None
                          and index < len(step_texts) else query)
            verified, detail = self.verify(tool.name, step.reply, {},
                                           step_query)
            if step.status == "done" and verified:
                step.verified = True
                step.detail = detail
            else:
                step.detail = detail or step.detail
                failed.append((index, step))
            run.steps.append(step)
            self._emit_progress({
                "event": "step_completed", "step": index + 1,
                "total": total, "tool": tool.name,
                "status": step.status, "verified": step.verified,
            })
        if timed_out is not None:
            run.status = "failed"
            run.clarification = (
                f"The {timed_out.tool} step timed out. "
                "Please try again."
            )
        else:
            # Sequential retry for the steps the batch could not verify
            # (10.17 policy: ``max_retries`` attempts with backoff).
            # A retry that verifies replaces its step in plan order.
            for index, step in failed:
                if self._cancelled:
                    run.status = "cancelled"
                    break
                tool, confidence = steps[index]
                step_query = (step_texts[index]
                              if step_texts is not None
                              and index < len(step_texts) else query)
                recovered: AgentStep | None = None
                last = step
                budget_hit = False
                budget_reason = ""
                for attempt in range(1, self.max_retries + 1):
                    # 10.19: no further call when the tool-call
                    # budget is spent.
                    if (self._budget_tracker is not None
                            and self._budget_tracker.calls_exceeded()):
                        budget_hit = True
                        budget_reason = (
                            "tool-call budget exceeded: "
                            f"{self._budget_tracker.calls} calls "
                            f"(max {self.budget.max_tool_calls})")
                        break
                    if self.retry_backoff_s > 0:
                        self._retry_sleep(
                            self.retry_backoff_s * (2 ** (attempt - 1)))
                    attempt_step = self._run_step(tool, step_query, [])
                    attempt_step.confidence = confidence
                    ok, attempt_detail = self.verify(
                        tool.name, attempt_step.reply, {}, step_query)
                    if attempt_step.status == "done" and ok:
                        recovered = attempt_step
                        recovered.verified = True
                        recovered.detail = attempt_detail
                        break
                    last = attempt_step
                    last.detail = attempt_detail or attempt_step.detail
                if recovered is not None:
                    run.steps[index] = recovered
                elif budget_hit:
                    run.steps[index] = last
                    run.status = "budget_exceeded"
                    run.clarification = budget_reason
                    break
                else:
                    run.steps[index] = last
                    run.status = "needs_clarification"
                    run.clarification = (
                        f"The {tool.name} step did not work "
                        f"({last.detail}). Could you say it another way?"
                    )
                    break
        run.latency_ms = round((time.monotonic() - started) * 1000.0, 1)
        self._record_run(run)
        self._record_trace(run)
        self._emit_progress({"event": "run_finished", "total": total,
                             "completed": len(run.steps),
                             "status": run.status})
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
