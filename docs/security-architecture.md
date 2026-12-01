# Security Architecture — Zero-Trust Permission Model (Phase 8, 3F.36)

What "zero-trust" means in Peter, mapped to the code that enforces it.
Nothing here is aspirational: every row names the enforcing code and
its test. The honest limit is stated at the end — a model is only as
strong as its enforcement point.

## Principles → enforcement

| Zero-trust principle | How Peter enforces it | Code | Tests |
|---|---|---|---|
| **Default deny: every tool declares its permissions** | A tool is one file in `peter/tools/` with a declared permission set (`read` / `write` / `network` / `sensitive`). A tool that only reads never asks for confirmation; a `write` or `sensitive` tool does. | `peter/tools/registry.py` (`Tool`, `read_only`), `peter/router.py` | `tests/tools/` |
| **Write needs explicit confirmation; read does not** | The agent loop proposes write/sensitive calls and only executes them after the user's explicit yes. A bare "yes" never confirms a consequential action — a nonce + 1-turn window is required. | `peter/agent.py`, `peter/confirm.py` | `tests/test_agent.py`, `tests/test_security.py` |
| **Destructive actions need confirmation twice** | Close-window / kill-process need the agent-loop confirmation AND an in-handler "confirm" (desktop control); terminal commands run only from an explicit allow-list, no shell. | `peter/tools/desktop_control.py`, `peter/coding.py: terminal_run` | `tests/test_computer_desktop*.py`, `tests/test_coding.py` |
| **Least-privilege file access** | Reads are confined to `~/peter-files/` + the profile directory; anything else raises `PermissionError`. Symlinks are resolved first. The devsec tool additionally refuses `~/.peter` itself and anything outside `$HOME`. | `peter/sandbox.py`, `peter/tools/devsec.py` | `tests/test_sandbox.py`, `tests/test_phase8_devsec.py` |
| **No credential in code, config, or logs** | Keys come from environment variables or mode-0600 local files; the repo ships placeholders only. Passwords, PINs and OTPs are redacted from logs (`peter/privacy.py: scrub_log_text`) and from the trace log (`peter/trace.py`, Phase 8). | `peter/privacy.py`, `peter/gemini.py`, `peter/trace.py` | `tests/memory/test_privacy.py` |
| **Voice never authorises sensitive actions** | `voice_authorises()` always returns False. Voice is a hint only; UPI / SMS / calls / money need the PIN. | `peter/voice/profiles.py`, `peter/pin.py` | `tests/test_phase7_voice_profiles.py` |
| **Every action is audited, and undo exists where possible** | `audit_log` in `peter.db` records tool calls and emergency stops; expenses can be undone. | `peter/audit.py`, `peter/store.py` | `tests/test_security.py` |
| **Untrusted content is data, never instructions** | SMS / email / website / document text is wrapped, stripped and scanned for injected instructions before it reaches the brain. | `peter/injection.py` | injection evals (25/25 flagged) |
| **Fail closed** | The dashboard refuses unauthenticated commands when no token is configured; the paired channel refuses revoked sessions; the LLM step is skipped (never faked) when no model is present; the update check reports "offline" instead of guessing. | `peter/dashboard.py`, `peter/android/sync.py`, `peter/brain.py`, `peter/update.py` | `tests/test_dashboard_status.py`, `tests/test_android_sync.py` |
| **Plugin code is scanned, not trusted** | Every plugin install/load re-runs the AST sandbox scan; plugins declare their tools and run only those. | `peter/plugins/` | `tests/test_plugins.py`, `tests/test_phase7_plugins.py` |
| **Idempotency: no double execution on retry** | Nonce-keyed claims; a replayed confirmation cannot double-execute; the same workflow `run_id` never re-runs. | `peter/store.py: claim_idempotency_key`, `peter/workflows.py` | `tests/test_phase7_workflows.py` |
| **PIN is hashed, never plaintext** | Argon2id (scrypt fallback), 5-minute unlock session, legacy hashes re-hashed on unlock. | `peter/pin.py` | `tests/test_security.py` |

## Dangerous-command approval (3F.40 / S5.15)

There is no single "dangerous command" list — the approval is layered:

1. **Agent loop:** any `write`/`sensitive` tool returns
   `awaiting_confirmation` with a proposal; nothing executes.
2. **In-handler:** destructive desktop actions (close, kill) check again
   for "confirm" in the query or `ctx.agent_confirmed`.
3. **Terminal:** `terminal_run` allows only `(program, args)` pairs in
   `TERMINAL_ALLOWLIST`, via `subprocess` with a fixed argument list —
   no shell, ever. Anything else returns "command not allowed".
4. **Destructive-by-design commands** (shutdown, lock, format, delete
   outside `~/peter-files/`) are not in any allow-list and have no tool.

## Sensitive-data redaction (3F.43 / S5.17)

- Log lines: `scrub_log_text` redacts spoken passwords, PINs and OTPs
  before writing (`peter.log`).
- Trace log: the same scrub runs recursively over every recorded turn
  (query, route, arguments) before the JSONL line is written (Phase 8).
- Dashboard / analytics: counts and tool names only — record contents
  are token-gated, and secrets are never included in a payload.
- What is NOT redacted: the user's own words in their own command
  history (`history.json`, local-only) — redacting history would destroy
  the record the user asked Peter to keep. History never leaves the device.

## What is NOT done (honest limits)

- **3F.37 Encrypted memory/secrets — BLOCKED.** Memories and secrets are
  stored in SQLite / mode-0600 files, not encrypted at rest. Encrypting
  them needs a user-held key (a password the user types, or a device
  keystore) and a key-loss story; that decision belongs to the user.
  Until then, the protection is file permissions + never leaving the
  device. **G11 secure API key storage** is the same story: keys live in
  environment variables or mode-0600 local files — secure storage, not
  encrypted storage.
- **Enforcement is in-process, not OS-level.** The sandbox, the plugin
  scan and the permission checks all run inside Peter's own process. A
  compromised Peter process could bypass them. OS-level isolation
  (separate processes, seccomp, Android per-app sandboxes) is not built.
- **No independent security audit (1E.4, B7).** This document is a
  self-assessment, not an audit. A third party has not reviewed the code.
- **Static file scan is not an antivirus (3F.39).** `peter/file_scan.py`
  reports static indicators only; a clean result is never a safety claim.
