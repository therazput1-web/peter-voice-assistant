"""Multi-agent structure (Phase 2, A2.7 / A2.11, AD.1).

Ten specialised agents — Personal Assistant, Research, Coding,
Cybersecurity, Browser, File Management, Productivity, Android
Control, System Administration, Planning — as coordinators over the
SAME tool layer (``peter.tools``), not separate codebases. Each agent
is a :class:`AgentSpec`: a name, a purpose, the tools it may use, and
the memory categories it may read/write. An agent handles a query by
routing it *within its own tool subset* — a Coding agent can never
accidentally fire the payments-adjacent tools, because they are not
in its subset at all.

Shared memory is controlled, not shared-everything: each agent gets
an :class:`AgentMemory` view over the store that only exposes its
allowed categories (``peter.store`` memories table, Phase 1 schema:
source / confidence / TTL / supersede / top-k). An agent reads
another agent's category only through an explicit handoff
(:meth:`AgentMemory.handoff`), which is recorded in the audit log —
there is no silent cross-agent memory read.

The five A2.7 coordinators (research / coding / security / planning /
personal) are five of the ten; they are built once here and marked
done against both tracker rows.
"""

from __future__ import annotations

from dataclasses import dataclass

from .router import route as _route

#: agent name -> (purpose, allowed tools, readable memory categories,
#: writable memory categories). Tools must exist in ``peter.tools``;
#: a name missing from the registry is refused at build time.
AGENT_SPECS: dict[str, dict] = {
    "personal": {
        "purpose": "Everyday personal assistance: time, reminders, memory, habits.",
        "tools": ("time", "date", "alarm", "timer", "reminders",
                  "schedule_reminder", "remember", "recall", "habits_list",
                  "habit_add", "diary", "morning_briefing", "deadlines_list",
                  "help", "hello", "introduce", "about_user", "quote"),
        "read_categories": ("general", "preferences", "tasks", "decisions"),
        "write_categories": ("general", "preferences", "tasks"),
    },
    "research": {
        "purpose": "Find and summarise information from the web and the user's notes.",
        "tools": ("wiki", "search_notes", "news", "dictionary",
                  "translate", "cricket", "directions", "weather",
                  "convert", "file_intelligence"),
        "read_categories": ("general", "documents", "projects"),
        "write_categories": ("documents", "projects"),
    },
    "coding": {
        "purpose": "Write, explain and debug code; HTML/CSS; files and dev tools.",
        "tools": ("coding", "coding_agent", "open_file", "search_notes",
                  "take_note", "convert", "system_status", "dictionary",
                  "devsec"),
        "read_categories": ("projects", "documents"),
        "write_categories": ("projects", "documents"),
    },
    "security": {
        "purpose": "Defensive security checks: link safety, passwords, device status.",
        "tools": ("system_status", "search_notes", "take_note", "help",
                  "devsec"),
        "read_categories": ("general", "decisions"),
        "write_categories": ("decisions",),
    },
    "browser": {
        "purpose": "Web lookups: search, weather, news, directions, video.",
        "tools": ("wiki", "weather", "news", "directions", "translate",
                  "cricket", "browser_automation"),
        "read_categories": ("general",),
        "write_categories": (),
    },
    "files": {
        "purpose": "File management: open, find and organise the user's files.",
        "tools": ("open_file", "search_notes", "take_note", "diary",
                  "file_intelligence"),
        "read_categories": ("documents", "projects"),
        "write_categories": ("documents",),
    },
    "productivity": {
        "purpose": "Plans, deadlines, study sessions, habits and diary.",
        "tools": ("deadline_add", "deadlines_list", "reminders",
                  "schedule_reminder", "smart_reminder", "habits_list",
                  "habit_add", "diary", "morning_briefing", "timer",
                  "alarm", "take_note", "day_plan", "routines_learn",
                  "suggestions", "knowledge_ask", "goal_track",
                  "productivity_report"),
        "read_categories": ("tasks", "decisions", "projects"),
        "write_categories": ("tasks", "projects"),
    },
    "android": {
        "purpose": "Phone control: calls, SMS, battery, voice and volume.",
        "tools": ("call", "system_status", "change_voice", "brightness",
                  "take_note", "phone_screen", "screen_control",
                  "device_sync", "device_control", "clipboard_sync",
                  "device_notifications", "device_health", "calendar",
                  "phone_email", "phone_drive", "pairing", "remote_vision",
                  "sms_autopilot"),
        "read_categories": ("general", "tasks"),
        "write_categories": ("tasks",),
    },
    "system": {
        "purpose": "System administration: status, speed, power and windows.",
        "tools": ("system_status", "speed_test", "wifi", "brightness",
                  "change_voice", "desktop", "desktop_control", "vision"),
        "read_categories": ("general",),
        "write_categories": (),
    },
    "planning": {
        "purpose": "Plan multi-step work and break goals into steps.",
        "tools": ("deadline_add", "deadlines_list", "reminders",
                  "schedule_reminder", "smart_reminder", "morning_briefing",
                  "take_note", "diary", "automation", "day_plan",
                  "goal_track", "suggestions"),
        "read_categories": ("tasks", "decisions", "projects"),
        "write_categories": ("tasks", "decisions"),
    },
}

#: The five A2.7 coordinators (a subset of the ten above).
COORDINATORS = ("personal", "research", "coding", "security", "planning")


@dataclass(frozen=True)
class AgentSpec:
    """One specialised agent: purpose + allowed tools + memory scope."""

    name: str
    purpose: str
    tools: tuple[str, ...]
    read_categories: tuple[str, ...]
    write_categories: tuple[str, ...] = ()


class AgentMemory:
    """A controlled memory view for one agent (AD.1).

    Reads and writes go through the store but are confined to the
    agent's allowed categories. ``handoff`` copies a memory into a
    category another agent may read — explicitly, and audited.
    """

    def __init__(self, spec: AgentSpec, store=None):
        self.spec = spec
        self.store = store

    def _check(self, category: str, write: bool = False) -> None:
        allowed = (self.spec.write_categories if write
                   else self.spec.read_categories)
        if category not in allowed:
            raise PermissionError(
                f"agent {self.spec.name!r} may not "
                f"{'write' if write else 'read'} category {category!r}"
            )

    def read(self, category: str, limit: int = 5) -> list[dict]:
        """Top memories in ``category`` (raises on a disallowed category)."""
        self._check(category)
        if self.store is None:
            return []
        return self.store.list_memories(category=category, limit=limit)

    def remember(self, text: str, category: str = "general",
                 confidence: float = 1.0) -> int:
        """Store a memory in an allowed category; returns its id."""
        self._check(category, write=True)
        if self.store is None:
            raise RuntimeError("no store attached to this agent")
        return self.store.add_memory(text, category=category,
                                     source=f"agent:{self.spec.name}",
                                     confidence=confidence)

    def handoff(self, memory_id: int, to_category: str,
                to_agent: str) -> int:
        """Share one memory with another agent's category (audited).

        The memory is copied (not moved) into ``to_category`` with
        source ``handoff:<from-agent>``; the copy is a new row, so
        the original agent's record is untouched.
        """
        if self.store is None:
            raise RuntimeError("no store attached to this agent")
        rows = self.store.list_memories(limit=10000)
        original = next((r for r in rows if r["id"] == memory_id), None)
        if original is None:
            raise ValueError(f"no memory with id {memory_id}")
        self._check(original["category"])
        new_id = self.store.add_memory(
            original["text"], category=to_category,
            source=f"handoff:{self.spec.name}",
            confidence=float(original.get("confidence", 1.0)),
        )
        self.store.audit(
            "memory.handoff", f"memory:{memory_id}",
            f"{self.spec.name} -> {to_agent}:{to_category}",
            actor=f"agent:{self.spec.name}",
        )
        return new_id


class Agent:
    """A running agent: its spec + its memory view + its router."""

    def __init__(self, spec: AgentSpec, store=None, ctx=None):
        self.spec = spec
        self.store = store
        self.ctx = ctx
        self.memory = AgentMemory(spec, store)

    @property
    def name(self) -> str:
        return self.spec.name

    def route(self, query: str):
        """Route ``query`` within this agent's tool subset only."""
        from .tools import all_tools as _all_tools

        allowed = {t for t in _all_tools() if t.name in self.spec.tools}
        return _route(query, tools=sorted(allowed, key=lambda t: t.name))

    def can_use(self, tool_name: str) -> bool:
        """True when the tool is in this agent's subset."""
        return tool_name in self.spec.tools

    def handle(self, query: str, *, auto_confirm: bool = False):
        """Route and run ``query`` through the agent loop, confined
        to this agent's tools. Returns the :class:`AgentRun`.

        PETER 6.0 security fix: ``auto_confirm`` defaults to ``False``
        so specialized agents never silently bypass confirmation gates
        for write, execute, or sensitive tools.
        """
        from .agent import AgentLoop

        # Phase 5.0 item 6.2: pass the context's real PIN gate
        # through (a plain AgentLoop() would fail closed for every
        # sensitive tool, even when the user has unlocked). A context
        # without PIN state keeps the fail-closed default.
        loop = AgentLoop(ctx=self.ctx, store=self.store,
                         tools=[t for t in self._tool_objects()],
                         auto_confirm=auto_confirm,
                         pin_session=getattr(self.ctx, "pin_session", None),
                         pin_configured=getattr(self.ctx, "pin_configured", None))
        return loop.run(query)

    def _tool_objects(self) -> list:
        from .tools import all_tools as _all_tools

        return [t for t in _all_tools() if t.name in self.spec.tools]


def build_agent(name: str, store=None, ctx=None) -> Agent:
    """Build an agent by name; raises ``ValueError`` on unknown names
    and on specs naming tools that are not in the registry."""
    from .tools import all_tools as _all_tools

    if name not in AGENT_SPECS:
        raise ValueError(f"unknown agent: {name!r}")
    spec_data = AGENT_SPECS[name]
    known = {t.name for t in _all_tools()}
    missing = [t for t in spec_data["tools"] if t not in known]
    if missing:
        raise ValueError(
            f"agent {name!r} names unregistered tools: {missing}"
        )
    spec = AgentSpec(
        name=name,
        purpose=spec_data["purpose"],
        tools=tuple(spec_data["tools"]),
        read_categories=tuple(spec_data["read_categories"]),
        write_categories=tuple(spec_data["write_categories"]),
    )
    return Agent(spec, store=store, ctx=ctx)


def list_agents() -> list[str]:
    """Names of the ten specialised agents."""
    return sorted(AGENT_SPECS)


def collaborate(query: str, agent_names: list[str], store=None, ctx=None) -> dict:
    """Multi-agent collaboration (Phase 7, brief §Phase 7).

    Runs *query* through each named agent in turn, over the SAME tool
    registry — no separate codebase, no duplicated loop. Each agent
    handles the query (confined to its own tool subset); the next
    agent receives the previous agent's reply as context
    ("Previous agent <name> said: ..."), so the chain builds on
    earlier work instead of restarting it. The result records every
    agent's reply and status, in order.

    Unknown agent names and an empty list are refused outright; a
    failing agent is recorded with its error and the chain continues
    with the next agent (one agent's failure never hides the rest).
    """
    if not agent_names:
        raise ValueError("collaborate needs at least one agent")
    unknown = [name for name in agent_names if name not in AGENT_SPECS]
    if unknown:
        raise ValueError(f"unknown agents: {unknown}")
    turns: list[dict] = []
    context_note = ""
    for name in agent_names:
        agent = build_agent(name, store=store, ctx=ctx)
        agent_query = f"{query}\n{context_note}" if context_note else query
        try:
            run = agent.handle(agent_query)
            reply = " ".join(run.replies) if run.replies else ""
            status = run.status
        except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: a sub-agent's handle() runs arbitrary tool handlers; one agent's failure is recorded, chain continues
            reply = f"failed: {exc}"
            status = "failed"
        turns.append({"agent": name, "status": status, "reply": reply})
        if reply:
            context_note = f"Previous agent {name} said: {reply}"
    return {"query": query, "agents": agent_names, "turns": turns}
