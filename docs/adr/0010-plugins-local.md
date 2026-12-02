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
  implemented model — cooperative in-process sandboxing. Since
  PETER 5.0 Phase 6 (item 6.5) the install-time scan covers
  **every** `.py` file in the package, not just the entry point
  (a helper module loaded with `importlib` previously slipped
  past the entry-point-only scan), plus dynamic-code builtins
  (`eval` / `exec` / `__import__` / `compile`) and `ctypes`,
  which are never allowed.
- Signing: **implemented** in PETER 4.1 P7 (item 149). The
  manifest carries an optional `signature` field
  (`peter/plugins/signing.py`, HMAC-SHA256 over the manifest
  without the signature plus the SHA-256 of every plugin file);
  the loader verifies it at install time (manifest HMAC + file
  hashes) and at load time (manifest HMAC only — a plugin
  legitimately writes state into its own directory at runtime).
  A tampered signed plugin is refused at install and at load;
  an unsigned plugin installs only from local, user-curated
  sources, with a warning, and `plugin install
  --require-signed` (or `PluginLoader(require_signed=True)`)
  refuses unsigned, unverifiable and unknown-key plugins
  outright. Signing proves integrity + origin (holder of the
  signing key) only — not safety, and not author identity
  (`author` is free text). The keyring lives outside the repo
  (`~/.peter/plugin-keys.json`, mode 0600). An earlier version
  of this ADR said signing was "NOT implemented" with "no
  signature field in the manifest"; that was stale — the field,
  the verification on install/load, and the `gen-key` / `sign` /
  `verify` / `publish` CLI commands all shipped in 4.1 P7 and
  are covered by `tests/test_phase7_plugins.py`. (The
  contradictory line in `SECURITY.md` saying plugins were "not
  signed or verified" was corrected at the same time, in
  PETER 5.0 Phase 6 item 6.5.)

## Consequences

- Two decisions are explicitly OPEN, not silently settled:
  real process-level isolation vs the documented in-process
  model (item 150), and Ed25519 (public-key) manifest signing
  to replace the HMAC shared-secret scheme (item 149). Until
  they land, the docs must not claim plugins are isolated or
  that a signature proves author identity.
- The marketplace is local-only and stricter than a direct
  install (PETER 5.0 Phase 6, item 6.5): it lists version
  compatibility and scan findings per package, refuses
  incompatible and unsafe packages, refuses packages declaring
  dangerous permissions (shell access, network wildcards)
  unless explicitly allowed, and rolls a failed replacement
  install back to the previously installed version.
- Custom agents and workflows reuse the same trust story:
  a workflow step is a tool call (audited, permissioned),
  and a custom agent is a coordinator over the tool layer
  (ADR 0005), so neither introduces a new trust boundary.
