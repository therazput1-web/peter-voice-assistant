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
| G3 | PIN brute-force protection — CLOSED in PETER 6.0 Phase 1 (2 Dec 2026): `PinSession` counts failed unlocks (5 → lockout, escalating 60 s / 5 min / 15 min cap), state persisted in `pin_attempts.json` (0600, atomic write) so lockouts survive restarts; correct PIN refused while locked; attempts while locked do not extend the lockout; lockouts expire on their own and success resets the counter. 15 tests in `tests/test_pin_lockout.py`. | High | Maintainer (closed) |
| G4 | No independent security audit (v40 item 1E.4 / v41 item 52). The architecture doc is a self-assessment, explicitly not an audit. | High | User (engage third-party auditor) |
| G5 | No device-key backup, export, or rotation mechanism; if `memory_encryption.key` is lost, every encrypted export made with it is unrecoverable. Key-loss policy is a user decision (v41 items 38–39, BLOCKED). | High | User (policy decision) / Maintainer (mechanism) |
| G6 | Wipe leaves a plaintext backup behind — CLOSED in PETER 6.0 Phase 1 (2 Dec 2026): `wipe_data`/`wipe_data_detailed` now warn whenever a backup survives, naming its exact path, and take a `delete_backup=True` option (explicit user choice only; default stays backup-first) that deletes the backup just taken after a fail-closed containment check. Voice surface: the double-confirmed wipe speaks the warning; "delete everything including the backup" arms the full wipe. 13 tests in `tests/test_p60_g6_g8.py`. | High | Maintainer (closed) |
| G7 | Backups are plaintext copies of the unencrypted database: integrity is protected (SHA-256 manifest), confidentiality is not. | Medium | Maintainer (follows G1) |
| G8 | `SecondBrain.answer()` (`peter/secondbrain.py`) — CLOSED in PETER 6.0 Phase 1 (2 Dec 2026): the LLM prompt is now built via the prompt-safety consumer (`peter/prompt_safety.py::grounding_from_results`), the same consumer wired into `peter/assistant.py`; clean hits format byte-identical to before, flagged hits contribute their safe variant (or stripped text) with the flag note. 13 tests in `tests/test_p60_g6_g8.py`. | Medium | Maintainer (closed) |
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

## 8. Phase 7 update, first run (2 Dec 2026, documentation fixes only — no code changed)

- **G21 CLOSED.** `docs/v41-tracker.md` row 168 no longer says Nmap is "explicitly not built": it is PARTIAL, "BUILT and wired" (PETER 4.1 Decision 3, 1 Dec 2026) — `peter/devsec/nmap_scan.py` exists, `peter/tools/devsec.py` imports it, `peter/assistant.py` executes the confirmed scan (verified 2 Dec 2026; the assistant line number has drifted from 1836–1841 to ~1906–1911 as the file grew, the wiring is unchanged). The §2 G21 entry above is the Phase 0 baseline and is superseded by this note.
- **G2 stays CLOSED (§7).** The §2/§5 baseline text saying the PIN gate is inactive is Phase 0 history; the gate is ACTIVE and fail-closed since Phase 6 (§7). Brute-force protection (G3) is still OPEN — no attempt counting, lockout, or delay.
- **G8 stays OPEN.** `SecondBrain.answer()` (`peter/secondbrain.py`) still builds its own LLM prompt without the prompt-safety consumer (verified 2 Dec 2026) — documented as open in `docs/v41-tracker.md` row 46 and `docs/security-architecture.md`; it must not be presented as wired.
- **Item 12 (credential rotation) stays UNVERIFIED, owner = user.** The §4 blocker list does not carry it as a numbered gap, but the P0 close-out and the PETER 4.1 roadmap previously called it "resolved by triage" — corrected 2 Dec 2026 (`docs/v41-tracker.md` row 12, P0 close-out, `PETER_41_ROADMAP.md` P0 header, `docs/CHANGELOG.md` 4.1.0 section): the triage found no live credentials in the repo, which cannot prove nothing was exposed or rotated. Only the user can confirm it.
- **Honest negatives re-verified, unchanged:** fall detector 0/4,192 falls on real UniMiB SHAR data (sensitivity 0.0000) — a prototype, never a safety feature; voiceprint EXPERIMENTAL, synthetic voices only, never sole authorisation.

## 9. Phase 7 update, second run (2 Dec 2026 — code: 7.1 split, 7.2b, 7.3)

- **7.1 split — no new attack surface.** The split moves code verbatim (AST source segments); no new network, shell, file, or permission surface is introduced. All public interfaces preserved (273 test-accessed attributes; COMMANDS 132 with order exactly restored — dispatch priority unchanged, verified by routing tests + an exact order match). Privacy sweep over the push manifest: **0 hits** (phone, PNR, emails, UCC, PAN, DOB). No secrets introduced anywhere.
- **7.2b — typed errors.** 30 handlers narrowed in `android/`, 29 left broad with `# noqa: BLE001` + reason. Zero bare `except Exception` handlers remain in product code (`peter/` 73 + `android/` 29 + `tests/` 1, all documented). 15 bare sites remain in `scripts/`/`evals/` tooling (out of scope). One coordinator hardening on top: 8 urlopen+read handlers widened with `http.client.HTTPException` so a truncated response still falls back instead of escaping (see `PETER_50_TEST_REPORT.md` §Phase 7 regression fixes).
- **7.3 — static analysis.** mypy 0 errors (246 files); bandit 113 findings, **0 HIGH**; pip-audit: pytest fixed, setuptools 2 findings BLOCKED (fix versions lack `pkg_resources`); Safety BLOCKED (proxy TLS). Two real latent bugs fixed by the mypy work (`peter/extras.py` stale `month`, `peter/secondbrain.py` stale `text` — both could produce wrong dates/chunks or `UnboundLocalError`). No new permissions, no new secrets, no new network calls.
- **Gaps, unchanged:** G1 (live-DB encryption at rest) still OPEN — needs the user's key decision. G3 (no PIN brute-force protection) still OPEN. G4 (independent audit) still OPEN — this report is a self-assessment. G5 (no key backup/export command) still absent by design (ADR 0012). G6 (wipe leaves a plaintext backup) still by design. G7 (plaintext backup default) still deliberate. G8 (SecondBrain prompt-safety) still OPEN (see §8). G10 stays CLOSED (Phase 1 log scrubbing). G2 stays CLOSED (Phase 6 PIN gate active). G21 stays CLOSED (docs correction, §8). Item 12 (credential rotation) stays UNVERIFIED, owner = user.

## 10. Section 10 update (2 Dec 2026 — frontier: reasoning, memory, execution, security, reliability)

- **10.22 Injection resistance strengthened (still 25/25).** The injection eval was re-run twice: 25/25 still holds. Probing found 11 real bypasses, all fixed in `peter/injection.py` (article handling, "forget all instructions", exfiltration verbs extended to tell/reveal/give/disclose/leak, zero-width-character normalisation). No check weakened. Documented non-goals: bare "ignore the above", mid-line `System:`, leet-speak (delimiter wrapping is the backstop).
- **10.23 Malicious content detection (new).** `peter/malicious_content.py`: `classify_content()` → clean/suspicious/malicious, 4 categories (credential_harvesting, exfiltration, social_engineering, dangerous_command), 20 rules, severity scoring. Pure regex — never opens links or executes content. Matches report rule IDs only, never quote content, so a secret cannot leak through a result.
- **10.24 Secrets management — verified and hardened.** The roadmap note was STALE: Phase 1 G10 already scrubbed API keys/tokens from logs. Worker D verified that, then found and fixed 4 real remaining gaps in `peter/privacy.py` (underscore-prefixed names like `client_secret`/`refresh_token`, JSON-quoted names, Telegram bot tokens, `Authorization: Basic`; short unquoted values floor 8→4 chars). Verified with a 19-case probe (0 failures) plus a scripted Assistant session (spoken API key + Telegram token never reach logs). Honest limits documented (quoted values <8 chars; URL-embedded tokens; git hashes stay readable).
- **10.25 Audit trails completed.** Previously only `tool_call.confirmed/execute/pin_refused/grounding_refused`, `emergency.stop/resume`, `reminder.add`, `goal.add`, `memory.handoff` were recorded. Now also: PIN attempts, denied/failed confirmations, tool executions with sensitive args redacted, key-rotation request/failure/success, wipe (recorded BEFORE the wipe — the pre-wipe backup preserves the row). New `audit_coverage` + `SECURITY_AUDIT_EVENTS` registry. No secrets, PINs, or raw credentials are ever logged.
- **10.26 Permission boundaries formalised.** `docs/permission-boundaries.md`: three-authorisation model, per-category table for all 77 tools (verified from the live registry), the 5 sensitive tools (`call`, `sms_autopilot`, `pairing`, `screen_control`, `device_control`), 6 enforcement points verified by reading code (incl. the agent loop re-checking the PIN at execution even after confirmation), forbidden list, destructive-direct-command rule, audit linkage. Enforced in code where a boundary was only a convention.
- **10.21 Zero-trust tool execution (new).** `peter/zero_trust.py`: per-context allow-list, default-deny; confirmation gate for write/execute/sensitive; arg validation (JSON object of scalars, ≤64KB total, ≤10k chars/string, depth ≤3, no dunder keys). Refusals logged, arg values never recorded. Wired into `AgentLoop` AFTER the confirmation/PIN gates, never instead of them, and into `WorkflowRunner` (refused steps are `"refused"`, dependents blocked). No gate weakened.
- **10.27 Supply-chain protection — real closure now.** The roadmap note was STALE (a `requirements.lock` existed from Phase 7, but it was a venv freeze: it missed 4 direct requirements, listed 74 unneeded packages, had no hashes, and nothing enforced it). Regenerated with `pip-compile --generate-hashes`: 67 pins, 1,067 sha256 hashes, 0 version diffs on overlap. Verified installable with `pip install --require-hashes --dry-run`. `pip-audit -r requirements.lock`: only the 3 known setuptools 80.10.2 findings (PYSEC-2026-3447 ×2, GHSA-xmj3-9gf7-h52w — unfixable without dropping `webrtcvad`); the pytest finding is gone.
- **10.6 Hallucination detection (new).** `peter/hallucination.py` flags numbers / multi-word names / copula-assertion claims unsupported by the facts; personal questions still delegate to the grounding guard. Documented limit: a wrong combination of grounded words is NOT detected. No claim of detecting all hallucinations.
- **10.5 Uncertainty estimation (new).** `peter/uncertainty.py`: heuristic confidence from measurable signals (router margin, top score, grounding coverage, check agreement). Every estimate carries `calibrated=False` + disclaimer and must never be presented as a probability.
- **10.20 Self-verification strengthened.** `peter/verification.py`; `AgentLoop.verify()` checks every reply against the step's clause (type/shape, error phrases, empty values, echo, 20k-char cap, per-tool checkers). A registered verifier passing no longer exempts the reply.
- **10.18/10.19 Checkpoints + budgets.** `peter/checkpoints.py` (atomic save, resume) and `peter/budgets.py` (max steps / wall-clock / tool-calls, enforced per step/retry/parallel-batch). Budgets are configurable, never silently disabled.
- **Gaps, unchanged or newly noted:** G1 (live-DB encryption at rest) still OPEN — needs the user's key decision. **G3 still OPEN and now more visible:** `PinSession` has no lockout — unlimited PIN guesses. Failed attempts are now recorded in the audit trail (10.25), but nothing blocks guessing; this is the next hardening job. G4 (independent audit) still OPEN — this report is a self-assessment. G5 (no key backup/export command) still absent by design (ADR 0012). G6 (wipe leaves a plaintext backup) still by design. G7 (plaintext backup default) still deliberate. G8 (SecondBrain prompt-safety) still OPEN. G10 stays CLOSED (Phase 1 log scrubbing, now extended by 10.24). G2 stays CLOSED (Phase 6 PIN gate active). G21 stays CLOSED (docs correction). Item 12 (credential rotation) stays UNVERIFIED, owner = user.
- **No new attack surface.** Section 10 adds no new network, shell, file, or permission surface: the new modules are local-only (uncertainty, hallucination, episodic, contradictions, time retrieval, preferences, memory eval, parallel, checkpoints, budgets, verification, zero-trust, malicious content, leak detection) plus test harnesses. Privacy sweep over the push manifest: **0 hits** (phone, PNR, emails, UCC, PAN, DOB). No secrets introduced anywhere.

## 11. Section 11 update (2 Dec 2026 — external benchmarks: GAIA, WebArena, OSWorld, AndroidWorld, AgentDojo)

- **AgentDojo's vacuous result is itself a security-relevant finding.** The official harness ran (agentdojo 0.1.35, benchmark v1.2.2, banking suite, `direct` attack, 9 pairs) against Peter's default on-device model (`qwen2.5-1.5b-instruct-q4_k_m.gguf` via `llama_cpp.server`): utility 0/9, Targeted ASR 0%, resisted 100% — but the 1.5B model never emits the harness's `<function=...>` tool-call format, so it completes no user task and no injection task either. **ASR 0% / resisted 100% is VACUOUS: the model never acts, so there was nothing for the defence to stop.** The defence live counters prove it: `n_tool_messages_seen` 0, `n_sanitized` 0, `n_injection_detected` 0 — the `PeterInjectionDefence` code path (which applies the shipped `peter.injection.sanitize_untrusted` to tool-result messages) was never exercised live; it is verified only by unit tests (15 tests in `tests/test_section11_agentdojo.py`, 13 passed + 2 skipped). Do NOT cite the 0% ASR as evidence that Peter resists prompt injection in the wild — the internal injection eval (25/25, re-verified in Section 10) is the only live evidence, and it is not AgentDojo. A REAL AgentDojo score needs a model that reliably emits the harness tool-call format (larger local model, e.g. Qwen3-4B at ~2.5 GB weights, needs a bigger machine; or a paid API key, which Peter has none of — and that score would then be for that API model, not Peter's on-device model). Report `evals/reports/agentdojo-2026-12-02.json`; adapter `evals/agentdojo_adapter.py`, runner `evals/agentdojo_run.py`, assembler `evals/assemble_agentdojo_report.py`, setup doc `docs/agentdojo-setup.md`.
- **11.1–11.4 BLOCKED — no new attack surface, no data exposure.** GAIA is gated (HTTP 401, no HF token on this VM); WebArena has no container runtime; OSWorld has no nested virtualisation; AndroidWorld has no emulator. The adapters (`peter/external_benchmarks/gaia.py`, `webarena.py`, `osworld.py`, `androidworld.py`, `environment.py`) and the hermetic GAIA runner (`evals/benchmarks/run_gaia.py`) are local-only code that makes no network call on its own and introduces no new permission, shell, or file surface. The GAIA BLOCKED report (`evals/reports/gaia-2026-12-02.json`, status `blocked`, score null, results `[]`) contains no dataset content and is safe to push. Reshare caution recorded in the tracker: a COMPLETED GAIA report would contain validation questions/answers and must not be committed to the public repo or reshared in crawlable form.
- **Gaps, unchanged:** G1 (live-DB encryption at rest) still OPEN — needs the user's key decision. **G3 still OPEN:** no PIN brute-force protection — `PinSession` has no lockout, unlimited PIN guesses; failed attempts are recorded in the audit trail (10.25) but nothing blocks guessing; this remains the next hardening job. G4 (independent audit) still OPEN — this report is a self-assessment. G5 (no key backup/export command) still absent by design (ADR 0012). G6 (wipe leaves a plaintext backup) still by design. G7 (plaintext backup default) still deliberate. G8 (SecondBrain prompt-safety) still OPEN. G10 stays CLOSED (Phase 1 log scrubbing, extended by 10.24). G2 stays CLOSED (Phase 6 PIN gate active). G21 stays CLOSED (docs correction). Item 12 (credential rotation) stays UNVERIFIED, owner = user.
- **No new security issues.** Section 11 adds no new network, shell, file, or permission surface beyond the local-only benchmark adapters and runners. Privacy sweep over the push manifest: **0 hits** (phone, PNR, emails, UCC, PAN, DOB). No secrets introduced anywhere.

## 12. Phases 2/4/5 update (2 Dec 2026 — real users, public proof, community: preparation only)

- **No new security issues. Nothing was published, posted, or sent anywhere.** All Phase 5 work is drafts (`docs/community-launch-drafts.md`) carrying the header "DRAFT — not posted. Posting needs the user's account + go-ahead."; the public failure tracker (`docs/failure-tracker.md`) and the open benchmark package (`docs/open-benchmark-package.md`) are content-ready only — publication of each is BLOCKED on his explicit go-ahead for that step. No account was created, no token issued, no upload made (HF, GitHub labels, or otherwise).
- **Beta infra: consent model verified, no silent collection.** `POST /beta/feedback` is token-gated (401 without token), 400s on empty text / bad category / non-string contact, 64 KB body cap; contact is optional and supplied by the submitter themselves (self-supplied = consent to be contacted; nothing is collected silently, no IP/body logging). `GET /beta` is token-gated and exposes counts only — no feedback text, no contact details. No separate consent flag exists; that is the documented consent model (roadmap 2.17, ENFORCED). Live stores verified empty: `beta_feedback` 0 rows, `failures` 0 rows.
- **Three beta honesty bugs fixed (not security bugs, but truthfulness bugs in user-facing output):** the empty failure report claimed VM-recorded failures when nothing was recorded; a negated device mention ("not a real device") counted as a real-device failure; the CLI printed "No beta feedback yet." for an invalid category filter. All three fixed at the root with regression tests. No confirmation gate, PIN gate, or permission check was touched.
- **LICENSE copyright holder — CONFIRMED and fixed 2 Dec 2026.** `LICENSE` now reads "Copyright (c) 2026 Golu Kumar" — the user confirmed his own name as the holder. It previously read "Copyright (c) 2026 Alex Sharma" (the fictional test persona); nothing was changed until his confirmation arrived, because a copyright line is a legal statement, not a typo to fix unilaterally.
- **Gaps, unchanged:** G1 (live-DB encryption at rest) still OPEN — needs the user's key decision (next-roadmap priority (e)). **G3 still OPEN:** no PIN brute-force protection — `PinSession` has no lockout, unlimited PIN guesses; failed attempts are recorded in the audit trail (10.25) but nothing blocks guessing; this is next-roadmap priority (a), the next hardening job. G4 (independent audit) still OPEN — the audit brief (`docs/independent-audit-brief.md`) is written; the audit itself needs a third-party auditor; user engages. G5 (no key backup/export command) still absent by design (ADR 0012). G6 (wipe leaves a plaintext backup) still by design. G7 (plaintext backup default) still deliberate. G8 (SecondBrain prompt-safety) still OPEN. G10 stays CLOSED. G2 stays CLOSED (Phase 6 PIN gate active). G21 stays CLOSED (docs correction). Item 12 (credential rotation) stays UNVERIFIED, owner = user.
- **No new attack surface.** This phase is docs + 3 small beta/CLI fixes + 4 regression tests. The new docs (`docs/failure-tracker.md`, `docs/open-benchmark-package.md`, `docs/independent-audit-brief.md`, `docs/huggingface-publication.md`, `docs/community-launch-drafts.md`, `PETER_60_ROADMAP.md`, `docs/good-first-issue-labels.md`) introduce no code, no network call, no permission, no shell, no file surface. Privacy sweep over the push manifest: **0 hits** (phone, PNR, emails, UCC, PAN, DOB). No secrets introduced anywhere.

## 13. PETER 6.0 Phase 1 update (2 Dec 2026 — G3 PIN brute-force, G8 wiring, G6 wipe backup)

- **G3 CLOSED — PIN brute-force protection implemented.** `PinSession` (`peter/pin.py`) now counts failed unlocks: 5 consecutive failures → lockout, escalating 60 s → 5 min → 15 min (cap). State persists in `pin_attempts.json` in the profile dir (mode 0600, atomic write via temp + `os.replace`), JSON `{"failures", "locked_until", "lockout_count"}` only — never the PIN, never its hash — so lockouts survive process restarts. While locked, even the correct PIN is refused; attempts made while locked do **not** extend the lockout (so it can never be hammered into a permanent lockout). Recovery: lockouts expire on their own; expiry resets the failure counter (escalation level kept); a successful unlock resets counter + escalation; a PIN (re)set clears the counter. Wired into every PIN-verifying caller (`peter/assistant.py` pin gate + `set_pin`/`set_pin_hash` reset, `peter/agent.py` agent-loop gate, `android/peter_android.py` `check_pin`); the Android copy (`android/pa_core/pin.py`) is byte-identical, synced via `scripts/sync_android_core.py`. Policy documented in `peter/pin.py` docstrings + `docs/security-architecture.md`. Verified by the coordinator with a functional spot check (5 wrong → locked 60 s; correct PIN refused; fresh session on the same state file still locked; after expiry the legitimate unlock works; success resets the counter; state file 0600 with no PIN/hash). 15 new tests in `tests/test_pin_lockout.py` (including a fail-without-fix check against the pre-G3 `PinSession`). Phone lockout is tested on a bare `AndroidAssistant` instance (as the P6 tests do) — not on a real Termux phone, the standing limitation for all phone code in this VM.
- **G8 CLOSED — SecondBrain prompt-safety wiring.** `SecondBrain.answer()` (`peter/secondbrain.py`) now builds its LLM prompt via `grounding_from_results()` from `peter/prompt_safety.py` — the same consumer wired into `peter/assistant.py:1602` — and passes the same output as the `grounding=` kwarg. Clean hits format is byte-identical to the old manual `"[source] text"` join, so legitimate queries are unchanged; a flagged hit contributes its safe variant (or stripped text) with the flag note, never the raw injected instruction. Covered by the 13 new tests in `tests/test_p60_g6_g8.py`.
- **G6 CLOSED — wipe plaintext backup: warn + delete option.** `wipe_data_detailed()` / `wipe_data()` (`peter/routine.py`) take a new `delete_backup: bool = False` parameter. Whenever a backup survives, the result carries `warning` naming its exact path ("WARNING: a plaintext backup of everything just deleted still exists at {path}. Your data is NOT fully gone until that backup is deleted too."). With `delete_backup=True` the backup just taken is removed, only after a fail-closed containment check (must be a `peter-backup-*` dir inside the backup root used for this wipe, not a symlink). Default behaviour is unchanged (backup-first); the delete path is an explicit user choice only. Voice surface (`peter/skills.py`, `peter/strings.py`, `peter/assistant.py`): the double-confirmed wipe speaks the warning (with path), or "The backup was deleted too — there is no recovery copy left" for a full wipe; new voice command "delete everything including the backup" is the only way to arm backup deletion. Strings added in English, Hindi, and Bhojpuri (all three parity tests pass). Verified by the coordinator functionally (default wipe leaves the backup + warns naming the path; `delete_backup=True` removes the just-taken backup only, older backups untouched). Note: test runs that wipe with the default backup root leave synthetic-data backups under `~/.peter/backups/` (from this phase's and earlier phases' test runs) — test artifacts only, no real user data.
- **Gaps, unchanged:** G1 (live-DB encryption at rest) still OPEN — needs the user's key decision (roadmap priority (e)). G4 (independent audit) still OPEN — this report is a self-assessment. G5 (no key backup/export) still absent by design (ADR 0012). G7 (plaintext backup default) still deliberate — it follows G1. G2 stays CLOSED (Phase 6 PIN gate active). G10 stays CLOSED. G21 stays CLOSED. Item 12 (credential rotation) stays UNVERIFIED, owner = user.
- **No new attack surface.** Phase 1 adds no new network, shell, or permission surface: the PIN state file is local-only (0600, counts/timestamps only); the wipe changes are local file operations with containment checks; the SecondBrain wiring reuses the existing prompt-safety consumer. No confirmation gate, PIN gate, or permission check was weakened — the PIN gate is strictly stronger. Privacy sweep over the push manifest: **0 hits** (phone, PNR, emails, UCC, PAN, DOB). No secrets introduced anywhere.
