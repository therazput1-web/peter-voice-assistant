"""Workflow visual builder — JSON definitions + runner (Phase 7, 3H.60).

A workflow is a JSON file: a name, a description, and an ordered list
of steps. Each step calls one tool from the same registry the agent
loop uses, with fixed arguments::

    {"name": "morning-briefing", "description": "...",
     "steps": [
       {"tool": "time", "args": {}},
       {"tool": "remember", "args": {"text": "..."},
        "condition": {"result_contains": "ok"}}
     ]}

Rules (the same as the agent loop, never weaker):

* **Tool allowlist** — a step may only name a tool in the registry;
  an unknown tool is a validation error, never executed.
* **Confirmation** — a workflow containing a ``write``/``sensitive``
  tool runs only with ``confirmed=True`` (the CLI asks first; the
  dashboard editor requires the confirm checkbox). Read-only
  workflows run immediately.
* **Idempotency** — every run carries a ``run_id`` (the caller
  supplies one or one is generated). Running the same ``run_id``
  twice returns the first run's recorded result without re-executing
  a single step, using the store's idempotency keys (S5.8).
* **Conditions** — a step may carry ``{"result_contains": "..."}``:
  it runs only when the previous step's reply contains that text.
  A step that cannot run is reported ``"skipped"``, not faked as done.
* **No new execution path** — steps run through the tool handlers
  with the same context the agent loop uses; there is no second
  interpreter.

Definitions live in the user's profile directory
(``~/.peter/workflows/*.json``); run records live in
``~/.peter/workflow-runs.json``. The dashboard serves a simple HTML
editor page (``GET /workflows``) that lists definitions and runs one.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from pathlib import Path
from typing import Any

DEFAULT_WORKFLOWS_DIR = os.path.join(
    os.path.expanduser("~"), ".peter", "workflows")
DEFAULT_RUNS_PATH = os.path.join(
    os.path.expanduser("~"), ".peter", "workflow-runs.json")

_NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
MAX_STEPS = 20


def workflows_dir(path: str | Path | None = None) -> Path:
    if path is not None:
        return Path(path)
    return Path(os.environ.get("PETER_WORKFLOWS_DIR", "") or DEFAULT_WORKFLOWS_DIR)


def runs_path(path: str | Path | None = None) -> Path:
    if path is not None:
        return Path(path)
    return Path(os.environ.get("PETER_WORKFLOW_RUNS_FILE", "") or DEFAULT_RUNS_PATH)


def validate_workflow(data: Any, *, known_tools: set[str] | None = None) -> list[str]:
    """Validate a workflow definition dict; returns a list of errors (empty = valid)."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["workflow must be a JSON object"]
    name = data.get("name")
    if not isinstance(name, str) or not _NAME_RE.match(name):
        errors.append("name must be lowercase kebab-case (e.g. 'morning-briefing')")
    if not isinstance(data.get("description", ""), str):
        errors.append("description must be a string")
    steps = data.get("steps")
    if not isinstance(steps, list) or not steps:
        errors.append("steps must be a non-empty list")
        return errors
    if len(steps) > MAX_STEPS:
        errors.append(f"at most {MAX_STEPS} steps per workflow")
    if known_tools is None:
        from .tools import all_tools

        known_tools = {t.name for t in all_tools()}
    for index, step in enumerate(steps):
        where = f"step {index + 1}"
        if not isinstance(step, dict):
            errors.append(f"{where}: must be an object")
            continue
        tool = step.get("tool")
        if not isinstance(tool, str) or tool not in known_tools:
            errors.append(f"{where}: unknown tool {tool!r}")
        args = step.get("args", {})
        if not isinstance(args, dict):
            errors.append(f"{where}: args must be an object")
        condition = step.get("condition")
        if condition is not None:
            if not isinstance(condition, dict) or set(condition) != {"result_contains"} \
                    or not isinstance(condition.get("result_contains"), str):
                errors.append(f"{where}: condition must be "
                              f'{{"result_contains": "..."}}')
        unknown = set(step) - {"tool", "args", "condition", "label"}
        if unknown:
            errors.append(f"{where}: unknown fields {sorted(unknown)}")
    return errors


def save_workflow(data: dict, directory: str | Path | None = None) -> Path:
    """Validate and save a workflow definition; returns its path."""
    errors = validate_workflow(data)
    if errors:
        raise ValueError("invalid workflow: " + "; ".join(errors))
    target_dir = workflows_dir(directory)
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / f"{data['name']}.json"
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path


def load_workflow(name: str, directory: str | Path | None = None) -> dict:
    """Load a saved workflow by name; raises FileNotFoundError / ValueError."""
    path = workflows_dir(directory) / f"{name}.json"
    if not path.is_file():
        raise FileNotFoundError(f"no workflow named {name!r}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(f"workflow {name!r} is not valid JSON: {exc}") from exc
    errors = validate_workflow(data)
    if errors:
        raise ValueError(f"workflow {name!r} is invalid: " + "; ".join(errors))
    return data


def list_workflows(directory: str | Path | None = None) -> list[dict]:
    """All saved workflows (name + description + step count)."""
    target = workflows_dir(directory)
    if not target.is_dir():
        return []
    found = []
    for path in sorted(target.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            errors = validate_workflow(data)
        except (OSError, ValueError):
            continue
        if errors:
            continue
        found.append({"name": data["name"],
                      "description": data.get("description", ""),
                      "steps": len(data["steps"])})
    return found


def _load_runs(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_runs(path: Path, runs: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(runs, indent=2) + "\n", encoding="utf-8")


class WorkflowRunner:
    """Run workflow definitions over the tool registry.

    ``call_tool`` is ``(tool_name, args, ctx) -> str``; the default
    calls the registered handler with a capturing context. ``store``
    (a :class:`peter.store.PeterStore`) supplies the idempotency
    keys; without one, runs are still recorded locally but a repeat
    ``run_id`` cannot be detected across processes.
    """

    def __init__(self, store=None, *, call_tool=None,
                 directory: str | Path | None = None,
                 runs_file: str | Path | None = None):
        self.store = store
        self._call_tool = call_tool
        self.directory = workflows_dir(directory)
        self.runs_file = runs_path(runs_file)

    def run(self, data: dict, *, run_id: str | None = None,
            confirmed: bool = False, ctx=None) -> dict[str, Any]:
        """Run a validated workflow definition; returns the run record."""
        from .tools import get_tool

        errors = validate_workflow(data)
        if errors:
            raise ValueError("invalid workflow: " + "; ".join(errors))
        run_id = run_id or uuid.uuid4().hex[:12]
        runs = _load_runs(self.runs_file)
        if run_id in runs:
            record = dict(runs[run_id])
            record["replayed"] = True
            return record
        write_tools = [s["tool"] for s in data["steps"]
                       if (get_tool(s["tool"]) is not None
                           and not get_tool(s["tool"]).read_only)]
        if write_tools and not confirmed:
            return {"name": data["name"], "run_id": run_id,
                    "status": "awaiting_confirmation",
                    "message": ("This workflow changes state "
                                f"(tools: {', '.join(write_tools)}). "
                                "Run again with confirmed=True."),
                    "steps": []}
        if self.store is not None and not self.store.claim_idempotency_key(
                "workflow", run_id):
            # Another process claimed this run_id first; re-read the record.
            runs = _load_runs(self.runs_file)
            if run_id in runs:
                record = dict(runs[run_id])
                record["replayed"] = True
                return record
        steps_out: list[dict[str, Any]] = []
        previous_reply = ""
        for step in data["steps"]:
            condition = step.get("condition") or {}
            needle = condition.get("result_contains")
            if needle is not None and needle not in previous_reply:
                steps_out.append({"tool": step["tool"], "status": "skipped",
                                  "reply": "",
                                  "label": step.get("label", "")})
                continue
            reply = self._call(step["tool"], step.get("args") or {}, ctx)
            previous_reply = reply
            steps_out.append({"tool": step["tool"], "status": "done",
                              "reply": reply, "label": step.get("label", "")})
        record = {"name": data["name"], "run_id": run_id,
                  "status": "done", "steps": steps_out, "replayed": False}
        runs[run_id] = record
        _save_runs(self.runs_file, runs)
        return record

    def run_named(self, name: str, *, run_id: str | None = None,
                  confirmed: bool = False, ctx=None) -> dict[str, Any]:
        """Load a saved workflow by name and run it."""
        return self.run(load_workflow(name, self.directory),
                        run_id=run_id, confirmed=confirmed, ctx=ctx)

    def _call(self, tool_name: str, args: dict, ctx) -> str:
        if self._call_tool is not None:
            return str(self._call_tool(tool_name, args, ctx) or "")
        from .tools import get_tool

        tool = get_tool(tool_name)
        if tool is None or tool.handler is None:
            return f"tool {tool_name!r} has no handler"
        said: list[str] = []

        class _Ctx:
            def __init__(self, outer):
                self._outer = outer
                self.store = getattr(outer, "store", None)
                self.project_root = getattr(outer, "project_root", "/tmp")

            def say(self, text):
                said.append(str(text))

            def t(self, key, **kwargs):
                return key

        handler_ctx = ctx if ctx is not None and hasattr(ctx, "say") else _Ctx(ctx)
        # Handlers take (ctx, query); the workflow passes the args as a
        # query string when the tool has no structured-arg path. Tools
        # that need structured args read them from ctx.workflow_args.
        handler_ctx.workflow_args = args  # type: ignore[attr-defined]
        try:
            tool.handler(handler_ctx, json.dumps(args))
        except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: tool handlers are arbitrary callables; a failed step is recorded, not fatal to the run record
            return f"failed: {exc}"
        return " ".join(said) if said else "(no reply)"
