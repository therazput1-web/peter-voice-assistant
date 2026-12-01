# ADR 0010: Plugins are local-first; signing and isolation are open decisions

- Status: Accepted (Phase 7, Plugin Ecosystem) — with open items noted below
- Date: 2026-12-01

## Context

Phase 7 built the plugin system (`peter/plugins/`: manifests,
loader, sandbox scan, enable/disable state, local marketplace,
update checks, testing, CLI) plus custom agents, workflows and
the model selector. Plugins run third-party code inside Peter,
so the trust model had to be decided before the marketplace
could mean anything.

## Decision

- Local-first marketplace: the marketplace (`peter/plugins/marketplace.py`)
  is local. There is no remote plugin store, no auto-install from
  the network, and no plugin that arrives without the user
  choosing it. A plugin is a directory the user (or an agent
  acting for the user) puts in place, described by a manifest
  (`peter/plugins/manifest.py`).
- Sandboxed by scanning, not by process: the loader runs a
  sandbox scan over a plugin before it loads. That is the
  implemented model — cooperative in-process sandboxing.
- Signing: NOT implemented. There is no signature field in the
  manifest and no verification on install/load. Unsigned
  plugins are therefore installable only from local
  user-curated sources, with an honest warning — that is the
  plan (item 149), not the current state.

## Consequences

- Two decisions are explicitly OPEN, not silently settled:
  real process-level isolation vs the documented in-process
  model (item 150), and Ed25519/HMAC manifest signing +
  verification on install/load (item 149). Until they land,
  the docs must not claim plugins are signed or isolated.
- Custom agents and workflows reuse the same trust story:
  a workflow step is a tool call (audited, permissioned),
  and a custom agent is a coordinator over the tool layer
  (ADR 0005), so neither introduces a new trust boundary.
