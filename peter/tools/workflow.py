"""Tool: workflow — list and run saved workflows (Phase 7, 3H.60).

"list workflows" shows saved workflow definitions. "run workflow
<name>" runs one: read-only workflows run at once; a workflow with
write steps needs the run confirmed ("run workflow <name> confirmed")
— the same confirmation rule as the agent loop. A repeated run id
never re-executes: the runner returns the recorded first result.
"""

from __future__ import annotations

import re

from ..workflows import WorkflowRunner, list_workflows
from .registry import Tool, register


def _handler(ctx, query):
    low = (query or "").strip().lower()
    run = re.search(r"run workflow ([a-z][a-z0-9_-]*)\s*(.*)$", low)
    if run:
        name, rest = run.group(1), run.group(2)
        confirmed = "confirm" in rest
        runner = WorkflowRunner(store=getattr(ctx, "store", None))
        try:
            record = runner.run_named(name, confirmed=confirmed, ctx=ctx)
        except (FileNotFoundError, ValueError) as exc:
            ctx.say(str(exc))
            return
        if record["status"] == "awaiting_confirmation":
            ctx.say(record["message"])
            return
        done = [s for s in record["steps"] if s["status"] == "done"]
        skipped = [s for s in record["steps"] if s["status"] == "skipped"]
        ctx.say(f"Workflow {name!r} finished: {len(done)} step(s) done"
                + (f", {len(skipped)} skipped" if skipped else "")
                + (" (replayed — same run id, nothing re-executed)"
                   if record.get("replayed") else "")
                + ". " + " ".join(s["reply"] for s in done if s["reply"]))
        return
    workflows = list_workflows()
    if not workflows:
        ctx.say("No workflows saved yet. Create one as a JSON file with "
                "python main.py workflow save <file>.")
        return
    lines = [f"{w['name']}: {w['description']} ({w['steps']} steps)"
             for w in workflows]
    ctx.say("Workflows:\n" + "\n".join(lines))


TOOL = register(
    Tool(
        name="workflow",
        description="List saved workflows, or run one by name",
        keywords=("list workflows", "run workflow", "my workflows"),
        examples=("list workflows", "run workflow morning-briefing"),
        permissions=("read", "write"),
        handler=_handler,
    )
)

__all__ = ["TOOL"]
