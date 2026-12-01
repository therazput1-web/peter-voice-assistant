"""Task automation builder (PETER 4.0, Phase 3, item 3B.11).

Record a multi-step task — a sequence of tool calls, exactly as
the user demonstrated them — save it, and replay it later.

- :func:`record_task` validates every step (the tool must exist in
  ``peter.tools``) and saves the task to a JSON file
  (``~/.peter/automations.json``, overridable with
  ``PETER_AUTOMATIONS_FILE`` for tests). A task is data, not code:
  steps are ``{"tool": <name>, "query": <text>}`` pairs.
- :func:`replay_task` runs the steps through a caller-supplied
  ``runner`` — ``runner(tool_name, query) -> reply`` — so the
  module never executes tools itself and tests can inject a fake.
  Write steps need confirmation: ``confirm`` is ``True`` (confirm
  every write step), a callable ``confirm(step) -> bool`` (per-step
  confirmation), or ``None`` (write steps are skipped and reported
  as needing confirmation — never silently executed).
- Idempotency: replay is idempotent where the underlying tools are
  (re-running a file generation overwrites the same file; a focus
  is a no-op the second time). On top of that, a replay given a
  ``run_id`` records a receipt: replaying the same ``run_id`` again
  returns the cached receipt without re-running anything, so a
  retried replay can never double-execute.

Tasks are stored per-user, locally, in the profile area — never in
the repo.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time

#: Name rules: letters, digits, spaces, dashes, underscores.
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _-]{0,63}$")


def automations_file() -> str:
    """``~/.peter/automations.json`` (env override for tests)."""
    override = os.environ.get("PETER_AUTOMATIONS_FILE")
    if override:
        return os.path.expanduser(override)
    return os.path.join(os.path.expanduser("~"), ".peter",
                        "automations.json")


def _load_all(path: str | None = None) -> dict:
    path = path or automations_file()
    if not os.path.isfile(path):
        return {"tasks": {}, "receipts": {}}
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {"tasks": {}, "receipts": {}}
    if not isinstance(data, dict):
        return {"tasks": {}, "receipts": {}}
    data.setdefault("tasks", {})
    data.setdefault("receipts", {})
    return data


def _save_all(data: dict, path: str | None = None) -> None:
    path = path or automations_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, sort_keys=True)
    os.replace(tmp, path)


def _validate_steps(steps) -> list[dict] | str:
    """Validated step list, or an error string."""
    if not isinstance(steps, list) or not steps:
        return "a task needs at least one step"
    from peter.tools.registry import get_tool

    cleaned: list[dict] = []
    for step in steps:
        if not isinstance(step, dict):
            return "each step must be {\"tool\": ..., \"query\": ...}"
        tool = str(step.get("tool") or "").strip()
        query = str(step.get("query") or "").strip()
        if not tool or not query:
            return "each step needs a tool and a query"
        if get_tool(tool) is None:
            return f"unknown tool in step: {tool!r}"
        cleaned.append({"tool": tool, "query": query})
    return cleaned


def record_task(name: str, steps: list[dict],
                path: str | None = None) -> dict:
    """Save a task; returns ``{"ok": True, "name", "steps"}``."""
    name = (name or "").strip()
    if not _NAME_RE.match(name):
        return {"ok": False,
                "error": "task name must start with a letter or digit "
                         "and use only letters, digits, spaces, - and _"}
    validated = _validate_steps(steps)
    if isinstance(validated, str):
        return {"ok": False, "error": validated}
    data = _load_all(path)
    data["tasks"][name] = {
        "name": name,
        "steps": validated,
        "created": time.time(),
    }
    try:
        _save_all(data, path)
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "name": name, "steps": len(validated)}


def list_tasks(path: str | None = None) -> dict:
    """All saved tasks: ``{"ok": True, "tasks": [...]}``."""
    data = _load_all(path)
    tasks = [
        {"name": t["name"], "steps": len(t["steps"])}
        for t in sorted(data["tasks"].values(), key=lambda t: t["name"])
    ]
    return {"ok": True, "tasks": tasks}


def get_task(name: str, path: str | None = None) -> dict:
    """One saved task, or ``{"ok": False, "error": ...}``."""
    data = _load_all(path)
    task = data["tasks"].get((name or "").strip())
    if task is None:
        return {"ok": False, "error": f"no saved task named {name!r}"}
    return {"ok": True, "task": task}


def delete_task(name: str, path: str | None = None) -> dict:
    """Delete a saved task (and its replay receipts)."""
    name = (name or "").strip()
    data = _load_all(path)
    if name not in data["tasks"]:
        return {"ok": False, "error": f"no saved task named {name!r}"}
    del data["tasks"][name]
    data["receipts"] = {
        key: receipt for key, receipt in data["receipts"].items()
        if receipt.get("task") != name
    }
    try:
        _save_all(data, path)
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "name": name}


def _is_write_tool(tool_name: str) -> bool:
    from peter.tools.registry import get_tool

    tool = get_tool(tool_name)
    return tool is not None and not tool.read_only


def replay_task(name: str, runner, confirm=None, run_id: str | None = None,
                path: str | None = None) -> dict:
    """Replay a saved task through ``runner``.

    ``runner(tool_name, query)`` returns the step's reply string.
    ``confirm``: ``True`` confirms every write step; a callable
    ``confirm(step) -> bool`` confirms per step; ``None`` skips
    write steps and reports them as needing confirmation. A replay
    with a ``run_id`` seen before returns the cached receipt
    without re-running (idempotent replay).

    Returns ``{"ok", "task", "results": [...], "replayed": bool}``;
    each result is ``{"tool", "query", "status", "reply"}`` with
    status ``"done"`` | ``"skipped"`` | ``"failed"``.
    """
    data = _load_all(path)
    task = data["tasks"].get((name or "").strip())
    if task is None:
        return {"ok": False, "error": f"no saved task named {name!r}",
                "results": []}
    if run_id:
        receipt_key = hashlib.sha256(
            f"{task['name']}:{run_id}".encode()).hexdigest()
        cached = data["receipts"].get(receipt_key)
        if cached is not None:
            cached = dict(cached)
            cached["replayed"] = False
            cached["cached"] = True
            return cached
    results: list[dict] = []
    for step in task["steps"]:
        if _is_write_tool(step["tool"]):
            if confirm is None:
                results.append({**step, "status": "skipped",
                                "reply": "needs confirmation"})
                continue
            if callable(confirm):
                try:
                    allowed = bool(confirm(step))
                except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: confirm is an injected callback; ANY confirm failure must not execute the step
                    # confirm callback must not execute the step.
                    results.append({**step, "status": "skipped",
                                    "reply": f"confirmation failed: {exc}"})
                    continue
                if not allowed:
                    results.append({**step, "status": "skipped",
                                    "reply": "not confirmed"})
                    continue
            elif confirm is not True:
                results.append({**step, "status": "skipped",
                                "reply": "needs confirmation"})
                continue
        try:
            reply = runner(step["tool"], step["query"])
        except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: the runner is an injected callable; a failed step is a result, not a crash of the whole replay
            # result, not a crash of the whole replay.
            results.append({**step, "status": "failed",
                            "reply": f"{type(exc).__name__}: {exc}"})
            continue
        results.append({**step, "status": "done",
                        "reply": "" if reply is None else str(reply)})
    outcome = {
        "ok": all(r["status"] != "failed" for r in results),
        "task": task["name"],
        "results": results,
        "replayed": True,
        "cached": False,
    }
    if run_id:
        receipt_key = hashlib.sha256(
            f"{task['name']}:{run_id}".encode()).hexdigest()
        data["receipts"][receipt_key] = dict(outcome, run_id=run_id)
        try:
            _save_all(data, path)
        except OSError:
            pass  # The replay already ran; a lost receipt is not fatal.
    return outcome
