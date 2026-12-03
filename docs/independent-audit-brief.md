# Independent security audit — brief for a third-party auditor

> **READ THIS FIRST: THIS DOCUMENT IS A SELF-AUDIT AND PREP DOCUMENT.
> IT IS NOT AN INDEPENDENT AUDIT.** Everything security-related in this
> repository so far is a self-assessment written by the people who wrote
> the code. This brief was prepared by the maintainer's own self-audit
> pass (PETER 6.0 Phase 2, Worker J, 2 December 2026) so that a
> third-party auditor can start immediately. **No independent auditor
> has been engaged, no audit has happened, and nothing in this brief is
> an audit finding.** Engaging the auditor is the user's decision and
> action; Muse must not hire, contact, or pay an auditor on the user's
> behalf. Until an independent audit happens, every security statement
> about PETER must keep the qualifier "self-assessed, not independently
> audited".

**Status: BRIEF READY — AUDIT ITSELF BLOCKED (G4).**

**Repository:** https://github.com/therazput1-web/peter-voice-assistant.git
**Working copy audited:** `~/workspace/github-projects/jarvis-voice-assistant/`
(the working copy is **not a git repo**, so no commit hash can be
pinned — pin by content/date instead; see §1.1)
**Version in scope:** program PETER 6.0 Phase 2; `pyproject.toml`
still reads `version = "5.0.0"` (stale — the version string was not
bumped for 6.0; see N9). Do not trust the version number; trust the
file contents and the dates below.
**Date of this brief / self-audit pass:** 2 December 2026, ~18:00–18:50 UTC
**Roadmap item:** 4.4 (BLOCKED — needs a third-party auditor; user engages)

## 1. Why an independent audit is needed

Everything security-related in this repository so far is a
**self-assessment**. `PETER_50_SECURITY_REPORT.md` says so explicitly:
the architecture doc is a self-assessment, not an audit. The author of
the code also wrote the tests and the security claims about it. An
independent audit is the only way to know whether the controls actually
hold against an adversary who is not the author. Until it happens, every
security statement about PETER must keep the qualifier "self-assessed,
not independently audited".

### 1.1 How to pin the scope (no git hash exists)

The working copy handed to the auditor is not a git repository, so
there is no commit hash to pin. The auditor must record, in their own
report, the exact state they audited: the date they received the copy,
a recursive file listing with sizes/mtimes (or a tarball hash they
make themselves on receipt), and the `pyproject.toml` version string
as found. The maintainer's self-audit pass of 2 Dec 2026 was run
against the working copy as it stood ~18:00–19:30 UTC that day, while
other Phase 2 workers were editing it live (see §7, transient
observations) — the auditor's copy must be a frozen snapshot, not a
live shared directory.

## 2. What to audit (in scope)

The auditor gets read access to the repository at the pinned version
above (a tagged commit or a recorded commit hash — the user or maintainer
supplies the exact hash when engaging; the audit report must name it).
The auditor may build and run the code locally and in the Android
(Termux) path, and may write tests. The auditor must **not** weaken, skip,
nor work around any confirmation gate, PIN gate, or permission check while
testing — bypasses are findings, not test aids.

### 2.1 PIN gate and authentication

- `peter/pin.py` — PIN hashing (Argon2id/scrypt, salted, versioned,
  constant-time compare), `PinSession` (5-minute timeout), unlock/lock
  behaviour. Is the gate actually enforced on every sensitive path, and
  does it fail closed (deny when state is unclear)?
- **CLOSED in PETER 6.0 Phase 1 (verify, do not assume): G3** — PIN
  brute-force protection now exists: `PinSession` counts failed unlocks
  (5 → lockout, escalating 60 s / 5 min / 15 min cap), state persisted
  in `pin_attempts.json` (0600, atomic write) so lockouts survive
  restarts; correct PIN refused while locked; attempts while locked do
  not extend the lockout; lockouts expire on their own; success resets
  the counter. 15 tests in `tests/test_pin_lockout.py`. The auditor
  must verify the lockout really holds in the production paths
  (`peter/assistant.py` pin gate, `peter/agent.py` agent-loop gate,
  `android/peter_android.py` `check_pin`) and measure the residual
  guessing cost — and check the Android copy (`android/pa_core/pin.py`)
  is still byte-identical to `peter/pin.py` (synced via
  `scripts/sync_android_core.py`).
- Stated closed item to verify, not assume: G2 — the PIN gate is
  ACTIVE and fail-closed since Phase 6 (`pin_hash` persisted mode 0600
  via `peter/config.py::persist_pin_hash`; Android `check_pin()`
  refuses with `pin_not_set` when no PIN is configured). The auditor
  must confirm the gate is really wired in production paths, not only
  in tests.
- Open sub-item to probe: G11 — legacy unsalted SHA-256 PIN hashes
  remain valid until the user next unlocks (then re-hashed via
  `needs_rehash`). The auditor should confirm the re-hash path runs
  and that a legacy hash cannot be used to bypass the lockout.

### 2.2 Encrypted memory and data at rest

- `peter/store.py` (`memory_encryption.key` device key, 0600, generation
  and rotation files), `peter/backup.py` (backup/restore, key never
  backed up, assert-guarded), encrypted-memory export/import
  (PBKDF2-HMAC-SHA256, 200k iterations, HMAC verified before import).
- **G1 — IN PROGRESS at the time of this brief (Worker E, PETER 6.0
  Phase 2; do NOT treat as closed).** At the 5.0 close the live
  database `peter.db` was plaintext SQLite, protection by file
  permissions only. During this self-audit pass Worker E was actively
  implementing live-DB encryption in the same working copy
  (`peter/store.py`, ADR `docs/adr/0014-live-db-encryption.md`):
  the file at `peter.db` becomes a sealed envelope
  (`peter-db-encrypted-v1`) holding the whole database, sealed with
  the device key using the same envelope construction as memory
  exports; while a store is open, the plaintext working copy lives
  in `peter.db.live` (mode 0600, WAL mode, deleted on clean close
  when sealed back); a crash leaves it behind and the next open
  recovers from it when it is newer than the sealed file; a plaintext
  `peter.db` is migrated on first open (backup first, rollback on
  failure — `migrate_live_db_to_encrypted`). If the device key file
  is lost, the sealed store is UNRECOVERABLE — that is the accepted
  key-loss story. **The auditor must audit the G1 code as landed,
  not as described here**: in particular the crash-leftover
  `peter.db.live` handling, the migration rollback, the seal/verify
  round-trip, and what happens when the key is missing. This
  self-audit did NOT verify G1 (implementation was in progress and
  the file was being edited while the scan ran) and found 2 mypy
  errors in the new code (see §7, N1).
- Accuracy check: the export encryption is **HMAC-SHA256 keystream XOR
  + HMAC tag — never AES**, stdlib-only, no AEAD. The auditor must
  verify the construction is described accurately everywhere and
  assess whether the construction is sound for its use. (Verified in
  this pass: `peter/store.py::_xor_keystream`, docstring and code both
  state NOT AES; fresh random salt per export.)
- Related stated gaps to verify: G5 (no key backup/export command, by
  design per ADR 0012 — if the device key is lost, encrypted exports
  are unrecoverable; rotation now exists, see §6); G6 (wipe leaves a
  plaintext backup — CLOSED in Phase 1: warn + `delete_backup=True`
  option, see §6); G7 (backups are plaintext copies by default —
  integrity protected by SHA-256 manifest, confidentiality not;
  `encrypted=True` available).

### 2.3 Plugin signing and loading

- `peter/plugins/` — `signing.py` (HMAC-SHA256 signing), `manifest.py`
  (manifest validation), `loader.py`, `sandbox.py`, `marketplace.py`
  (refuses incompatible/unsafe packages, install rollback).
- Verify: install does a full signature check and load a manifest
  check; unsigned plugins warn; strict `require_signed` mode works;
  the whole-package scan actually blocks the importlib-helper bypass
  it was added for (loading `socket` unchallenged); manifest
  allow-list permissions, duplicate/wildcard/path guards hold.
- Stated open items: Ed25519 public-key signing is not shipped (needs
  a key-distribution design); sandboxing is cooperative in-process
  only, not OS-level isolation; the marketplace is local-only by
  design. The auditor must say plainly what an attacker who can get a
  malicious plugin installed can and cannot do.
- Stated closed item to verify: G15 — the plugin-signing doc dispute
  is reconciled (the P7 roadmap claim is true; `SECURITY.md` now says
  plugins are signed and verified with HMAC-SHA256).

### 2.4 Link safety (SAFE / SHAK / KHATRA)

- The link check that rates a link SAFE, SHAK, or KHATRA without ever
  opening it (rule-based: http/https, IP host, short links, risky
  TLDs, brand spoofing, OTP/password/urgency/prize signals, plus a
  model verdict). Production paths include `android/pa_core/security.py`
  and the assistant paths that call it; the auditor must locate and
  verify the production path for each surface rather than assuming one
  module.
- Verify: the link is never fetched during the check; a check failure
  fails safe (a link that cannot be assessed is not rated SAFE); the
  rating cannot be tricked into SAFE by URL encoding, redirects, or
  look-alike domains in the test corpus the auditor builds.

### 2.5 Prompt safety and the LLM boundary

- `peter/prompt_safety.py` (prompt-safety consumer) and every place an
  LLM prompt is built from retrieved or user-supplied content.
- **CLOSED in PETER 6.0 Phase 1 (verify, do not assume): G8** —
  `SecondBrain.answer()` (`peter/secondbrain.py:465-474`) now builds
  its LLM prompt via `grounding_from_results()` from
  `peter/prompt_safety.py`, the same consumer wired into
  `peter/assistant.py:1660-1662`. Clean hits format byte-identical to
  before; flagged hits contribute their safe variant (or stripped
  text) with the flag note. 13 tests in `tests/test_p60_g6_g8.py`.
  The auditor must attempt prompt injection through the SecondBrain
  path and through grounding results, and report what executes.
- Injection defence: 28 regex patterns in
  `peter/injection.py::_INJECTION_PATTERNS`, 25/25 flagged in the
  self-eval. The auditor must test with fresh injection samples, not
  only the project's own eval set. Known stated limit (G9): the
  defence is line-based regex only — multi-line, obfuscated, encoded,
  or non-English/Hinglish injections that do not match a pattern will
  pass. That is a stated design trade-off, not a verified bypass.

### 2.6 Data handling, logging, and privacy

- What personal data is stored, where (`my_info_private.json` is
  local-only and gitignored — verify it is never committed), and what
  leaves the device (Gemini/network calls, telemetry). Verify the log
  scrubbing (no secrets, OTPs, or personal data in logs) and that
  private files are mode 0600.
- Verify the wipe function actually deletes what it claims to
  (`peter.db` included — a past bug left it behind; the fix must be
  confirmed, not assumed). Note G6 is now closed (Phase 1): wipe warns
  naming the surviving backup's exact path, and `delete_backup=True`
  removes it after a fail-closed containment check.
- Nmap (`peter/devsec/nmap_scan.py`): three-gate defence (nonce
  confirmation, loopback/RFC1918/link-local only, discovery flags
  only, argv never `shell=True`). Verify the gates hold and that a
  scan cannot be triggered without per-use confirmation.
- Stated closed item to verify: G10 — `scrub_log_text`
  (`peter/privacy.py`) now also redacts API keys and tokens
  (provider-prefix keys, JWTs, `Bearer <token>`, PEM blocks, named
  assignments, long bare tokens). Honest limits documented in code:
  git hashes and URL-path segments stay readable; a secret shaped
  exactly like ordinary prose cannot be caught.

## 3. Out of scope

- The Telegram bot (`@right876_bot`) and WhatsApp Business bot run in
  separate codebases; they are not in this repo and are not in scope
  unless the user explicitly adds them.
- The Gemini / Google / Meta accounts, API keys, and cloud consoles
  the user operates; the auditor does not get credentials and must not
  ask for them.
- Physical device security of the user's phone beyond what the app
  controls; OS-level Android sandboxing (the app's sandbox claims are
  in scope, the OS's are not).
- Availability, performance, and benchmark accuracy (covered by
  `docs/open-benchmark-package.md` and `docs/performance-latency.md`).
- Penetration testing of the GitHub repository hosting itself or of
  any live deployment the user runs (no live deployment exists).

## 4. Methodology the auditor is asked to follow

1. **Read first:** `SECURITY.md`, `docs/security-architecture.md`,
   `PETER_50_SECURITY_REPORT.md` (the self-assessment — treat its
   claims as hypotheses, not findings), `PETER_50_MASTER_AUDIT.md`
   §6 (the G-gap list), and the ADRs in `docs/adr/`.
2. **Static review** of the in-scope modules, with attention to the
   gaps in §2 and to anything the self-assessment did not mention.
3. **Dynamic testing** against a local build: attempt the attacks in
   §2 (PIN guessing, plugin bypass, injection, link-rating evasion,
   unauthorised scan, data exfiltration via logs/exports/backups).
   Record every attempt, successful or not.
4. **No destructive testing** on the user's real data or accounts.
   All testing uses fictional profiles and test data.
5. **Severity rating:** Critical / High / Medium / Low / Informational,
   with a concrete exploit path or a reason why none exists for each
   finding. A finding without a reproduction is marked unconfirmed.
6. **Retest:** after fixes, the auditor retests each finding and
   records fix status (fixed / partially fixed / not fixed / accepted
   risk, with the acceptor named). The audit is not closed until the
   retest is recorded.

## 5. Deliverables

1. **Audit report** (the auditor's own document): scope and pinned
   commit, methodology, findings with severity and reproduction steps,
   fix recommendations, and an explicit statement of what was **not**
   tested.
2. **Retest report** after fixes: per-finding fix status.
3. **A one-page summary** the maintainer can publish: number of
   findings by severity, what was fixed, what remains open and why.
   No finding is hidden from the summary; accepted risks name the
   acceptor.

## 6. Gap table — verified status at 2 Dec 2026 (self-audit, Worker J)

Every status below was verified by reading the current code, not by
taking the security report's word for it. "CLOSED" means the code
exists and was read in this pass; it does not mean independently
verified. G1 was being edited by another worker during this pass —
see the G1 row.

| Gap | What it is | Verified status (2 Dec 2026) | Severity (self-assessed) | Owner |
|---|---|---|---|---|
| G1 | Live database `peter.db` not encrypted at rest | **IN PROGRESS (Worker E)** — sealed-envelope implementation landing in `peter/store.py` (`peter-db-encrypted-v1`, ADR 0014); NOT verified, NOT closed. Pre-Worker-E state was OPEN (plaintext SQLite). Auditor must audit the landed code, incl. crash-leftover `peter.db.live`. | High | Maintainer (Worker E) |
| G2 | PIN gate inactive in production | **CLOSED (verified)** — `pin_hash` persisted mode 0600 (`peter/config.py:133`, `persist_pin_hash` at :223); Android `check_pin()` refuses `pin_not_set`; `Assistant.pin_session` always present. | High | Maintainer |
| G3 | No PIN brute-force protection | **CLOSED in Phase 1 (verified)** — lockout ladder 60 s / 5 min / 15 min cap after 5 failures, state in `pin_attempts.json` 0600 (`peter/pin.py:62-68,156-198,233-255`); 15 tests `tests/test_pin_lockout.py`. | High | Maintainer |
| G4 | No independent security audit | **OPEN** — this brief exists because G4 is open. Closes only when the audit report and the retest report in §5 both exist. | High | User (engage auditor) |
| G5 | No device-key backup/export/rotation | **PARTIALLY CLOSED (verified)** — rotation exists (nonce-gated, staged `.new`, `.old` kept, one previous generation, `key status` check; `peter/store.py:123-140`). Still deliberately NO key backup/export command (ADR 0012; `docs/encrypted-memory-recovery.md:55`); loss without a manual copy is unrecoverable. | High | User (policy) / Maintainer |
| G6 | Wipe leaves a plaintext backup behind | **CLOSED in Phase 1 (verified)** — `wipe_data_detailed`/`wipe_data` warn naming the surviving backup's exact path; `delete_backup=True` deletes the just-taken backup after a fail-closed containment check (`peter/routine.py:244,272,382,412`). Default stays backup-first. | High | Maintainer |
| G7 | Backups are plaintext copies | **OPEN BY DESIGN (verified)** — plaintext stays the default (wipe takes a backup then deletes the key, so an encrypted pre-wipe backup would be unrecoverable); `create_backup(..., encrypted=True)` seals every file (`peter/backup.py:27-38`); key never in any backup (allow-list + assert). Follows G1. | Medium | Maintainer |
| G8 | `SecondBrain.answer()` bypasses prompt-safety | **CLOSED in Phase 1 (verified)** — now builds its prompt via `grounding_from_results()` (`peter/secondbrain.py:465-474`); 13 tests `tests/test_p60_g6_g8.py`. | Medium | Maintainer |
| G9 | Injection defence is line-based regex only | **OPEN (verified)** — 28 patterns in `peter/injection.py::_INJECTION_PATTERNS` (counted by AST in this pass; report said "~27"). Stated design trade-off, not a verified bypass. | Medium | Maintainer |
| G10 | Log scrubbing misses API keys/tokens | **CLOSED (verified)** — `peter/privacy.py:82-96,147-149` redacts provider-prefix keys, JWTs, `Bearer`, PEM blocks, named assignments, long bare tokens; 19-case probe + scripted session in Phase 6 §10.24. Honest limits documented. | Medium | Maintainer |
| G11 | Legacy unsalted SHA-256 PIN hashes stay valid until next unlock | **OPEN (verified)** — `needs_rehash` exists (`peter/pin.py:110`, used at `peter/assistant.py:923`); legacy hash accepted until the user unlocks and it is re-hashed. User action needed. | Medium | User (unlock to re-hash) |
| G12 | Legacy skills path relies on voiceprint-only checks | **CLOSED (verified)** — `peter/skills.py::_require_pin()` (`:1654`); `call_contact` enforces PIN fail-closed before the voice check (`:1761-1783`); LLM tool-call path has a `call_contact` branch behind the PIN gate; `voice_authorises()` is always False. | Medium | Maintainer |
| G13 | Export encryption is not AES, no AEAD | **OPEN — ACCURATELY DOCUMENTED (verified)** — HMAC-SHA256 keystream XOR + HMAC tag, stdlib-only (`peter/store.py:652-659,698-699`); "NOT AES" stated in code, docs, and ADR 0012. AEAD is a future design decision. | Medium | Maintainer |
| G14 | Plugin sandbox is cooperative, in-process only | **OPEN (verified)** — `peter/plugins/sandbox.py:32` documents cooperative capability-based sandboxing inside Peter's own process; a compromised Peter process could bypass it. | Medium | Maintainer |
| G15 | Docs disagreed on plugin signing | **CLOSED (verified)** — `SECURITY.md:55-67` now says plugins are signed and verified with HMAC-SHA256; the P7 roadmap claim was true, `SECURITY.md`/ADR 0010 were wrong and are fixed. Ed25519 still open. | Medium | Maintainer |
| G16 | Audit-log hash chain detects but cannot prevent tampering; pre-chain rows unchained | **OPEN (verified)** — chain exists (`peter/store.py:745,817-818,855-872`); detection-only by design. | Low | Maintainer |
| G17 | Command history (`history.json`) deliberately not redacted | **OPEN BY DESIGN (verified)** — local-only by design, never leaves the device (`peter/routine.py:4,36,61`). No action. | Low | — |
| G18 | `notes.txt` / `timetable.json` survive wipe by design | **OPEN BY DESIGN (verified)** — `WIPE_KEEP_FILES = frozenset({"notes.txt", "timetable.json"})` (`peter/routine.py:190`). No action. | Low | — |
| G19 | Static file scan is static indicators only, never antivirus | **OPEN — WORDING VERIFIED** — `peter/file_scan.py:1-6,61-62` states "explicitly NOT an antivirus". | Low | Maintainer |
| G20 | API keys in env vars / mode-0600 local files (secure, not encrypted, storage) | **OPEN (verified)** — device key file created 0600 / enforced 0600 (`peter/store.py:194-201,230`); keys in env vars or local files. User key hygiene. | Low | User |
| G21 | Tracker staleness (Nmap "explicitly not built") | **CLOSED (verified)** — `docs/v41-tracker.md:237` now reads PARTIAL "BUILT and wired" (PETER 4.1 Decision 3). | Low | Maintainer |

## 7. What the 2 Dec 2026 self-audit actually ran (so the auditor can reproduce it)

Tools (all pinned to the versions in `requirements-dev.txt` where
applicable): bandit 1.9.4, pip-audit 2.10.1, ruff 0.6.9, mypy 2.4.1,
pytest 9.0.3. Raw tool outputs are kept outside the repo at
`~/workspace/peter-phase60-2/` (do not commit raw tool output into the
repo unless it belongs in a report file):
`bandit-2026-12-02.json` (whole tree),
`bandit-peter-only-2026-12-02.json` (comparable scope),
`bandit-product-2026-12-02.json` (product scope),
`pip-audit-requirements-2026-12-02.json`,
`pip-audit-dev-2026-12-02.json`.

### 7.1 Bandit (static security scan)

Comparable scope `bandit -r peter main.py peter.py` (the scope the
Phase 7 baseline of 113 findings was measured on):
**116 findings — 90 LOW, 26 MEDIUM, 0 HIGH** (baseline 2 Dec 2026
Phase 7: 113 — 88 LOW, 25 MEDIUM, 0 HIGH; delta +3). No raw Phase 7
Bandit output survives in the repo, so a per-finding diff against the
baseline is impossible and the +1 MEDIUM cannot be attributed to a
specific finding with certainty — do not present the delta as a
specific regression.
Wider product scope (`peter android scripts main.py peter.py`):
**191 findings — 149 LOW, 42 MEDIUM, 0 HIGH**.
Whole tree including `tests/` and `evals/`: 13,080 findings, dominated
by B101 `assert` in test files — not product risk; the whole-tree
number must not be quoted as the product's finding count.

Every one of the 26 MEDIUM findings in the comparable scope was
triaged by reading the code (all file:line citations from the
`bandit-peter-only-2026-12-02.json` run):

- **B604 `peter/plugins/manifest.py:459` — FALSE POSITIVE.** The
  flagged line is `shell=bool(shell_raw)` — a dataclass keyword
  argument, not a subprocess call. A repo-wide grep confirms there
  is **no `shell=True` anywhere in product code** (only docstrings
  stating it is never used). Bandit's B604 matcher fires on the
  `shell` keyword.
- **B608 SQL injection (7 sites) — all safe-by-construction, no
  exploitable injection found.** `main.py:1047` and
  `privacy_dashboard.py:51` interpolate a table name from a hardcoded
  tuple literal; `peter/store.py:968` interpolates a table name only
  after verifying it exists in `sqlite_master` via a parameterized
  query; `peter/store.py:2318` (`update_reminder`) interpolates
  column names from a fixed allow-list
  `{"title","due","recurrence","snoozed_until","done"}` with all
  values parameterized; `peter/episodic.py:127` builds only fixed
  clause strings with `?` parameters; `peter/secondbrain.py:393,429`
  (FTS5 `MATCH`) — the match expression is built from terms produced
  by `_query_terms`, which only yields `[\w\u0900-\u097F]+` words
  (`peter/secondbrain.py:68`), so no quote, operator, or column
  filter can appear in a term; the LIKE fallback is fully
  parameterized.
- **B307 `peter/core.py:83`, `android/pa_core/core.py:83` — `eval`
  guarded, known.** The calculator `eval` runs only after
  `_ARITHMETIC.fullmatch` (digits/operators only), `**` rejected,
  length-capped, with `{"__builtins__": {}}`. The Android copy is the
  synced twin.
- **B104 `main.py:100`, `peter/dashboard.py:903` — bind, safe by
  design.** Default bind is `127.0.0.1`; `0.0.0.0` is an explicit
  opt-in (documented, only sensible with the dashboard token set;
  state-changing endpoints stay token-gated); `dashboard.py` validates
  the host against an allow-list.
- **B310 `urlopen` (12 sites) — all hardcoded https URLs** (Google
  News RSS, MyMemory translate API, DuckDuckGo API) or the plugin
  sandbox fetch, which allow-lists `http`/`https` schemes and checks
  the host against the manifest allow-list before any socket opens
  (`peter/plugins/sandbox.py:455-468`). No user-supplied scheme can
  reach `urlopen`.
- **B314 XML (2 sites in this scope) — LOW residual, see N3.**
  `ET.fromstring` on a `.docx`'s `word/document.xml` from the user's
  own files dir (`peter/secondbrain.py:95`) and on Google News RSS
  (`peter/features.py:217`). A third B314 exists in the wider product
  scope (`android/pa_parsers.py:84`). Stdlib ET does not resolve
  external entities; see N3 for the residual.
- **B108 temp files — cleaned up / not a temp file.** In this scope
  the only B108 is `peter/workflows.py:395`, a `"/tmp"` default
  string for `project_root`, not a temp file (see N2). In the wider
  product scope, `android/peter_android.py:1956,1993` use
  `tempfile.NamedTemporaryFile(delete=False, dir="/tmp")` for TTS
  audio, mode 0600 by default, removed in a `finally`
  (`:1966-1969`, `:2004-2007`).
- **LOW findings — all false positives on inspection.** B105 is
  string literals containing the word "password" (UI strings); B311
  is `random.choice` for quotes, coin-flip, and quiz shuffle —
  non-security randomness. The password generator uses
  `secrets.SystemRandom` (`peter/extras.py:219`).

### 7.2 pip-audit (dependency vulnerabilities)

- `requirements.txt` (25 deps): **setuptools 80.10.2 only — 3 records,
  2 unique IDs**: `PYSEC-2026-3447` (fix 83.0.0) and
  `GHSA-xmj3-9gf7-h52w` (fix 84.1.0). Unchanged from the Phase 7
  baseline. **The block was re-verified in this pass:** the
  setuptools 84.1.0 wheel was downloaded and inspected — it contains
  **no `pkg_resources`** — and `webrtcvad` imports `pkg_resources`
  at line 1, so the `setuptools<81` cap in `requirements.txt` is
  load-bearing and neither fix version can be applied without
  dropping or replacing `webrtcvad`. Exposure is limited: the two
  advisories concern source-distribution builds (`MANIFEST.in`) and
  the legacy Windows wheel-install path, not Peter's runtime use of
  setuptools — but the finding stays open until the cap is resolved.
- `requirements-dev.txt` (65 deps): same setuptools findings only.
  The pytest finding from Phase 7 is **fixed** (pytest 9.0.3, no
  finding). No other vulnerable package in either file.
- Environment note: `/tmp` in this VM is a 512 MB tmpfs — pip-audit's
  temp venv exhausts it (`No space left on device`). Reproduce with
  `TMPDIR` pointed at a directory on the large disk.

### 7.3 Ruff and mypy

- **Ruff, CI scope** (`ruff check peter/ main.py tests/` — the scope
  CI runs): **1 error** — unused `shutil` import in the new Phase 2
  test file `tests/test_p60_phase2_routing.py:22` (F401).
- **Ruff, wider scope** (adding `android/` + `scripts/`): 147 errors
  — 144 F401 unused imports in `android/peter_android.py` plus 1
  F811 redefinition of unused `weather` at
  `android/peter_android.py:3961`. `android/` is outside the CI
  scope; this is hygiene, not security (see N6).
- **mypy** (`mypy peter/ main.py`, 268 source files): **2 errors**,
  both in Worker E's in-progress G1 code — `peter/store.py:1212,1216`
  (see N1). Everything else type-checks clean under the repo's mypy
  config (`ignore_missing_imports = true`, untyped defs allowed).
- **Transient observation (not a finding):** `peter/skills.py` did
  not compile between ~18:20 and ~18:27 UTC on 2 Dec 2026
  (SyntaxError, location shifting 1209 → 1818 → 1854) while another
  Phase 2 worker edited it live; it compiled cleanly as of 18:27:44
  UTC. The self-audit touched nothing. Re-verify the file compiles
  before any suite run taken as evidence.

### 7.4 Tests (collection only — full suite NOT re-run in this pass)

- `pytest tests/ --collect-only`: **4,379 tests collected in 85.65 s**
  (2 Dec 2026, ~18:35 UTC), no collection errors. Last full execution
  was PETER 6.0 Phase 1, 2 Dec 2026: **4,248 passed, 2 failed (known
  Vosk), 14 skipped**; mypy 0 errors / 267 files; ruff clean (CI
  scope); registry 77 tools; function-calling 34. The full suite was
  deliberately NOT re-run in this pass: the working copy was being
  edited live by parallel workers, so a run would not have been a
  stable measurement. The auditor must run the full suite on their
  frozen snapshot (see §8) and record the result themselves.

### 7.5 New issues found in this pass

All are LOW or Informational; none is a Critical/High finding. None
was fixed in this pass (assessment + prep only; the in-progress G1
file belongs to Worker E).

| ID | Severity | Finding | Evidence |
|---|---|---|---|
| N1 | Low | **Type error in in-progress G1 code (Worker E's file, not fixed here).** `current_live_db_bytes` declares `-> tuple[bytes, bool]` but returns `(bytes, "live"/"sealed"/"plaintext")`. The annotation should be `tuple[bytes, str]`. Blocks a clean mypy gate until fixed. | `peter/store.py:1160` (signature), `:1212`, `:1216` (mypy `return-value` errors) |
| N2 | Low | **`project_root` defaults to `/tmp`.** `peter/workflows.py:395`: `getattr(outer, "project_root", "/tmp")`. In production the outer object sets a real project root; the `/tmp` default only applies when it does not. If a workflow handler ever writes files under a defaulted root, they land in world-writable `/tmp`. No write path using the default was found in this pass. | `peter/workflows.py:394-395` |
| N3 | Low | **XML parsing residual (B314).** `ET.fromstring` on `.docx` content from the user's own files dir and on Google News RSS. Stdlib ET does not resolve external entities, so classic XXE does not apply; the residual is entity-expansion ("billion laughs") from a hostile `.docx` — which requires write access to `~/peter-files/` already. Document as a known limitation; consider `defusedxml` if untrusted documents are ever ingested. | `peter/secondbrain.py:95`, `peter/features.py:217`, `android/pa_parsers.py:84` |
| N4 | Info | **`http://` URLs accepted when the user explicitly speaks them.** `peter/tools/browser_automation.py:149`: a spoken URL without a scheme gets `https://` prepended, but an explicit `http://` is kept. Opening the URL is the feature; there is no upgrade-to-https enforcement. User's explicit choice, not a bypass. | `peter/tools/browser_automation.py:147-152` |
| N5 | Info | **Dead code: `weather` redefined.** F811 at `android/peter_android.py:3961` (redefinition of unused `weather` from line 1743). Hygiene only. | `android/peter_android.py:3961` |
| N6 | Info | **`android/` is outside the CI lint scope.** 144 unused imports in `android/peter_android.py` (F401). The file is large and partly synced from `peter/` core; the unused imports are dead code, not a security issue — but an auditor should not assume `android/` is lint-clean just because CI is green. | Ruff wider-scope run, §7.3 |
| N7 | Low | **G1 design residual: plaintext working copy while open / after crash.** By design, `peter.db.live` holds plaintext while the store is open and is left behind after a crash until the next open recovers from it (when newer than the sealed file). The exposure window is real but bounded by 0600 permissions and the recovery path; the auditor must assess it as part of G1 (see §2.2). | `peter/store.py` module docstring (G1 design), `current_live_db_bytes` |
| N8 | Info | **setuptools findings unchanged and still blocked** (see §7.2) — recorded here so the auditor does not re-discover them silently. Fix versions lack `pkg_resources`; verified by wheel inspection in this pass. | pip-audit JSONs, §7.2 |
| N9 | Info | **Version string stale.** `pyproject.toml:7` still reads `version = "5.0.0"` while the program is in PETER 6.0 Phase 2. Pin the audit scope by content/date, not by version (see §1.1). | `pyproject.toml:7` |

### 7.6 What this self-audit did NOT do (so the auditor knows what is unverified)

- **No dynamic/attack testing.** No PIN-guessing run, no plugin
  bypass attempt, no injection attempt with fresh samples, no
  link-rating evasion corpus, no unauthorised-scan attempt, no
  exfiltration attempt via logs/exports/backups. All triage above is
  static (code reading + tool output).
- **No full test-suite execution** (collection only, §7.4).
- **No real-device testing.** Phone code is tested on bare instances
  only; no Gradle APK build works in this VM; no real phone run.
- **No live-network testing** against the Gemini API or any external
  service with real credentials.
- **No verification of G1** (implementation in progress during the
  pass; Worker E owns it).
- **No re-verification of external benchmarks** (GAIA/WebArena/OSWorld/
  AndroidWorld blocked with proof at the 5.0 close; AgentDojo ran but
  its score is vacuous — the 1.5B model never emits tool calls, so the
  defence was never exercised live). The 24 h soak is DEAD (VM
  restarted ~17:26 UTC 2 Dec 2026); "soak-tested" must NOT be claimed.
- **No review of the Telegram/WhatsApp bots** (separate codebases,
  out of scope).

## 8. How to run the suite (for the auditor's frozen snapshot)

From the repository root, in a Python 3.11+ virtualenv:

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
ruff check peter/ main.py tests/        # CI lint scope
mypy peter/ main.py                     # type check (268 files)
pytest tests/ -q                        # full suite (last full run, Phase 1:
                                        # 4,248 passed, 2 failed known-Vosk, 14 skipped)
bandit -r peter main.py peter.py        # comparable static-scan scope (§7.1)
TMPDIR=<large-disk-dir> pip-audit -r requirements.txt
TMPDIR=<large-disk-dir> pip-audit -r requirements-dev.txt
```

Notes: `/tmp` in this VM is a 512 MB tmpfs — `pip-audit` (and any
large pip install) must use a `TMPDIR` on the large disk or it fails
with `No space left on device`. `webrtcvad` is needed for the VAD
tests (`test_make_detector_reports_backend` asserts backend ==
`"webrtcvad"`); without it the suite falls back to RMS detection.
The 2 known Vosk failures are a standing environment limitation, not
product failures — record them as such, do not "fix" them by
weakening the tests. `peter.py`/`main.py` are the entry points;
`peter/` is the package; `android/` is the Termux phone path
(`android/peter_android.py` + `android/pa_core/` synced from `peter/`
via `scripts/sync_android_core.py`).

## 9. Access and artefacts available to the auditor

- Read access to the repository (public):
  https://github.com/therazput1-web/peter-voice-assistant.git
  (working copy audited here: `~/workspace/github-projects/jarvis-voice-assistant/`).
- `SECURITY.md`, `docs/security-architecture.md`,
  `PETER_50_SECURITY_REPORT.md` (self-assessment — hypotheses, not
  findings), `PETER_50_MASTER_AUDIT.md` §6, ADRs in `docs/adr/`
  (incl. ADR 0012 device key, ADR 0013 key rotation, ADR 0014 live-DB
  encryption), `PETER_60_ROADMAP.md`, `PETER_60_CHANGELOG.md`.
- This self-audit's raw tool outputs (kept outside the repo):
  `~/workspace/peter-phase60-2/bandit-2026-12-02.json`,
  `bandit-peter-only-2026-12-02.json`,
  `bandit-product-2026-12-02.json`,
  `pip-audit-requirements-2026-12-02.json`,
  `pip-audit-dev-2026-12-02.json`.
- Eval reports in `evals/reports/` (benchmark, held-out, soak, and
  AgentDojo JSONs — note the soak 24 h run is interrupted, §7.6).
- **Not available:** any credentials, API keys, or access to the
  user's accounts, phone, or cloud consoles. The auditor must not
  ask for them. All testing uses fictional profiles and test data.

## 10. Status verdict

**4.4 — BLOCKED.** The brief is ready, the gaps are stated as audit
targets (not hidden), the self-audit state is verified and recorded
above, and the auditor can start immediately on a frozen snapshot.
The audit itself needs a third-party auditor, and only the user
engages one. No auditor has been contacted, no date is set, and no
audit finding exists. G4 closes only when the audit report and the
retest report in §5 both exist.
