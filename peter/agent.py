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
- **PIN challenge (Phase 4.1, P2 item 43).** A ``sensitive`` tool
  additionally needs an active PIN session: the loop takes an
  optional :class:`peter.pin.PinSession` (Argon2id, 5-minute
  unlock, as built in ``peter/pin.py``) and refuses to execute a
  sensitive step while it is locked — the run stops with status
  ``awaiting_pin`` and the step never runs. The gate is active
  only when a session is supplied: when no PIN is configured the
  loop passes ``None`` and the nonce confirmation remains the
  gate, exactly as before (a check that is not set up does not
  block, mirroring the voiceprint gate in ``peter/skills.py``).
  The gate is checked at execution time, *after* confirmation —
  a nonce says the user heard the proposal, it is not a PIN.
- **Budget + cancellation (G4/G5).** At most ``MAX_STEPS`` steps;
  :meth:`cancel` stops the run before the next step, and a cancelled
  run reports the steps it already finished.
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
import re
import time
from dataclasses import dataclass, field

from .hinglish import normalize as _normalize_query
from .reference import RecentState, resolve as _resolve_reference
from .router import route as _route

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
    # | "awaiting_pin" | "budget_exceeded" | "cancelled" | "failed" | "no_tool"
    steps: list[AgentStep] = field(default_factory=list)
    clarification: str = ""
    proposal: dict | None = None
    latency_ms: float = 0.0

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


class AgentLoop:
    """Plan → act → observe → verify, over the tool registry."""

    def __init__(self, ctx=None, store=None, context=None,
                 tools=None, max_steps: int = MAX_STEPS,
                 step_timeout_s: float = DEFAULT_STEP_TIMEOUT_S,
                 tracer=None, confirm_manager=None,
                 verifiers: dict | None = None,
                 auto_confirm: bool = False,
                 pin_session=None):
        from .tools import all_tools as _all_tools

        self.ctx = ctx
        self.store = store
        self.context = context
        self.tools = list(tools) if tools is not None else _all_tools()
        self.max_steps = max_steps
        self.step_timeout_s = step_timeout_s
        self.tracer = tracer
        self.confirm_manager = confirm_manager
        # P2 item 43: the Argon2id PIN session (``peter.pin``), or
        # None when no PIN is configured — the gate is then inactive
        # and the nonce confirmation remains the only gate. A
        # supplied session must be unlocked for a ``sensitive`` tool
        # to execute; a locked or expired session stops the run with
        # ``awaiting_pin`` instead of running the step.
        self.pin_session = pin_session
        if verifiers is None:
            # Phase 3 (3B.12): computer tools verify against real
            # state by default (file exists, window open, ...). A
            # failed import leaves the loop with no verifiers rather
            # than breaking it.
            try:
                from .computer.verify import computer_verifiers

                verifiers = computer_verifiers()
            except Exception:  # noqa: BLE001 — verifiers are optional
                verifiers = {}
        self.verifiers = dict(verifiers or {})
        self.auto_confirm = auto_confirm
        self._cancelled = False

    # -- control ------------------------------------------------------
    def cancel(self) -> None:
        """Cancel the running task (G5); the run stops before the next step."""
        self._cancelled = True

    @property
    def cancelled(self) -> bool:
        return self._cancelled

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
        clauses = _split_compound(normalized)
        steps: list[tuple] = []
        for clause in clauses:
            result = _route(clause, tools=self.tools)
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
                except Exception as exc:  # noqa: BLE001 — a broken
                    # verifier must not pass a step it could not check.
                    return False, f"verifier error: {exc}"
            return False, "verifier is not callable"
        if not (reply or "").strip():
            return False, "no reply from tool"
        if _is_error_reply(reply):
            return False, "tool reported an error"
        return True, "reply produced, no error reported"

    # -- execution ----------------------------------------------------
    def _run_step(self, tool, query: str) -> AgentStep:
        """Execute one step under the per-step timeout (G4)."""
        capturing = _CapturingCtx(self.ctx)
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
        except Exception as exc:  # noqa: BLE001 — handler errors are
            # step failures, not run crashes (rule 9).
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

    def _execute_plan(self, query: str, steps: list[tuple]) -> AgentRun:
        """Run planned steps; returns the run (never raises)."""
        started = time.monotonic()
        run = AgentRun(query=query, status="done")
        for tool, confidence in steps:
            if self._cancelled:
                run.status = "cancelled"
                break
            if len(run.steps) >= self.max_steps:
                run.status = "budget_exceeded"
                break
            # A2.4: write/sensitive tools need confirmation first.
            if not tool.read_only and not self.auto_confirm:
                run.status = "awaiting_confirmation"
                run.proposal = {
                    "tool": tool.name,
                    "query": query,
                    "note": (
                        f"Run {tool.name}? ({tool.description})"
                    ),
                }
                run.steps.append(AgentStep(
                    tool=tool.name, confidence=confidence,
                    status="proposed",
                    detail="needs user confirmation",
                ))
                break
            # P2 item 43: a sensitive tool needs an active PIN
            # session at execution time — after confirmation, not
            # instead of it. A nonce says the user heard the
            # proposal; it is not a PIN, and ``auto_confirm`` does
            # not bypass this gate. The step never runs while the
            # session is locked or expired; the caller asks the user
            # for the PIN and re-runs from a fresh proposal.
            if ("sensitive" in tool.permissions
                    and self.pin_session is not None
                    and not self.pin_session.is_unlocked()):
                run.status = "awaiting_pin"
                run.clarification = (
                    "This needs your PIN first. Unlock with your "
                    "PIN, then try again."
                )
                run.proposal = {
                    "tool": tool.name,
                    "query": query,
                    "note": (
                        f"Run {tool.name}? ({tool.description})"
                    ),
                }
                run.steps.append(AgentStep(
                    tool=tool.name, confidence=confidence,
                    status="proposed",
                    detail="needs PIN unlock",
                ))
                break
            step = self._run_step(tool, query)
            step.confidence = confidence
            # Verify, retry once on failure (2C.17), then clarify.
            verified, detail = self.verify(tool.name, step.reply, {})
            if step.status == "done" and verified:
                step.verified = True
                step.detail = detail
            elif step.status == "timeout":
                step.detail = detail or step.detail
                run.steps.append(step)
                run.status = "failed"
                run.clarification = (
                    f"The {tool.name} step timed out. "
                    "Please try again."
                )
                break
            else:
                retry = self._run_step(tool, query)
                retry.confidence = confidence
                verified, detail = self.verify(tool.name, retry.reply, {})
                if retry.status == "done" and verified:
                    retry.verified = True
                    retry.detail = detail
                    run.steps.append(retry)
                    continue
                retry.detail = detail or retry.detail
                run.steps.append(retry)
                run.status = "needs_clarification"
                run.clarification = (
                    f"The {tool.name} step did not work "
                    f"({retry.detail}). Could you say it another way?"
                )
                break
            run.steps.append(step)
        run.latency_ms = round((time.monotonic() - started) * 1000.0, 1)
        return run

    def run(self, query: str) -> AgentRun:
        """Plan and execute ``query``; returns the run record."""
        started = time.monotonic()
        self._cancelled = False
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
        confirmation satisfied. A ``sensitive`` tool may still stop
        at ``awaiting_pin`` here when the PIN session is locked or
        expired (P2 item 43) — confirmation is not a PIN.
        """
        if run.status != "awaiting_confirmation" or not run.proposal:
            return run
        from .tools.registry import get_tool

        tool = get_tool(run.proposal["tool"])
        if tool is None:
            run.status = "failed"
            run.clarification = "That tool no longer exists."
            return run
        self.auto_confirm = True
        try:
            confirmed = self._execute_plan(
                run.proposal["query"], [(tool, 1.0)]
            )
        finally:
            self.auto_confirm = False
        # Keep the proposal step out; the confirmed steps replace it.
        run.steps = [
            s for s in run.steps if s.status != "proposed"
        ] + confirmed.steps
        run.status = confirmed.status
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
        except Exception:
            # Tracing must never break a run.
            pass
