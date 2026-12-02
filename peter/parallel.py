"""Bounded parallel execution of independent agent steps (PETER 5.0, 10.15).

Two pieces:

- :class:`ParallelExecutor` — a small generic runner: zero-arg
  callables in, ordered outcomes out. Concurrency is bounded by
  ``max_workers`` and the whole batch by ``timeout_s``. A failure
  (exception or timeout) in one call is recorded on that call's
  outcome only — it never cancels or corrupts the others — and a
  call that exceeds the timeout is left to finish on its own (its
  thread cannot be killed), exactly like the agent loop's per-step
  timeout.
- :func:`steps_are_independent` — the independence rule for agent
  steps: a step may run concurrently only when its tool is
  read-only. A ``write`` / ``execute`` / ``sensitive`` step changes
  shared state or needs the user's confirmation, so it always runs
  sequentially through :meth:`peter.agent.AgentLoop.run`. Parallel
  steps also never chain: each runs with empty
  ``previous_replies``, because a step cannot build on a sibling's
  result that has not finished yet.
"""

from __future__ import annotations

import concurrent.futures
import time
from dataclasses import dataclass

#: Default cap on concurrent steps: voice-assistant steps are small
#: and mostly I/O-bound; four workers is enough to overlap them
#: without thread sprawl.
DEFAULT_MAX_WORKERS = 4
#: Default per-batch wall-clock budget (seconds).
DEFAULT_BATCH_TIMEOUT_S = 30.0


@dataclass
class ParallelOutcome:
    """One parallel call's outcome, in the input's order."""

    index: int
    ok: bool
    value: object = None
    error: str = ""
    latency_ms: float = 0.0


class ParallelExecutor:
    """Run zero-arg callables concurrently, bounded and ordered."""

    def __init__(self, max_workers: int = DEFAULT_MAX_WORKERS,
                 timeout_s: float = DEFAULT_BATCH_TIMEOUT_S):
        if max_workers < 1:
            raise ValueError("max_workers must be >= 1")
        if timeout_s <= 0:
            raise ValueError("timeout_s must be > 0")
        self.max_workers = max_workers
        self.timeout_s = timeout_s

    def run_all(self, calls) -> list[ParallelOutcome]:
        """Run ``calls`` concurrently; results in input order.

        An empty call list returns ``[]``. A call that raises is
        recorded with ``ok=False`` and its exception text; a call
        still running when ``timeout_s`` elapses is recorded as a
        timeout and its thread is left to finish on its own (never
        waited for — the pool is dropped, like the agent loop's
        per-step timeout).
        """
        calls = list(calls)
        if not calls:
            return []
        started = time.monotonic()
        outcomes: list[ParallelOutcome | None] = [None] * len(calls)
        pool = concurrent.futures.ThreadPoolExecutor(
            max_workers=min(self.max_workers, len(calls)))
        try:
            futures = {
                pool.submit(self._guarded, index, call): index
                for index, call in enumerate(calls)
            }
            done, _not_done = concurrent.futures.wait(
                futures, timeout=self.timeout_s)
            for future in done:
                outcome = future.result()
                outcomes[outcome.index] = outcome
            for future, index in futures.items():
                if outcomes[index] is None:
                    outcomes[index] = ParallelOutcome(
                        index=index, ok=False, error="timeout",
                        latency_ms=round(
                            (time.monotonic() - started) * 1000.0, 1))
        finally:
            # Never wait for a timed-out call: drop the pool (the
            # stray thread finishes on its own).
            pool.shutdown(wait=False, cancel_futures=True)
        return [o for o in outcomes if o is not None]

    @staticmethod
    def _guarded(index: int, call) -> ParallelOutcome:
        """Run one call; any failure is an outcome, never a crash."""
        started = time.monotonic()
        try:
            value = call()
        except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: calls are arbitrary; ANY call failure is recorded on that call's outcome, never fatal to the batch (rule 9)
            return ParallelOutcome(
                index=index, ok=False,
                error=f"{type(exc).__name__}: {exc}",
                latency_ms=round((time.monotonic() - started) * 1000.0, 1))
        return ParallelOutcome(
            index=index, ok=True, value=value,
            latency_ms=round((time.monotonic() - started) * 1000.0, 1))


def steps_are_independent(steps) -> tuple[bool, str]:
    """(True, "") when every planned step may run concurrently.

    ``steps`` is a plan: ``(tool, confidence)`` pairs. A step may
    run in parallel only when its tool is read-only — a ``write`` /
    ``execute`` / ``sensitive`` tool changes shared state or needs
    the user's confirmation, so the plan must run sequentially.
    An empty plan is independent (nothing to run).
    """
    for tool, _confidence in steps:
        if not tool.read_only:
            return False, (
                f"{tool.name} is not read-only "
                f"(permissions: {', '.join(tool.permissions)})"
            )
    return True, ""
