"""Tool: automation — record and replay multi-step tasks (Phase 3, 3B.11).

"Record task <name> with <tool>: <query>; <tool>: <query>" saves a
task; "replay task <name>" runs its steps; "list tasks" and "delete
task <name>" manage them. This tool is ``write``: the agent loop
only runs it after the user's explicit confirmation (Phase 2,
A2.4). A replay asks per write step: without "confirm" in the
replay request, write steps are skipped and reported, never
executed. Replaying with the same run id twice never re-runs
anything (idempotent replay).
"""

from __future__ import annotations

import re
import time

from ..computer import automation as _automation
from .registry import Tool, get_tool, register


class _CapturingCtx:
    """Capture what a replayed step says, without speaking it twice."""

    def __init__(self, ctx):
        self._ctx = ctx
        self.replies: list[str] = []

    def say(self, text: str) -> None:
        self.replies.append(str(text))

    def __getattr__(self, name: str):
        return getattr(self._ctx, name)


def _run_step(ctx, tool_name: str, query: str) -> str:
    """Run one recorded step and return what it said."""
    tool = get_tool(tool_name)
    if tool is None or tool.handler is None:
        return f"unknown tool: {tool_name}"
    capturing = _CapturingCtx(ctx)
    tool.handler(capturing, query)
    return " ".join(capturing.replies).strip() or "(no reply)"


def _automation_handler(ctx, query):
    low = (query or "").strip().lower()
    if "list tasks" in low or "show my tasks" in low:
        result = _automation.list_tasks()
        tasks = result.get("tasks", [])
        if not tasks:
            ctx.say("No saved tasks yet.")
            return
        ctx.say("Saved tasks: " + "; ".join(
            f"{t['name']} ({t['steps']} steps)" for t in tasks) + ".")
        return
    match = re.search(r"delete task\s+(.+)", low)
    if match:
        result = _automation.delete_task(match.group(1).strip())
        ctx.say(
            f"Deleted task '{match.group(1).strip()}'."
            if result.get("ok")
            else f"Could not delete it: {result.get('error')}"
        )
        return
    match = re.search(r"record task\s+(.+?)\s+with\s+(.+)", low)
    if match:
        name = match.group(1).strip()
        steps: list[dict] = []
        for part in match.group(2).split(";"):
            part = part.strip()
            if not part:
                continue
            tool_name, _, step_query = part.partition(":")
            if not step_query.strip():
                ctx.say(f"Each step needs 'tool: query' — {part!r} has none.")
                return
            steps.append({"tool": tool_name.strip(),
                          "query": step_query.strip()})
        result = _automation.record_task(name, steps)
        ctx.say(
            f"Recorded task '{name}' with {result.get('steps')} steps."
            if result.get("ok")
            else f"Could not record it: {result.get('error')}"
        )
        return
    match = re.search(r"replay task\s+(.+)", low)
    if match:
        name = match.group(1).replace("confirm", "").strip()
        confirm = True if "confirm" in low else None
        # A fresh run id per replay: re-running the task later is a
        # new run. Only a retry with the SAME run id is deduplicated
        # (see peter.computer.automation.replay_task).
        result = _automation.replay_task(
            name,
            runner=lambda tool_name, step_query: _run_step(
                ctx, tool_name, step_query),
            confirm=confirm,
            run_id=f"voice:{name}:{time.time_ns()}",
        )
        if not result.get("ok") and not result.get("results"):
            ctx.say(f"Could not replay it: {result.get('error')}")
            return
        if result.get("cached"):
            ctx.say(f"Task '{name}' was already replayed — nothing re-ran.")
            return
        done = [r for r in result["results"] if r["status"] == "done"]
        skipped = [r for r in result["results"] if r["status"] == "skipped"]
        failed = [r for r in result["results"] if r["status"] == "failed"]
        summary = f"Replayed '{name}': {len(done)} done"
        if skipped:
            summary += (f", {len(skipped)} skipped (needs confirmation — "
                        f"say 'replay task {name} confirm')")
        if failed:
            summary += f", {len(failed)} failed"
        ctx.say(summary + ".")
        return
    ctx.say("Say 'record task' with a name and steps, 'replay task' with "
            "a name, 'list tasks', or 'delete task' with a name.")


TOOL = register(
    Tool(
        name="automation",
        description="Task automation: record, list, replay and delete multi-step tasks",
        keywords=("record task", "replay task", "list tasks",
                  "show my tasks", "delete task"),
        examples=("list tasks", "replay task morning",
                  "record task morning with time: what is the time"),
        permissions=("read", "write"),
        handler=_automation_handler,
    )
)

__all__ = ["TOOL"]
