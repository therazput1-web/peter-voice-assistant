"""Task checkpoints: resume a multi-step task after an interruption
(PETER 5.0, 10.18).

A checkpoint is the whole state of an :class:`peter.agent.AgentRun`
at a step boundary — the completed steps, the steps still pending,
and the run's status — stored as one JSON file per task under
``~/.peter/checkpoints/<task_id>.json`` (``PETER_CHECKPOINTS_DIR``
overrides the directory). Writes are atomic (temp file + rename),
so a crash mid-write never leaves a half-written checkpoint.

The intended wiring uses the loop's existing ``run_recorder`` hook
(10.7): :meth:`CheckpointStore.recorder` returns a callable that
saves the run after every step, so a crash at any step boundary
leaves a resumable record. :meth:`peter.agent.AgentLoop.resume_checkpoint`
rebuilds the run from the last checkpoint and continues its pending
steps. A run that stopped at a confirmation or PIN gate is NEVER
resumed past the gate — it is returned as-is, so resuming cannot
skip a permission the user has not given.
"""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

log = logging.getLogger("peter.checkpoints")

DEFAULT_CHECKPOINTS_DIR = os.path.join(
    os.path.expanduser("~"), ".peter", "checkpoints")

#: Task ids are file names: start alnum, then alnum / _ / -, max 64.
_TASK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


def checkpoints_dir(path: str | Path | None = None) -> Path:
    if path is not None:
        return Path(path)
    return Path(os.environ.get("PETER_CHECKPOINTS_DIR", "")
                or DEFAULT_CHECKPOINTS_DIR)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class Checkpoint:
    """One task's progress at a step boundary."""

    task_id: str
    query: str
    status: str
    completed: list[dict] = field(default_factory=list)
    pending: list[dict] = field(default_factory=list)
    clarification: str = ""
    proposal: dict | None = None
    latency_ms: float = 0.0
    created_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Checkpoint:
        return cls(
            task_id=str(data["task_id"]),
            query=str(data.get("query", "")),
            status=str(data.get("status", "")),
            completed=list(data.get("completed") or []),
            pending=list(data.get("pending") or []),
            clarification=str(data.get("clarification", "")),
            proposal=data.get("proposal"),
            latency_ms=float(data.get("latency_ms", 0.0) or 0.0),
            created_at=str(data.get("created_at", "")),
            updated_at=str(data.get("updated_at", "")),
        )

    @classmethod
    def from_run(cls, task_id: str, run) -> Checkpoint:
        """Build a checkpoint from an :class:`AgentRun` (10.7 hook)."""
        return cls(
            task_id=task_id,
            query=run.query,
            status=run.status,
            completed=[
                {"tool": s.tool, "confidence": s.confidence,
                 "status": s.status, "reply": s.reply,
                 "verified": s.verified, "detail": s.detail,
                 "latency_ms": s.latency_ms}
                for s in run.steps
            ],
            pending=[
                {"tool": tool.name, "confidence": confidence}
                for tool, confidence in run.pending
            ],
            clarification=run.clarification or "",
            proposal=run.proposal,
            latency_ms=run.latency_ms,
            updated_at=_now_iso(),
        )

    def to_run(self, resolve) -> Any:
        """Rebuild the :class:`AgentRun` this checkpoint records.

        ``resolve`` maps a pending tool NAME to its tool object (or
        None). A pending tool that no longer resolves is recorded
        as a failed step with the reason — it is never silently
        dropped, and never executed.
        """
        from .agent import AgentRun, AgentStep

        run = AgentRun(query=self.query, status=self.status,
                       clarification=self.clarification,
                       proposal=self.proposal,
                       latency_ms=self.latency_ms)
        for step in self.completed:
            run.steps.append(AgentStep(
                tool=str(step.get("tool", "")),
                confidence=float(step.get("confidence", 0.0) or 0.0),
                status=str(step.get("status", "")),
                reply=str(step.get("reply", "")),
                verified=bool(step.get("verified", False)),
                detail=str(step.get("detail", "")),
                latency_ms=float(step.get("latency_ms", 0.0) or 0.0),
            ))
        for item in self.pending:
            tool = resolve(str(item.get("tool", "")))
            confidence = float(item.get("confidence", 0.0) or 0.0)
            if tool is None:
                run.steps.append(AgentStep(
                    tool=str(item.get("tool", "")),
                    confidence=confidence, status="failed",
                    detail="tool is no longer available",
                ))
            else:
                run.pending.append((tool, confidence))
        return run


class CheckpointStore:
    """Atomic per-task checkpoint files."""

    def __init__(self, directory: str | Path | None = None):
        self.directory = checkpoints_dir(directory)

    def _path(self, task_id: str) -> Path:
        if not _TASK_ID_RE.match(task_id or ""):
            raise ValueError(f"invalid task id {task_id!r}")
        return self.directory / f"{task_id}.json"

    def save(self, checkpoint: Checkpoint) -> Path:
        """Atomically save ``checkpoint`` (temp file + rename)."""
        if not checkpoint.created_at:
            checkpoint.created_at = checkpoint.updated_at or _now_iso()
        checkpoint.updated_at = _now_iso()
        path = self._path(checkpoint.task_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(checkpoint.to_dict(), indent=2) + "\n",
                       encoding="utf-8")
        os.replace(tmp, path)
        return path

    def load(self, task_id: str) -> Checkpoint | None:
        """The checkpoint for ``task_id``, or None when missing/corrupt.

        A corrupt file is never raised to the caller — a checkpoint
        that cannot be read is treated as no checkpoint, and the
        corruption is logged so it can be investigated.
        """
        try:
            path = self._path(task_id)
        except ValueError:
            return None
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            log.warning("checkpoint %s is unreadable; ignoring", task_id)
            return None
        if not isinstance(data, dict) or "task_id" not in data:
            log.warning("checkpoint %s is malformed; ignoring", task_id)
            return None
        try:
            return Checkpoint.from_dict(data)
        except (KeyError, TypeError, ValueError):
            log.warning("checkpoint %s is malformed; ignoring", task_id)
            return None

    def delete(self, task_id: str) -> bool:
        """Delete a checkpoint; True when one existed."""
        try:
            path = self._path(task_id)
        except ValueError:
            return False
        if not path.is_file():
            return False
        path.unlink()
        return True

    def list_tasks(self) -> list[str]:
        """Task ids with a checkpoint file, sorted."""
        if not self.directory.is_dir():
            return []
        return sorted(p.stem for p in self.directory.glob("*.json"))

    def recorder(self, task_id: str, next_recorder=None):
        """A ``run_recorder`` callable saving after every step (10.7).

        The returned callable takes an :class:`AgentRun` and saves
        it as the checkpoint for ``task_id``; when ``next_recorder``
        is given, it is also called (so a checkpoint store chains
        with an existing recorder instead of replacing it). A save
        failure never breaks a run — it is logged and ignored.
        """
        def _record(run) -> None:
            try:
                self.save(Checkpoint.from_run(task_id, run))
            except Exception:
                log.warning("checkpoint save failed for %s", task_id,
                            exc_info=True)
            if next_recorder is not None:
                next_recorder(run)

        return _record
