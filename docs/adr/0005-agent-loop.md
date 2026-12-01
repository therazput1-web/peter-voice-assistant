# ADR 0005: Agent loop with a 5-step cap, and 10 agents over one tool layer

- Status: Accepted (Phase 2, AI Brain)
- Date: 2026-12-01

## Context

Phase 1 gave Peter one tool layer (77 tools in
`peter/tools/registry.py`, one confidence router, one GBNF grammar)
and one brain (local model first, cloud only with opt-in + key —
ADR 0002). Phase 2 had to turn that into multi-step work ("plan
something, do it, check it") and into specialised help (research,
coding, security) without forking the tools: a second tool layer
would have doubled the eval surface and let the agents do things
the router could not see.

## Decision

- One agent loop (`peter/agent.py`, `AgentLoop`): plan → act →
  observe → verify, at most `MAX_STEPS = 5` steps, with a per-step
  timeout, cancellation, permissions, and a verifier per step.
  More than 5 steps is refused by design, not by lack of code.
  Pause/resume (`pause()` / `resume()` / `resume_run()`) and a
  live progress hook (`on_progress`) are part of the loop, not
  bolted on.
- 10 specialised agents (`peter/agents.py`, `AGENT_SPECS`:
  personal, research, coding, security, browser, files,
  productivity, android, system, planning) are coordinators over
  the SAME tool layer. They add prompts, sequencing and shared
  memory — never their own tools or their own permissions.
- Task-aware model routing (`peter/brain.py`, `TaskAwareRouter`)
  scores each task by complexity/cost/latency/privacy and picks
  local vs cloud. The user's stored mode supplies the local model
  name only; it no longer decides the route.
- Function-calling sets ship only when measured: the shipped set
  went 6 → 14 tools (D14 100% on the reproducible benchmark).
  30+ tools in the prompt was NOT reached and is not claimed.

## Consequences

- Every agent action is a tool call the router, the GBNF grammar,
  the sandbox and the audit log already understand; there is no
  agent-only capability to secure separately.
- The 5-step cap bounds runaway loops and cost; a task that needs
  more steps must be split by the user or the planner, in the open.
- Token usage is recorded per cloud turn (`peter/tokens.py`,
  `TokenLedger`, monthly cap + 80% alert) — but no provider
  exposes token usage today, so the cap only bites on recorded
  tokens. That gap is documented, not hidden.
