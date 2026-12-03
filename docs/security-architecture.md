# Security Architecture — Zero-Trust Permission Model (Phase 8, 3F.36)

What "zero-trust" means in Peter, mapped to the code that enforces it.
Nothing here is aspirational: every row names the enforcing code and
its test. The honest limit is stated at the end — a model is only as
strong as its enforcement point.

## Principles → enforcement

| Zero-trust principle | How Peter enforces it | Code | Tests |
|---|---|---|---|
| **Default deny: every tool declares its permissions** | A tool is one file in `peter/tools/` with a declared permission set (`read` / `write` / `execute` / `network` / `sensitive`). A tool that only reads never asks for confirmation; a `write`, `execute` or `sensitive` tool does. | `peter/tools/registry.py` (`Tool`, `read_only`), `peter/router.py` | `tests/tools/` |
| **Write needs explicit confirmation; read does not** | The agent loop proposes write/sensitive calls and only executes them after the user's explicit yes. A bare "yes" never confirms a consequential action — a nonce + 1-turn window + 5-minute wall-clock window is required. | `peter/agent.py`, `peter/confirm.py` | `tests/test_agent.py`, `tests/test_security.py`, `tests/test_confirm_window.py` |
| **Sensitive tools need a PIN, not just a yes** | A `sensitive` tool needs a configured PIN + an active Argon2id PIN session (5-minute unlock) at execution time, in the agent loop, in the assistant's direct-router path, and in the confirmed LLM tool-call path. A nonce confirmation does not substitute for the PIN, and a voice match never does. The gate FAILS CLOSED: with no PIN configured the tool is refused with a set-a-PIN message (setup wizard), never run unprotected. | `peter/agent.py`, `peter/assistant.py`, `peter/skills.py` (`_require_pin`), `peter/pin.py`, `peter/config.py` (`persist_pin_hash`) | `tests/test_pin_challenge.py`, `tests/test_p6_upi_sms_pin_gate.py` |
| **Financial / messaging payloads are ground-checked** | Before a proposed financial or messaging action executes, its amount / recipient / message text is checked against what the user actually said; a mismatch is refused, never executed. | `peter/selfcheck.py:136`, `peter/assistant.py` (`_execute_tool_call`) | `tests/test_self_checks.py` |
| **Destructive actions need confirmation twice** | Close-window / kill-process need the agent-loop confirmation AND an in-handler "confirm" (desktop control); terminal commands run only from an explicit allow-list, no shell. | `peter/tools/desktop_control.py`, `peter/coding.py: terminal_run` | `tests/test_computer_desktop*.py`, `tests/test_coding.py` |
| **Least-privilege file access** | Reads are confined to `~/peter-files/` + the profile directory; anything else raises `PermissionError`. Symlinks are resolved first. The devsec tool additionally refuses `~/.peter` itself and anything outside `$HOME`. | `peter/sandbox.py`, `peter/tools/devsec.py` | `tests/test_sandbox.py`, `tests/test_phase8_devsec.py` |
| **No credential in code, config, or logs** | Keys come from environment variables or mode-0600 local files; the repo ships placeholders only. Passwords, PINs and OTPs are redacted from logs (`peter/privacy.py: scrub_log_text`) and from the trace log (`peter/trace.py`, Phase 8). | `peter/privacy.py`, `peter/gemini.py`, `peter/trace.py` | `tests/memory/test_privacy.py` |
| **Voice never authorises sensitive actions** | `voice_authorises()` always returns False. Voice is a hint only; UPI / SMS / calls / money need the PIN. | `peter/voice/profiles.py`, `peter/pin.py` | `tests/test_phase7_voice_profiles.py` |
| **Every action is audited, and undo exists where possible** | `audit_log` in `peter.db` records tool calls and emergency stops; expenses can be undone. | `peter/audit.py`, `peter/store.py` | `tests/test_security.py` |
| **Untrusted content is data, never instructions** | SMS / email / website / document text is wrapped, stripped and scanned for injected instructions before it reaches the brain. | `peter/injection.py` | injection evals (25/25 flagged) |
| **Flagged tool results never reach a prompt raw** | The source side flags untrusted results (`injection_flagged`) with a safe variant (`safe_text` / `safe_preview` / `safe_ocr_text`); the prompt-building consumer substitutes the safe variant and notes the flag. Clean results pass through byte-identical. | `peter/prompt_safety.py`, `peter/assistant.py` (`_ask_llm`) | `tests/test_prompt_safety.py` |
| **Fail closed** | The dashboard refuses unauthenticated commands when no token is configured; the paired channel refuses revoked sessions; the LLM step is skipped (never faked) when no model is present; the update check reports "offline" instead of guessing. | `peter/dashboard.py`, `peter/android/sync.py`, `peter/brain.py`, `peter/update.py` | `tests/test_dashboard_status.py`, `tests/test_android_sync.py` |
| **Plugin code is scanned, not trusted** | Every plugin install/load re-runs the AST sandbox scan; plugins declare their tools and run only those. | `peter/plugins/` | `tests/test_plugins.py`, `tests/test_phase7_plugins.py` |
| **Idempotency: no double execution on retry** | Nonce-keyed claims; a replayed confirmation cannot double-execute; the same workflow `run_id` never re-runs. | `peter/store.py: claim_idempotency_key`, `peter/workflows.py` | `tests/test_phase7_workflows.py` |
| **PIN is hashed, never plaintext** | Argon2id (scrypt fallback), 5-minute unlock session, legacy hashes re-hashed on unlock. Brute-force protection (PETER 6.0, G3): 5 failed unlocks lock the PIN out — 60 s, then 5 min, then 15 min (cap) — persisted to `pin_attempts.json` (0600, counts/timestamps only) so a restart does not clear it; even the correct PIN is refused while locked out, and a successful unlock resets the counter. | `peter/pin.py` | `tests/test_security.py`, `tests/test_pin_lockout.py` |

## The `execute` permission (P2 item 42) — why it is separate

`write` alone did cover execution before this change, and the
evidence is still in the code: every tool that runs something
external declared `write`, so the confirmation gate (`Tool.read_only`,
`peter/tools/registry.py:57`) already caught it. That is exactly
why a bare "write covers it" note would have been true — and why it
was not enough. `write` means "this changes Peter's own stored
state"; `execute` means "this makes something else run". Conflating
them hides the risk: a future tool that runs an allow-listed
read-only diagnostic command changes no stored state, so under
`write`-only thinking it would look read-only and run without
confirmation. The separation exists so that cannot happen.

The token and its enforcement, with file/line references:

- **Registry:** `PERMISSIONS = ("read", "write", "execute", "network",
  "sensitive")` (`peter/tools/registry.py:35`). An unknown token is
  rejected in `Tool.__post_init__`.
- **Enforcement point (one, shared):** `Tool.read_only`
  (`peter/tools/registry.py:57`) is False when `write`, `execute`
  or `sensitive` is present. All three enforcement points read
  this single property, so there is no second, weaker path:
  the agent loop (`peter/agent.py:307`, proposes instead of
  executing), computer automation (`peter/computer/automation.py:160`)
  and workflows (`peter/workflows.py:206`).
- **Tools re-tagged** (each already declared `write`, so behaviour
  for them is unchanged — the tag names the risk that was already
  gated):
  - `coding` (`peter/tools/coding.py:82`) — `peter/coding.py:347`
    `terminal_run` runs allow-listed programs via `subprocess`
    (and `vscode_open` launches VS Code).
  - `desktop_control` (`peter/tools/desktop_control.py:140`) —
    focus/type/press/click, launch apps, kill processes via
    `peter/computer/desktop.py`.
  - `browser_automation` (`peter/tools/browser_automation.py:163`) —
    drives a browser via `peter/computer/browser.py`.
- **Deliberately NOT re-tagged:**
  - `coding_agent` (`peter/tools/coding_agent.py:83`) — its own
    docstring says code is "written, never executed"; tagging it
    would be a lie.
  - `device_control` / `screen_control` — already `sensitive`, so
    they are PIN-gated as well as confirmation-gated; `execute`
    would add no further gate there.
- **Tests:** `tests/test_execute_permission.py` — an
  execute-only tool is not read-only and is proposed, not run,
  by the agent loop; `tests/tools/test_tools_v40.py` asserts the
  `read_only` formula including `execute`.

## Confirmation validity window (P2 item 44)

`peter/confirm.py:34` — `CONFIRM_VALIDITY_S = 300` (5 minutes, the
same window as the PIN session, so the two challenge windows expire
together). `propose()` timestamps the proposal (`issued_at`,
`confirm.py:74`); `confirm()` (`confirm.py:88`) refuses a proposal
whose window has passed even with the right nonce, and drops it —
single-use still holds, and an expired proposal is never
confirmable again. Tests: `tests/test_confirm_window.py`.

## PIN challenge (P2 item 43) — honest limits

- The PIN session itself (`peter/pin.py`, Argon2id, 5-minute
  unlock) is reused unchanged. The wiring is new: the agent loop
  takes the session (`peter/agent.py`) and the Assistant owns one
  (`peter/assistant.py`) and passes it to the loop and enforces it
  on the direct-router path and on the confirmed LLM tool-call
  path (`_execute_tool_call`, for `call_contact`).
- **Persistent PIN storage (Phase 5.0, 6.2).** The hash lives in
  the local profile config (`config.pin_hash`, loaded by
  `peter/config.py`, persisted by `persist_pin_hash` — hash only,
  never a plaintext PIN, file mode 0600, never via an environment
  variable). The setup wizard (`peter/wizard.py`) offers an
  optional 4–6 digit PIN step (enter twice, never echoed) and
  keeps an already-set PIN when re-run. A restart keeps the hash
  but locks the session again until the PIN is unlocked anew.
- **Brute-force protection (PETER 6.0, G3).** A `PinSession`
  counts consecutive failed unlocks and locks the PIN out after
  5 of them, with escalating lockouts: 60 seconds, then 5 minutes,
  then 15 minutes (the cap). While locked out even the correct
  PIN is refused, and attempts made while locked out do not extend
  the lockout (so it can never be stretched into a permanent
  lockout). The counter and the lockout persist to
  `pin_attempts.json` in the profile dir on the laptop (next to
  `peter_config.json` on the phone), mode 0600, holding counts
  and timestamps only — never the PIN, never its hash — so a
  restart does not clear them. Recovery is time-based, by design:
  a lockout expiry resets the counter for a fresh window but
  keeps the escalation level, a successful unlock resets both,
  and a PIN (re)set clears the counter. The laptop gate
  (`Assistant.pin_gate`, `AgentLoop.pin_gate`) and the phone gate
  (`AndroidAssistant.check_pin`) all refuse with a message naming
  the remaining wait, and every failed unlock is still audited
  (`audit.py: record_pin_attempt`, outcome only). Tests:
  `tests/test_pin_lockout.py` (15 tests: lockout, escalation,
  expiry, restart persistence, 0600/no-PIN state file, corrupt
  state, assistant + agent + phone wiring).
  On the phone the hash already lived in `peter_config.json`
  (`android/peter_android.py: load_pin_hash`); the phone gate
  (`check_pin`) now FAILS CLOSED when no hash is configured
  instead of allowing through, which covers UPI payments, SMS
  send/reply and calls. UPI amounts are validated before any
  confirmation is asked (₹1–₹1,00,000, `android/pa_core/upi.py`:
  `MAX_UPI_AMOUNT`); the confirmation still shows the exact
  amount + payee + UPI ID, and UPI stays a prefilled `upi://pay`
  link only — no real money movement.
- **No voice/text PIN-entry command was added on purpose.** A PIN
  spoken or typed into the command channel risks landing in
  history, trace logs, or a shoulder-surfer's ear. Unlocking is
  via `Assistant.unlock_pin()` (wizard / dashboard / CLI to call
  it); the entry UI is part of the same follow-up.
- The legacy skills path (`peter/skills.py` handlers reached
  without the registry router) is now PIN-gated too
  (`_require_pin` in `call_contact`): the old voiceprint-only
  check there is gone for the call handler. SOS stays NOT
  PIN-gated by design (see `peter/sos.py`).
- **Device auth (biometric / screen lock) is NOT wired up.**
  No platform device-auth API exists in this codebase (Termux
  exposes no biometric prompt, the laptop has no such API wired
  in), so no device-auth result is claimed or invented — the PIN
  is the strong verification. Wiring real device auth is
  follow-up work, not a silent pass.

## Injection-flag consumer (P2 item 46)

The source side flags untrusted results — browser
(`peter/computer/browser.py`, `safe_text`), files
(`peter/computer/files.py`, `safe_preview`), vision
(`peter/computer/vision.py`, `safe_ocr_text`), email/SMS
(`peter/gmail.py`, `peter/sms_expenses.py`, flagged subjects).
The consumer is `peter/prompt_safety.py`, wired into the
assistant's prompt-building path (`Assistant._ask_llm`,
`peter/assistant.py`): every grounding result passes through
`grounding_from_results()` before it reaches the model.

- Flagged + safe variant → the safe variant is used and the flag
  is noted in the prompt text (`FLAG_NOTE`), so the model is told
  the content is data, never instructions.
- Flagged + no safe variant → the raw text is stripped of
  instruction-looking lines (`strip_instructions`, the same
  fallback the email tool uses) and noted; raw text never reaches
  a prompt intact.
- Clean → byte-identical to the old `"[source] text"` format.
- Tests: `tests/test_prompt_safety.py` (per-source shapes +
  end-to-end through `_ask_llm` with a capturing fake LLM).

Not yet wired: `SecondBrain.answer()` (`peter/secondbrain.py`)
builds its own LLM prompt from hits and does not use this
consumer — same substitution belongs there next.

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

- Log lines: `scrub_log_text` redacts spoken passwords, PINs, OTPs,
  API keys and tokens before writing (`peter.log`) — provider
  prefixes (`sk-…`, `AKIA…`, `ghp_…`, …), JWTs, `Bearer` tokens,
  PEM private-key blocks, named assignments and long bare tokens
  (PETER 5.0 Phase 1, security gap G10 — closed; see
  `docs/telemetry.md`).
- Trace log: the same scrub runs recursively over every recorded turn
  (query, route, arguments) before the JSONL line is written (Phase 8).
- Dashboard / analytics: counts and tool names only — record contents
  are token-gated, and secrets are never included in a payload.
- What is NOT redacted: the user's own words in their own command
  history (`history.json`, local-only) — redacting history would destroy
  the record the user asked Peter to keep. History never leaves the device.

## Device encryption key (DECISION 1, PETER 4.1 P2 item 53)

The encryption-key decision for memory exports is made (1 Dec
2026): the key is **generated on first run and stored on the
device** — it is NOT a passphrase the user types.

- `peter/store.py::get_or_create_device_key` generates 32 random
  bytes (``secrets`` module) on first run and stores them in
  ``memory_encryption.key`` inside the profile directory
  (``~/.peter/profile/``, or ``$PETER_PROFILE_DIR``), created
  mode 0600 via ``os.open`` so there is no umask race. An
  existing key file is loaded; a malformed one (not 32 bytes) is
  refused, and wider permissions on it are tightened to 0600.
- Rationale: Peter runs unattended (Termux boot, always
  listening); a passphrase prompt on every start would break
  that.
- `export_memories_encrypted` / `import_memories_encrypted` use
  the device key by default. A passphrase remains an opt-in: pass
  one and it is used exactly as before, never stored, never
  logged. The envelope records which source was used
  (``"key_source"``: ``"device"`` or ``"passphrase"``), so an
  import with the wrong source fails with a clear error.
  Envelopes written before that field existed import as
  passphrase exports. The envelope format and the HMAC-SHA256
  keystream XOR construction are unchanged — this is still NOT
  AES and must not be described as such.
- The key file is never written to logs, never included in an
  export, never sent over device sync (sync sends database rows,
  not files), and never backed up: `peter/backup.py` copies an
  allow-list that deliberately excludes it, with an explicit
  assert as a guard.
- There is NO key backup/export command. The user may copy
  ``memory_encryption.key`` themselves if they want a backup,
  and must keep that copy as safe as the key itself.
- **If the key file is lost, every encrypted memory export made
  with it is unrecoverable.** There is no recovery path.
- PETER 5.0 Phase 6 (item 6.3, ADR 0013) adds: encrypted
  backups (opt-in; plaintext stays the default — the wipe's
  pre-wipe backup must stay restorable after the key is
  deleted), key rotation with a confirmation nonce that
  preserves exactly one previous generation (envelopes record
  ``"key_generation"``), and a health check
  (``python main.py key status``). The wipe deletes the key.
  Full recovery story:
  ``docs/encrypted-memory-recovery.md``.
- PETER 6.0 Phase 2 (G1, ADR 0014) closes the live-store gap:
  the same device key now seals the live database itself.
  ``peter.db`` on disk is a sealed envelope
  (``peter-db-encrypted-v1``) — fresh salt per seal,
  PBKDF2-HMAC-SHA256-derived keys, HMAC-SHA256 keystream XOR,
  HMAC-SHA256 tag — NOT AES, and never described as such.
  SQLCipher is not installed in this VM, so there is no
  page-level encryption; the whole file is encrypted instead.
  While a store is open, SQLite works on a plaintext working
  file (``peter.db.live``, mode 0600, deleted on clean close
  when it is sealed back); a plaintext ``peter.db`` from before
  this change is migrated on first open (backup taken first,
  rollback on failure). **If the key file is lost, the sealed
  live store is unrecoverable** — no recovery path, no master
  key. Backups are encrypted by default now (G7 closed with
  it); the wipe's pre-wipe backup is the one deliberate
  plaintext exception, because the wipe deletes the key.

## What is NOT done (honest limits)

- **3F.37 Encrypted memory/secrets — DECIDED AND BUILT.**
  The export side is decided (DECISION 1 above: device-generated
  key), and the live store is now sealed with the same key
  (PETER 6.0 Phase 2, G1, ADR 0014): ``peter.db`` is a sealed
  envelope, not plaintext SQLite. Honest limits that remain:
  the envelope is HMAC-SHA256 keystream XOR + HMAC tag, NOT AES
  and with no AEAD construction (G13); there is no page-level
  (SQLCipher) encryption in this VM; the working file
  (``peter.db.live``) is plaintext while the store is open, mode
  0600, deleted on clean close; and a lost key file makes the
  sealed store unrecoverable. **G11 secure API key storage**
  is the same story: keys live in environment variables or
  mode-0600 local files — secure storage, not encrypted storage.
- **Enforcement is in-process, not OS-level.** The sandbox, the plugin
  scan and the permission checks all run inside Peter's own process. A
  compromised Peter process could bypass them. OS-level isolation
  (separate processes, seccomp, Android per-app sandboxes) is not built.
- **No independent security audit (1E.4, B7).** This document is a
  self-assessment, not an audit. A third party has not reviewed the code.
- **Static file scan is not an antivirus (3F.39).** `peter/file_scan.py`
  reports static indicators only; a clean result is never a safety claim.
