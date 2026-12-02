"""Per-task execution budgets (PETER 5.0, 10.19).

Latency budgets (``peter/latency.py``) bound how fast ONE reply
must be; these bound how much work ONE TASK may do: how many
steps it may complete, how much wall-clock time it may take, and
how many tool calls it may make (retries included). A runaway
task — a plan that keeps replanning, a handler that keeps failing
and retrying, a chain that never finishes — is stopped at the
budget with status ``"budget_exceeded"`` and a reason naming the
dimension that ran out.

Budgets are configurable per loop (``AgentLoop(budget=...)``) and
per dimension (``ExecutionBudget(max_steps=..., max_wall_s=...,
max_tool_calls=...)``). A dimension set to ``None`` is an
EXPLICIT opt-out for that dimension, never a silent default; a
value that is zero or negative is rejected, never treated as
"unlimited". The default budget is always enforced unless the
caller explicitly passes a different one — there is no way to
silently disable budgets.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

#: Default step cap per task (the loop's step cap is 5 by design).
DEFAULT_MAX_STEPS = 5
#: Default wall-clock budget per task (seconds): generous — it only
#: catches runaway tasks, not slow ones.
DEFAULT_MAX_WALL_S = 300.0
#: Default tool-call budget per task (attempts, retries included):
#: 5 steps x (1 try + 1 retry) = 10, plus headroom for replans.
DEFAULT_MAX_TOOL_CALLS = 15


@dataclass(frozen=True)
class ExecutionBudget:
    """Per-task budgets.

    A dimension set to ``None`` disables that dimension explicitly
    (an explicit opt-out, documented at the call site). A value
    that is zero or negative is rejected — it is never silently
    read as "unlimited".
    """

    max_steps: int | None = DEFAULT_MAX_STEPS
    max_wall_s: float | None = DEFAULT_MAX_WALL_S
    max_tool_calls: int | None = DEFAULT_MAX_TOOL_CALLS

    def __post_init__(self) -> None:
        if self.max_steps is not None and self.max_steps < 1:
            raise ValueError("max_steps must be >= 1 or None")
        if self.max_wall_s is not None and self.max_wall_s <= 0:
            raise ValueError("max_wall_s must be > 0 or None")
        if self.max_tool_calls is not None and self.max_tool_calls < 1:
            raise ValueError("max_tool_calls must be >= 1 or None")

    def describe(self) -> str:
        """Human-readable summary of the active limits."""
        parts = []
        if self.max_steps is not None:
            parts.append(f"max_steps={self.max_steps}")
        if self.max_wall_s is not None:
            parts.append(f"max_wall_s={self.max_wall_s:g}s")
        if self.max_tool_calls is not None:
            parts.append(f"max_tool_calls={self.max_tool_calls}")
        return ", ".join(parts) or "no limits"


#: The budget every loop enforces unless the caller passes another.
DEFAULT_BUDGET = ExecutionBudget()


class BudgetTracker:
    """Live accounting for one task run against an ExecutionBudget.

    Created fresh per run (``AgentLoop.run`` / ``run_parallel``)
    and NOT reset by a resume — a resumed run's wall clock and
    call count are cumulative, so a runaway task cannot escape its
    budget by being paused and resumed.
    """

    def __init__(self, budget: ExecutionBudget | None = None):
        self.budget = budget if budget is not None else DEFAULT_BUDGET
        self.started_at = time.monotonic()
        self.calls = 0

    def elapsed_s(self) -> float:
        """Wall-clock seconds since this task started."""
        return time.monotonic() - self.started_at

    def note_call(self) -> None:
        """Record one tool invocation (attempts and retries count)."""
        self.calls += 1

    def calls_remaining(self) -> int | None:
        """Calls left before the cap, or None when uncapped."""
        if self.budget.max_tool_calls is None:
            return None
        return max(0, self.budget.max_tool_calls - self.calls)

    def calls_exceeded(self) -> bool:
        """True when no further tool call is affordable."""
        if self.budget.max_tool_calls is None:
            return False
        return self.calls >= self.budget.max_tool_calls

    def check(self, completed_steps: int) -> tuple[bool, str]:
        """(True, "") when the task is still within budget.

        ``completed_steps`` is the count of non-failed steps so far.
        The first exhausted dimension is named in the reason.
        """
        budget = self.budget
        if (budget.max_steps is not None
                and completed_steps >= budget.max_steps):
            return False, (
                f"step budget exceeded: {completed_steps} steps "
                f"completed (max {budget.max_steps})"
            )
        if (budget.max_wall_s is not None
                and self.elapsed_s() > budget.max_wall_s):
            return False, (
                f"wall-clock budget exceeded: {self.elapsed_s():.1f}s "
                f"elapsed (max {budget.max_wall_s:g}s)"
            )
        if self.calls_exceeded():
            return False, (
                f"tool-call budget exceeded: {self.calls} calls "
                f"(max {budget.max_tool_calls})"
            )
        return True, ""
