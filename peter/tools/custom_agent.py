"""Tool: custom_agents — list and run user-defined agents (Phase 7, 3H.59).

Custom agents are defined with ``python main.py agent-custom`` (a
definition file), not by voice — a definition needs a validated tool
list, which free-form speech cannot give. By voice you can list them
("list my agents") and run one ("run agent study-buddy <query>"):
the agent handles the query confined to its own tool subset, and
any write step it plans still goes through the agent loop's own
confirmation gate.
"""

from __future__ import annotations

import re

from ..custom_agents import build_custom_agent, list_definitions
from .registry import Tool, register


def _handler(ctx, query):
    low = (query or "").strip().lower()
    run = re.search(r"run (?:custom )?agent ([a-z][a-z0-9_-]*)\s*(.*)$", low)
    if run:
        name, agent_query = run.group(1), run.group(2).strip()
        try:
            agent = build_custom_agent(
                name, store=getattr(ctx, "store", None), ctx=ctx)
        except ValueError as exc:
            ctx.say(str(exc))
            return
        if not agent_query:
            ctx.say(f"Agent {name!r} is ready — say what you want it "
                    f"to do, e.g. 'run agent {name} what is the time'.")
            return
        result = agent.handle(agent_query)
        if result.status == "awaiting_confirmation":
            ctx.say("That agent wants to change something first — "
                    "confirm it in the agent loop before it runs.")
            return
        replies = result.replies
        ctx.say(" ".join(replies) if replies else
                f"Agent {name!r} finished with status {result.status}.")
        return
    definitions = list_definitions()
    if not definitions:
        ctx.say("No custom agents yet. Create one with: "
                "python main.py agent-custom create <definition.json>")
        return
    lines = [f"{d['name']}: {d['purpose']} "
             f"(tools: {', '.join(d['tools'])})" for d in definitions]
    ctx.say("Custom agents:\n" + "\n".join(lines))


TOOL = register(
    Tool(
        name="custom_agents",
        description="List user-defined agents, or run one by name",
        keywords=("list my agents", "list custom agents", "my agents",
                  "run agent", "run custom agent"),
        examples=("list my agents", "run agent study-buddy what is the time"),
        permissions=("read",),
        handler=_handler,
    )
)

__all__ = ["TOOL"]
