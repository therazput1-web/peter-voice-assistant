"""Durable scheduler (Phase 1, S5.9 / 2D.23).

The old scheduler is an in-memory thread: reminders created while
Peter runs are lost on restart. Durable jobs live in ``peter.db``
(``jobs`` table) and survive restarts — the assistant's scheduler
thread fires them on the next run, and a job is only marked done
after its handler runs.

Payloads are plain dicts; the ``"text"`` payload is spoken as a
reminder. ``run_due`` marks a job ``done`` on success and ``failed``
(with the error) on exception, so a bad job never blocks the rest.
"""

from __future__ import annotations

import json
from typing import Callable

from .store import PeterStore


class DurableScheduler:
    """Jobs persisted in the store; safe to use across restarts."""

    def __init__(self, store: PeterStore):
        self.store = store

    def schedule(self, name: str, run_at: str, payload: dict | None = None) -> int:
        """Persist a job for ``run_at`` ("YYYY-MM-DD HH:MM:SS")."""
        return self.store.add_job(name, run_at, payload)

    def due(self, now: str | None = None) -> list[dict]:
        return self.store.due_jobs(now)

    def run_due(self, now: str | None = None,
                handler: Callable[[dict], None] | None = None) -> list[dict]:
        """Run every due job through ``handler`` (default: no-op).

        Returns the jobs that ran, each with its outcome in ``"outcome"``.
        """
        ran = []
        for job in self.due(now):
            payload = json.loads(job.get("payload") or "{}")
            try:
                if handler is not None:
                    handler(payload)
                self.store.mark_job(job["id"], "done")
                ran.append({**job, "outcome": "done"})
            except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: job handlers are arbitrary callables; a bad job must not block the rest
                self.store.mark_job(job["id"], "failed", str(exc))
                ran.append({**job, "outcome": "failed", "error": str(exc)})
        return ran
