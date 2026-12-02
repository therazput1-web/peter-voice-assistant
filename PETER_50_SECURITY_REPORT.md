# PETER 5.0 — Phase 0 Security Report

**Date:** 1 December 2026
**Scope:** Working copy at `/home/hatch/workspace/github-projects/jarvis-voice-assistant/` (PETER voice assistant, v4.1 / v41 tracker baseline, Phase 0 audit input for PETER 5.0)
**Method:** Read-only audit of the working copy — source review of the security-relevant modules, the security architecture documentation, and a read-only grep secrets scan. No code was executed against live services, no real network scan was run, and no git commands were used. Gitignored local-only files were not opened. The sample user in any example is fictional ("Alex"). No personal data is included in this report.
**Status:** Self-assessment, not an independent security audit (see §2 and §4).

---

## 1. Controls by area

### 1.1 Store / encrypted memory — `peter/store.py`

- SQLite store (`peter.db`), WAL mode, `PRAGMA foreign_keys=ON`, per-thread connections, 30 s timeout, schema v4.
- `integrity_check` / `wal_checkpoint` helpers, and a corruption-recovery path (`peter/reliability.py`).
- Audit log with a SHA-256 hash chain (`verify_audit_chain`, genesis anchor): detects tampering, deletion, and reordering; it cannot prevent them. Pre-chain legacy rows are unchained.
- Encrypted memory export:
  - PBKDF2-HMAC-SHA256, 200,000 iterations.
  - 64-byte derived key split into separate encrypt + MAC keys.
  - Fresh random 16-byte salt per export.
  - HMAC tag verified **before** any import.
  - Envelope marker `peter-memories-encrypted-v1`, with `key_source` (`device` / `passphrase`).
  - Output file mode `0600`.
- Device key (ADR 0012, Decision 1, 1 Dec 2026): 32 random bytes from `secrets`, generated on first run, stored as `memory_encryption.key` in the profile directory, created mode `0600` via `os.open`; a malformed key is refused and wider permissions are tightened.
- Passphrase path remains opt-in and is never stored or logged.
- The key is never logged, never included in exports, never synced, and never backed up.

**Gaps (see §2):** the export encryption is **not AES** — it is HMAC-SHA256 keystream XOR + HMAC tag, stdlib-only; it must never be described as AES. Keystream reuse would occur if a (key, salt) pair were ever reused; this is mitigated only by the fresh random salt per export. There is no AEAD construction. The live database is **not** encrypted at rest (v41 item 37, BLOCKED): `peter.db` is plaintext SQLite; protection is file permissions only, and `PeterStore` never sets an explicit mode on `peter.db` itself. No device-key backup, export, or rotation mechanism exists; if `memory_encryption.key` is lost, every encrypted export made with it is unrecoverable. The wipe hole is fixed (`peter/routine.py::wipe_data` now deletes `peter.db`, `-wal`/`-shm`, and every store under the profile directory), **but** wipe takes a backup first by default into a sibling `backups/` directory outside the profile directory and never deletes backups — so after a wipe a plaintext copy still exists in the backup location until the user deletes it. `notes.txt` / `timetable.json` survive wipe by design.

### 1.2 PIN — `peter/pin.py`

- Salted memory-hard hashing: Argon2id (t=2, m=65536, p=1) when `argon2-cffi` is installed, otherwise stdlib scrypt (n=2^14, r=8, p=1).
- 16-byte random salt; versioned `$argon2id$` / `$scrypt$` format; constant-time comparison.
- Legacy unsalted SHA-256 hashes are still accepted but flagged by `needs_rehash` and re-hashed on successful unlock.
- `PinSession` 5-minute unlock timeout.
- Byte-identical copy at `android/pa_core/pin.py`.
- Voice never authorises sensitive actions (`voice_authorises()` always returns `False`).

**Gaps (see §2):** no brute-force protection anywhere — no attempt counting, lockout, or delay in `pin.py` or its callers; only the 5-minute session timeout. A 4–6 digit PIN space is small, so hash strength is the only defence. No persistent PIN storage — the gate is inactive in production (`Assistant.set_pin` holds the hash in memory only; a restart forgets it). `docs/security-architecture.md` states this explicitly: "no PIN is configured in production, so the gate is inactive there and the nonce confirmation remains the gate — the wiring is real and tested, the activation awaits setup." No voice/text PIN-entry command exists by design. Legacy unsalted SHA-256 hashes remain valid until the user next unlocks. The legacy skills path (`peter/skills.py` handlers reached without the registry router) still relies on voiceprint-only checks; the PIN gate covers only registry-tool paths.

### 1.3 Nmap / defensive network scan — `peter/devsec/nmap_scan.py`

Three gates, in order:

1. **Per-use confirmation** — `scan_network` refuses unless `confirmed=True`; the voice tool only proposes, and confirmed execution happens in `Assistant._execute_tool_call` (`network_scan` action) via the nonce flow (`yes <nonce>`).
2. **Target validation before any network activity** — only loopback, RFC1918 private, and link-local IPv4, plus `::1`. Public IPs, hostnames resolving to any public IP, CIDR, ports, and URLs are all rejected. An explicit allow-list is used (deliberately not `ip.is_private`).
3. **Defensive only** — TCP connect discovery on 16 common ports; no exploitation, payloads, or scripts. Nmap argv is `-sT -Pn -p ... --open -oG -`, with a `FORBIDDEN_NMAP_FLAGS` set (`-sV`, `-sC`, `--script`, `-A`, `-O`, `-sU`, etc.). Pure-Python socket fallback when nmap is absent. The target is passed as a single argv element, never `shell=True`. The socket fallback reads up to 128 bytes of banner per open port (service-volunteered data only).

**Gaps (see §2):** no real scan has ever run from this VM (not on the user's LAN) and none is claimed; per-use go-ahead is needed each time (v41 items 168–169). Tracker note: `docs/v41-tracker.md` row 168 still says Nmap is "explicitly not built" — stale relative to the working copy (`peter/devsec/nmap_scan.py` exists and is wired); the tracker should be updated, not the code.

### 1.4 Prompt safety — `peter/prompt_safety.py`

- Every grounding result passes through `grounding_from_results()` in `Assistant._ask_llm`:
  - Flagged result + safe variant → safe variant used, with an explicit `FLAG_NOTE` telling the model it is data, never instructions.
  - Flagged + no safe variant → raw text stripped of instruction-looking lines.
  - Both missing → explicit `[content withheld]` marker, never a silent gap.
  - Clean results pass through byte-identical.

**Gap (see §2):** `SecondBrain.answer()` (`peter/secondbrain.py`) builds its own LLM prompt from hits and does **not** use this consumer — documented in `docs/security-architecture.md` as the next wiring job.

### 1.5 Injection defence — `peter/injection.py`

- Deterministic, narrow regex set (~27 patterns): ignore/disregard/forget instructions, role hijack, jailbreak, override/bypass, "do not tell the user", exfiltration of password/OTP/PIN/money, delete/wipe/format, disable PIN/security, auto-approve.
- `wrap_untrusted` delimits untrusted text with explicit source-labelled markers; `strip_instructions` drops matching lines; `sanitize_untrusted` does both.
- Documented eval: 25/25 flagged.

**Limits (see §2):** line-based regex only — multi-line, obfuscated, encoded, or non-English/Hinglish injections that do not match a pattern will pass. Patterns are deliberately narrow so legitimate prose is not mangled. This is a stated design trade-off, not a verified bypass.

### 1.6 Privacy — `peter/privacy.py`

- `scrub_log_text` redacts spoken passwords, PINs, and OTPs.
- `write_private_file` / `write_private_json` / `ensure_private` enforce mode `0600`.
- `scan_text_for_secrets` is the repo audit used by tests (flags secret assignments, non-placeholder 10-digit numbers, long bare tokens; allowlists placeholders `9876543210`/`1234567890` and 64-hex SHA-256 PIN hashes).
- Retention policy with conservative defaults: nothing deleted by age unless configured; audit purge is opt-in only.

**Gaps (see §2):** `scrub_log_text` covers only password/PIN/OTP patterns — API keys and tokens are **not** scrubbed from logs. Command history (`history.json`) is deliberately **not** redacted (local-only by design, never leaves the device).

### 1.7 Backup — `peter/backup.py`

- Snapshot of `peter.db` (+ `-wal`/`-shm`) and allow-listed profile files (`config.json`, `knowledge.json`) into a timestamped directory with a SHA-256 manifest.
- `verify_backup` recomputes hashes and refuses restore on any mismatch; restore replaces live files only after verification.
- Scheduled daily backup (`DurableScheduler`, checkpoint-first).
- The device encryption key is never backed up — excluded from the allow-list with an explicit assert guard.

**Gap (see §2):** backups are plaintext copies of the (unencrypted) database — integrity is protected (SHA-256 manifest), confidentiality is not.

---

## 2. Gaps and open decisions

Consolidated from §1 and the cross-cutting findings. Severity is the auditor's judgement on the reviewed controls; "owner" is who must act or decide.

| # | Gap / open decision | Severity | Owner |
|---|---|---|---|
| G1 | Live database not encrypted at rest (v41 item 37, BLOCKED): `peter.db` is plaintext SQLite; protection is file permissions only, and `PeterStore` never sets an explicit mode on `peter.db`. Encrypting the live store needs a user-held key + key-loss story. | High | User (key decision) |
| G2 | PIN gate inactive in production: no persistent PIN storage (`Assistant.set_pin` is memory-only; a restart forgets it). Activation awaits setup. | High | User (setup decision) / Maintainer (persistent storage) |
| G3 | No PIN brute-force protection: no attempt counting, lockout, or delay in `pin.py` or its callers; only the 5-minute session timeout. A 4–6 digit PIN space is small, so hash strength is the only defence. | High | Maintainer |
| G4 | No independent security audit (v40 item 1E.4 / v41 item 52). The architecture doc is a self-assessment, explicitly not an audit. | High | User (engage third-party auditor) |
| G5 | No device-key backup, export, or rotation mechanism; if `memory_encryption.key` is lost, every encrypted export made with it is unrecoverable. Key-loss policy is a user decision (v41 items 38–39, BLOCKED). | High | User (policy decision) / Maintainer (mechanism) |
| G6 | Wipe leaves a plaintext backup behind: `wipe_data` backs up first by default into a sibling `backups/` directory outside the profile directory and never deletes backups. After a wipe, a plaintext copy still exists there until the user deletes it. | High | Maintainer (wipe should delete / warn about backups) / User (delete backups) |
| G7 | Backups are plaintext copies of the unencrypted database: integrity is protected (SHA-256 manifest), confidentiality is not. | Medium | Maintainer (follows G1) |
| G8 | `SecondBrain.answer()` (`peter/secondbrain.py`) does not use the prompt-safety consumer (`peter/prompt_safety.py`); it builds its own LLM prompt from hits. Documented as the next wiring job. | Medium | Maintainer |
| G9 | Injection defence is line-based regex only (~27 patterns): multi-line, obfuscated, encoded, or non-English/Hinglish injections that do not match a pattern will pass. Stated design trade-off, not a verified bypass. | Medium | Maintainer |
| G10 | `scrub_log_text` does not scrub API keys or tokens from logs (password/PIN/OTP patterns only). | Medium | Maintainer |
| G11 | Legacy unsalted SHA-256 PIN hashes remain valid until the user next unlocks (then re-hashed via `needs_rehash`). | Medium | User (unlock to re-hash) |
| G12 | Legacy skills path (`peter/skills.py` handlers reached without the registry router) still relies on voiceprint-only checks; the PIN gate covers only registry-tool paths. | Medium | Maintainer |
| G13 | Export encryption is not AES and has no AEAD construction: HMAC-SHA256 keystream XOR + HMAC tag, stdlib-only. Keystream reuse would occur if a (key, salt) pair were ever reused; mitigated only by the fresh random salt per export. Must never be described as AES. | Medium | Maintainer (document accurately; AEAD is a future design decision) |
| G14 | Plugin sandbox is cooperative, in-process isolation, not OS-level; a compromised Peter process could bypass it. | Medium | Maintainer |
| G15 | Docs disagree on plugin signing: the P7 roadmap claims HMAC-SHA256 plugin signing shipped and verified, while `SECURITY.md` still says plugins are "not signed or verified" — needs reconciling in Phase 6. | Medium | Maintainer (docs) |
| G16 | Audit-log hash chain detects tampering, deletion, and reordering but cannot prevent them; pre-chain legacy rows are unchained. | Low | Maintainer |
| G17 | Command history (`history.json`) is deliberately not redacted (local-only by design, never leaves the device). | Low | — (design decision; no action) |
| G18 | `notes.txt` / `timetable.json` survive wipe by design. | Low | — (design decision; no action) |
| G19 | Static file scan (`peter/file_scan.py`) is static indicators only — never an antivirus claim. | Low | Maintainer (wording) |
| G20 | API keys live in env vars or mode-0600 local files — secure storage, not encrypted storage. | Low | User (key hygiene) |
| G21 | Tracker staleness: `docs/v41-tracker.md` row 168 still says Nmap is "explicitly not built", while `peter/devsec/nmap_scan.py` exists and is wired. The tracker should be updated, not the code. | Low | Maintainer (docs) |

---

## 3. Secrets-scan result

Read-only grep of the working copy, excluding `__pycache__` / `.pytest_cache` / `.ruff_cache` / `.github` / `*.pyc`. Gitignored local-only files were excluded from content reporting (their contents were not opened).

- **PNR:** zero hits anywhere, including gitignored files.
- **Real emails:** zero (only placeholders in docs/tests).
- **API keys / tokens:** zero real values (only test fixtures with obviously fake values).
- **Phone numbers:** zero non-placeholder 10-digit numbers in repo files.
- **Local-only files:** confirmed gitignored. `.gitignore` lists `my_info_private.json`, `history.json`, `config.json`, `knowledge.json`, `my_train.json`, `*.key`, `*.pem`, `*.env`, `gmail_creds.json`, `telegram_token.txt`, `youtube_key.txt`, `dashboard_token`, and others. `my_info_private.json` (115 bytes) and `history.json` exist in this working copy and are gitignored — contents were **not** opened.
- The repo test `test_local_only_files_are_gitignored` asserts every local-only name is in `.gitignore`.

**Result:** no real secret, PNR, email, or phone number was found in the reviewed repo files.

---

## 4. Blockers

Security-relevant items blocked on the user or a third party — no code change can close them alone:

1. **Independent security audit** — needs a third-party auditor; the user engages one (v40 item 1E.4 / v41 item 52).
2. **Live-store encryption at rest (item 37)** — needs the user's key decision (user-held key + key-loss story).
3. **Device-key backup / export / rotation** — no mechanism exists; key-loss policy is a user decision (v41 items 38–39, BLOCKED).
4. **Nmap per-use go-ahead (items 168–169)** — the user's go-ahead each time; no real scan has ever run from this VM.
5. **Official Google OAuth (Calendar / Drive / Gmail)** — wiring done and mock-tested, but `available()` stays `False` until the user supplies their own OAuth client credentials and completes sign-in; no live Google call has been made.

---

## 5. Verdict

No critical exploitable flaw was found in the reviewed controls. The controls that exist are implemented as documented: salted memory-hard PIN hashing with constant-time comparison, a three-gate defensive-only Nmap path, prompt-safety consumption on the main LLM path, deterministic injection delimiting/stripping with a 25/25 documented eval, log scrubbing for password/PIN/OTP, mode-0600 private files, hash-chained audit logging, and manifest-verified backups that never include the device encryption key. The secrets scan found zero real secrets, PNRs, emails, or phone numbers in repo files, and local-only files are gitignored with a test asserting that.

The open items are the known gaps listed in §2, led by:

- **live-database encryption at rest** (G1) — the database is plaintext; protection is file permissions only;
- **PIN brute-force protection and activation** (G2, G3) — the gate is inactive in production and has no attempt counting, lockout, or delay;
- **the missing independent audit** (G4) — this report is a self-assessment, explicitly not an audit;
- **device-key loss** (G5) and **wipe leaving a plaintext backup** (G6);
- **SecondBrain prompt-safety wiring** (G8) and the **plugin-signing doc discrepancy** (G15) as the next Phase 6 reconciliations.

PETER 5.0 Phase 0 recommendation: close or explicitly accept G1–G6 with the user's decisions recorded, wire G8, and reconcile G15, before treating the security posture as production-ready. The export encryption must continue to be described accurately as HMAC-SHA256 keystream XOR + HMAC tag — never as AES.

## 6. Phase 1 update (1 Dec 2026)

- **G10 CLOSED.** `scrub_log_text` (`peter/privacy.py`) now also redacts API keys and tokens: provider-prefix keys (`sk-…`, `AKIA…`, `ghp_/gho_`, `github_pat_`, `xox…`, `AIza…`, `hf_…`, `SG.…`, `npm_…`), JWTs, `Bearer <token>`, PEM private-key blocks, named assignments (quoted and unquoted), and long bare tokens (40+ chars). Tests in `tests/memory/test_privacy.py` prove redaction and non-mangling of legitimate text. Honest limits documented in code and `docs/telemetry.md`: git hashes and URL-path segments are left readable; a secret shaped exactly like ordinary prose cannot be caught.
- **Crash telemetry built (item 1.10).** New `peter/telemetry.py` + `docs/telemetry.md`: opt-in default OFF, local-only storage (`~/.peter/telemetry.jsonl`), consent re-read on every call, no user input recorded, usernames in paths sanitised to `~`, all secrets scrubbed via `scrub_log_text`. Crash-free rate is now measurable (closed sessions only; unknown until 30 closed sessions) — the 99%+ target is NOT MET and no rate is claimed.
- G1–G9, G11–G21: unchanged from Phase 0 (G8 SecondBrain wiring and G15 plugin-signing reconciliation are Phase 6 work; G1/G2/G5 need the user's decisions).

## 7. Phase 6 update (2 Dec 2026)

- **G2 CLOSED.** The PIN gate is now active and fail-closed in production. Two fail-opens were closed: `Config.load()` discarded `pin_hash` (the dataclass had no such field, so `set_pin()` was memory-only) — `pin_hash` is now persisted mode 0600, hash only, never via env var; and Android `check_pin()` returned `True` when no PIN was configured — it now refuses with `pin_not_set`. `Assistant.pin_session` is always present (never `None`); a restart keeps the hash but re-locks the session. The wizard adds an optional 4–6-digit PIN step (never echoed/logged); re-running setup keeps an existing PIN. UPI `upi_pay` refuses ₹0 and amounts over ₹1,00,000 before any confirmation. 26 new tests (`tests/test_p6_upi_sms_pin_gate.py`). SOS still sends with no PIN (by design, unchanged).
- **G12 CLOSED (legacy skills path).** `peter/skills.py::_require_pin()` closes the documented legacy-path bypass: `call_contact` now enforces the PIN (fail closed) before the voice check. The confirmed LLM tool-call path (`_execute_tool_call`) had no `call_contact` branch at all — added, behind the PIN gate (speaks the number only, never dials). Voiceprint alone still authorises nothing (`voice_authorises()` is always False).
- **G3 still OPEN.** No PIN brute-force protection was added in Phase 6 (no attempt counting, lockout, or delay). The gate is now active, so this matters more than before — it is the next hardening job.
- **G5 PARTIALLY CLOSED (rotation mechanism done; key backup/export still absent by design).** Key rotation now exists: nonce-gated (10-min TTL), staged key (`.new`, 0600), old key preserved as `.old` (0600), one previous generation kept, envelopes record `key_generation`. `key status` health check added (exists / 32 bytes / 0600 / round-trip, creates nothing, logs nothing). There is deliberately still NO key backup/export command (ADR 0012 stands); recovery is the user's own manual copy of `memory_encryption.key`, documented in `docs/encrypted-memory-recovery.md` with the plain statement that loss without a copy is unrecoverable. ADR 0013 records the rotation/encrypted-backup decision.
- **G7 PARTIALLY ADDRESSED (encrypted backups available; plaintext still the default).** `create_backup(..., encrypted=True)` seals every snapshot file with the device key (same envelope as memory exports; never described as AES); `verify_backup` checks integrity tags (a tampered file is caught even when its manifest hash is fixed); restore decrypts per file by envelope generation. Plaintext stays the default deliberately: the wipe takes a backup and then deletes the key, so an encrypted pre-wipe backup would be unrecoverable. The key file is never in any backup (allow-list + assert, tested for encrypted backups too).
- **G6 still OPEN.** The wipe still leaves a plaintext backup behind by default (see G7 — the default is deliberate, not an oversight). The user must delete the sibling `backups/` copy themselves after a wipe.
- **G15 CLOSED.** The plugin-signing dispute is reconciled in code: the P7 roadmap claim is TRUE — HMAC-SHA256 signing shipped in 4.1 (`peter/plugins/signing.py`, install = full check, load = manifest check, unsigned warns). `SECURITY.md` and ADR 0010 were wrong and are fixed. Additionally the static scan now covers every `.py` file in a plugin (a helper module loaded via `importlib` that imported `socket` previously loaded unchallenged — now refused at install); manifest validation tightened (permission allow-list, duplicate/wildcard/path guards); version compatibility enforced; install rollback added; marketplace refuses incompatible/unsafe/dangerous packages; strict `require_signed` mode added (opt-in; shipped examples stay unsigned by design). Ed25519 public-key signing and OS-level isolation remain open (G14 unchanged).
- **G1 still OPEN.** Live-DB encryption at rest is untouched (needs the user's key decision, item 37). Backup/export encryption protects copies, not the live store.
- **G8 still OPEN.** SecondBrain prompt-safety wiring was named as Phase 6 work in the Phase 1 update, but it is not in the Phase 6 item list (6.1–6.6) and was not done here — it remains the next wiring job.
- **Google OAuth gaps closed (item 6.4).** Revoked grants are now cleared (`invalid_grant` deletes the token, `reauth_required()` True, `available()` False); one token file per service (was one shared file — a scope leak); scopes documented and pinned by test (Calendar readonly, Drive metadata.readonly + file, Gmail metadata + send — Gmail deliberately uses `metadata`, not `readonly`, so Peter never reads bodies); 429/5xx handling with `Retry-After`, single 401 retry, no retry storm; `GoogleGmailProvider` added (headers-only). Token storage stays mode 0600; tokens never logged. Activation still BLOCKED on the user's OAuth credentials.
- **Accessibility (item 6.1).** Per-app allow-list (WhatsApp/Maps/YouTube) enforced; service-off/timeout/malformed-snapshot failures now named, not silent; bounded retry-then-give-up (3 attempts); `open_app` verifies the foreground. Real-device testing still BLOCKED.
- **Ecosystem (item 6.6).** `docs/ecosystem.md` records the non-negotiable rules for any future smart-home/wearable/car/IoT integration (local-only, per-device opt-in, read-only by default, explicit confirmation + PIN gate for physical actions, voiceprint never sole auth, health data stays on device, fail closed). No hardware, no code — stays BLOCKED.
- G4 (independent audit), G9, G11, G13, G14, G16–G21: unchanged from Phase 0/1.
