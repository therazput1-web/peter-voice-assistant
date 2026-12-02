"""Resumable long-running tasks (PETER 5.0, Section 10, item 10.7).

Crash recovery and ``run-supervised`` existed, but long-running
recovery was never tested and there was no resumable-task record:
a run that died mid-task lost its plan. This module is the minimal
record that closes the gap:

- :func:`save_run` writes an :class:`peter.agent.AgentRun` to a
  JSON file (query, completed steps with their verified replies,
  pending steps, status, proposal, clarification).
- :class:`StepRecorder` is the ``run_recorder`` callable for
  :class:`peter.agent.AgentLoop`: the loop calls it after every
  step and at the end of the run, so the record on disk is never
  more than one step stale. A crash at any step boundary leaves a
  resumable record; only the in-flight step is lost (it never
  verified, so nothing downstream was built on it).
- :func:`restore_run` rebuilds the run in a fresh loop, resolving
  pending tool names against that loop's tools (plus the internal
  plan steps and the registry). A tool that no longer exists fails
  the restore honestly — the run reports which tool is missing
  instead of running a different one.
- :func:`resume_saved` restores and resumes a paused record with
  :meth:`peter.agent.AgentLoop.resume_run`. A record that stopped
  at ``awaiting_confirmation`` / ``awaiting_pin`` is restored as-is
  for the caller to confirm / unlock (never auto-resumed past a
  gate), and a ``cancelled`` record stays cancelled.

Honest limits, not hidden:

- The record is written at step boundaries, not mid-step. A crash
  DURING a step loses that step's work — the step is re-run from
  scratch on resume. A step with a real-world side effect that ran
  twice (once before the crash, once after resume) is the caller's
  problem: the loop cannot know whether the crashed attempt took
  effect. Write/sensitive steps are therefore still gated on
  resume exactly as they are on a first run.
- The record is a plain JSON file (0600 when created by
  :func:`save_run` — it can contain the user's query text). It is
  not encrypted: a caller that needs that should store it under
  the encrypted-backup path, not here.
- "Kill mid-task" is tested for real in
  ``tests/test_s10_long_running_recovery.py``: a child process
  crashes (``os._exit``) during step 2, and the parent resumes the
  saved record in a fresh loop to completion.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from .agent import AgentRun, AgentStep

#: Record format version. A record with any other version is
#: refused, not guessed at.
RECORD_VERSION = 1


def _step_to_dict(step: AgentStep) -> dict:
    return {
        "tool": step.tool,
        "confidence": step.confidence,
        "status": step.status,
        "reply": step.reply,
        "verified": step.verified,
        "detail": step.detail,
        "latency_ms": step.latency_ms,
    }


def _step_from_dict(data: dict) -> AgentStep:
    return AgentStep(
        tool=str(data.get("tool", "")),
        confidence=float(data.get("confidence", 0.0)),
        status=str(data.get("status", "failed")),
        reply=str(data.get("reply", "")),
        verified=bool(data.get("verified", False)),
        detail=str(data.get("detail", "")),
        latency_ms=float(data.get("latency_ms", 0.0)),
    )


def run_to_record(run: AgentRun) -> dict:
    """The JSON-serialisable record for ``run``."""
    return {
        "record_version": RECORD_VERSION,
        "query": run.query,
        "status": run.status,
        "clarification": run.clarification,
        "proposal": run.proposal,
        "latency_ms": run.latency_ms,
        "steps": [_step_to_dict(step) for step in run.steps],
        "pending": [
            [tool.name, confidence] for tool, confidence in run.pending
        ],
        "saved_at": datetime.now(timezone.utc).isoformat(),
    }


def save_run(run: AgentRun, path: str | Path) -> Path:
    """Write ``run``'s record to ``path`` (atomic, 0600).

    The write goes to a temp file in the same directory and is
    renamed over the target, so a crash mid-write never leaves a
    half-written record behind.
    """
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(run_to_record(run), ensure_ascii=False, indent=2)
    fd, tmp = tempfile.mkstemp(
        prefix=target.name + ".", dir=str(target.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return target


def load_record(path: str | Path) -> dict:
    """Read and validate a record file.

    Raises ValueError on a missing file, bad JSON, a wrong record
    version, or a missing query — a corrupt record is refused, not
    guessed at.
    """
    try:
        with open(path, encoding="utf-8") as f:
            record = json.load(f)
    except FileNotFoundError:
        raise ValueError(f"no resumable record at {path}") from None
    except json.JSONDecodeError as exc:
        raise ValueError(f"corrupt resumable record at {path}: {exc}") from exc
    if not isinstance(record, dict):
        raise ValueError(f"corrupt resumable record at {path}: not an object")
    if record.get("record_version") != RECORD_VERSION:
        raise ValueError(
            f"unsupported resumable record version: "
            f"{record.get('record_version')!r} (expected {RECORD_VERSION})"
        )
    if not isinstance(record.get("query"), str):
        raise ValueError(f"corrupt resumable record at {path}: no query")
    return record


def _resolve_tool(name: str, loop):
    """The tool named ``name`` in ``loop``'s tools, or None.

    The loop's own tools first (a test or specialised agent may
    substitute handlers), then the internal plan steps, then the
    global registry.
    """
    tool = next((t for t in loop.tools if t.name == name), None)
    if tool is not None:
        return tool
    from .agent import _INTERNAL_TOOLS

    tool = _INTERNAL_TOOLS.get(name)
    if tool is not None:
        return tool
    from .tools.registry import get_tool

    return get_tool(name)


def restore_run(record: dict, loop) -> AgentRun:
    """Rebuild the run in ``record`` for ``loop`` (no execution).

    Pending steps resolve by name; a name that no longer resolves
    fails the restore honestly (status ``failed``, clarification
    naming the missing tools) instead of running a different tool.
    A record with pending steps and status ``done`` is a mid-run
    crash record — it becomes ``paused`` so
    :meth:`peter.agent.AgentLoop.resume_run` can continue it.
    Records at a gate (``awaiting_confirmation`` / ``awaiting_pin``)
    or ``cancelled`` keep their status: they are never auto-resumed
    past a gate or a cancellation.
    """
    steps = [_step_from_dict(item) for item in record.get("steps", [])]
    pending: list = []
    missing: list[str] = []
    for item in record.get("pending", []):
        name, confidence = item[0], item[1]
        tool = _resolve_tool(str(name), loop)
        if tool is None:
            missing.append(str(name))
        else:
            pending.append((tool, float(confidence)))
    run = AgentRun(
        query=record["query"],
        status=str(record.get("status", "done")),
        steps=steps,
        clarification=str(record.get("clarification", "")),
        proposal=record.get("proposal"),
        latency_ms=float(record.get("latency_ms", 0.0)),
        pending=pending,
    )
    if missing:
        run.status = "failed"
        run.clarification = (
            "Cannot resume: the following tools no longer exist: "
            + ", ".join(missing)
            + ". The completed steps above are preserved."
        )
        return run
    if pending and run.status == "done":
        # A crash record: the run was mid-plan when it died.
        run.status = "paused"
    return run


def resume_saved(path: str | Path, loop) -> AgentRun:
    """Restore the record at ``path`` and resume it in ``loop``.

    A paused record continues via ``resume_run``; a record at a
    confirmation / PIN gate or a cancelled / failed record is
    returned as restored, for the caller to confirm, unlock, or
    report — never auto-resumed past a gate.
    """
    run = restore_run(load_record(path), loop)
    if run.status == "paused" and run.pending:
        return loop.resume_run(run)
    return run


class StepRecorder:
    """A ``run_recorder`` for :class:`peter.agent.AgentLoop`.

    ``StepRecorder(path)`` passed to the loop writes the run's
    record after every step and at the end of the run, so a crash
    at any step boundary leaves a resumable record on disk.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)

    def __call__(self, run: AgentRun) -> None:
        save_run(run, self.path)
