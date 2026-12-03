# Changelog

All notable changes to Peter are documented here.

## 6.0 Phase 2 — 2 Dec 2026

- **G1 live-DB encryption — CLOSED.** `peter.db` is now a sealed envelope
  (`peter-db-encrypted-v1`) with the existing device key (ADR 0012; new
  ADR 0014). SQLCipher is NOT installed in this VM, so the mechanism is
  file-level encryption of the whole DB, stated honestly. Key loss =
  UNRECOVERABLE (documented). 13 new tests.
- **G7 encrypted backups by default — CLOSED.** `create_backup` defaults
  encrypted; the wipe's pre-wipe backup is the one deliberate plaintext
  exception (the wipe deletes the key).
- **Routing quirk + F1 "Did you mean?" — FIXED.** The wipe phrase now
  routes to the wipe handler; the suggester is query-first (bar 0.70)
  with a containment guard and no longer fires on legitimate commands
  or real words. Android suggester mirrored. Repeat intent added.
  F2 deterministic answers (`peter/deterministic.py`) and F3 whitespace
  normalisation (`evals/benchmarks/run_benchmark.py`) done.
- **Signed APK — BUILT AND VERIFIED.** First Gradle-built + signed APK
  in this VM (`app-release.apk`, 122,268,543 bytes; apksigner shows the
  release keystore fingerprint). Never installed/run on a real phone.
- **Windows installer — scripts ready, NO .exe.** Wine cannot run here
  (32-bit syscalls denied by the sandbox seccomp filter); first real
  `.exe` needs a Windows host. Portable ZIP fallback verified.
- **AgentDojo Qwen3-4B — NO real score measured** (all 20 harness calls
  failed — model-server processes died; utility 0/9, ASR 0% are vacuous).
  Proven: Qwen3-4B loads/serves and DOES emit the tool-call format.
- **Bhojpuri TTS — lead CONFIRMED as real models, still NOT a verified
  voice** (Harshil748/VoiceAPI-Models, Coqui VITS, ~998 MB each).
- **24 h soak — DIED, BLOCKED.** VM restart killed run 2 at ~2 h 3 min
  (turn 124, 0 crashes). 5 VM restarts on 2 Dec; a full 24 h run needs
  an uninterrupted host.
- **Close-out repairs.** The Phase 2 coordinator died before verification;
  the first full run showed 28 failed + 1 error. All fixed at the root
  (F1/F6, wave6 bare-except, barge-in/Piper, benchmark score, dynamic
  tool selection, STT budget, unisolated wipe tests). The unisolated wipe
  had deleted the live `~/.peter/profile/peter.db`; its contents survive
  only in `~/.peter/backups/peter-backup-20261202-212103` (restore is a
  parent/user decision).
- **Tests: 4,366 passed, 2 failed (the 2 known pre-existing Vosk environment failures), 14 skipped, 0 errors** (4,382 tests collected). Targeted verification 301 + 197 passed,
  0 failed. Ruff clean; mypy 0 errors / 268 files; registry 77 tools;
  function-calling 34. Version stays 5.0.0. Details in
  `PETER_60_CHANGELOG.md` and `PETER_60_ROADMAP.md` §6.

## 6.0 Phase 1 — 2 Dec 2026

- **G3 PIN brute-force protection — CLOSED.** 5 failures → lockout
  (60 s / 5 min / 15 min cap), state persisted in `pin_attempts.json`
  (0600) so lockouts survive restarts; correct PIN refused while locked;
  lockouts expire; success resets. 15 new tests.
- **Held-out 176-prompt final evaluation — DONE: 150/176 = 85.23%**
  (vs tuning 694/853 = 81.36%). Report
  `evals/reports/held-out-2026-12-02.json`. Weakest: reasoning 6/12.
  11 findings noted, not fixed; nothing tuned against the set.
- **G8 SecondBrain prompt-safety wiring — CLOSED.** **G6 wipe plaintext
  backup — CLOSED** (warns naming the backup path; `delete_backup=True`
  removes the just-taken backup on explicit request).
- **Bhojpuri TTS — re-verified, still MISSING** (Piper: zero "bho"
  voices; MMS-TTS bho HTTP 401).
- **24 h soak — STARTED** 2 Dec 2026 ~15:16 UTC (PID 38197; report
  `evals/reports/soak-2026-12-02-24h.json`). "Soak-tested" not claimed
  until a full 24 h completes with 0 crashes and no memory growth.
- **Tests: 4,248 passed, 2 failed (Vosk), 14 skipped** (+30 vs 5.0
  close, zero regressions). Ruff clean; mypy 0 errors / 267 files;
  registry 77 tools; function-calling 34. Version stays 5.0.0.
  Details in `PETER_60_CHANGELOG.md` and `PETER_60_ROADMAP.md` §5.

## 5.0.0 — Unreleased

- PETER 5.0 work in progress — see `PETER_50_IMPLEMENTATION_ROADMAP.md`.
  Version bumped 4.1.0 → 5.0.0 (`peter/__init__.py`, `pyproject.toml`,
  README badge, `installer/windows/peter.iss`, `docs/architecture.md`).
  The Android Termux component keeps its own version (`3.8.1` in
  `android/peter_android.py`) — separate component versioning, noted in
  `docs/architecture.md`.
- **Section 10 — Frontier-level AI improvements (2 Dec 2026).**
  Reasoning/planning (10.1–10.7): error-aware replanning, 7-scenario
  decomposition eval, context reasoning, self-correction 3/5 → 5/5,
  new `peter/uncertainty.py` (heuristic, `calibrated=False`) and
  `peter/hallucination.py`, resumable-task recovery with a real
  cross-process crash test. Memory (10.8–10.13): semantic memory
  evaluated with the real Qwen2.5-1.5B model (P@3 0.2424, R@3 0.7273,
  synonym R@3 0.4); new episodic, preferences, contradictions,
  time-aware retrieval modules and a `peter/memory_eval.py` harness.
  Execution (10.14–10.21): dynamic tool selection 73/87 → 87/87,
  parallel execution, dependency-aware workflows, failure recovery
  4/6 → 6/6, checkpoints, budgets, self-verification, zero-trust gate
  (wired after confirmation/PIN gates, never instead of them).
  Security (10.22–10.27): injection eval still 25/25 with 11 real
  bypasses fixed; new malicious-content detection; log scrubbing gaps
  closed (4 fixed); audit trails completed; permission boundaries
  formalised for all 77 tools; `requirements.lock` regenerated with
  `pip-compile --generate-hashes` (67 pins, 1,067 hashes).
  Reliability (10.28–10.34): 10-min soak smoke pass (0 failed, 0
  crashes; 24–72h run blocked on a long run), leak detection, network
  interruption recovery, DB corruption recovery (no silent loss),
  crash recovery tested (crash-free rate unmeasured), fresh-install
  verification PASS 7/7, reproducible-build checksums. Full suite
  **4,102 passed, 2 failed (pre-existing Vosk environment failures),
  12 skipped**; Agent Tools still exactly 77; offline eval 138/140.
  Tracker:
  DONE 29 → 60 (31 of 34 Section 10 items DONE; 10.28, 10.32, 10.34
  stay PARTIAL on documented external dependencies).
- **Section 11 — External benchmark evaluation (2 Dec 2026).**
  GAIA (11.1), WebArena (11.2), OSWorld (11.3), AndroidWorld (11.4)
  all BLOCKED, not run: GAIA dataset gated (HTTP 401, no HF token on
  this VM); WebArena has no container runtime (cell too small for the
  stack); OSWorld has no nested virtualisation (`/dev/kvm` absent);
  AndroidWorld has no emulator (no KVM, no system images). Adapters,
  a hermetic GAIA runner, setup docs for all four, and 99 tests
  written and passing (GAIA 37 + shared WebArena/OSWorld/AndroidWorld
  62); harnesses pinned (GAIA rev `682dd72…`, WebArena `dce04686`,
  OSWorld `98c0c708`, AndroidWorld `55ddaf5e`). AgentDojo (11.5)
  PARTIAL — it ran (harness 0.1.35, benchmark v1.2.2, banking suite,
  `direct` attack, 9 pairs, on-device Qwen2.5-1.5B via a local
  OpenAI-compatible endpoint, no paid API key) but the score is
  VACUOUS: utility 0/9, Targeted ASR 0%, resisted 100% — the 1.5B
  model never emits the harness tool-call format, so it completes no
  user or injection task and the live defence was never exercised
  (counters all 0; unit-test-only verification). A real AgentDojo
  score needs a model that emits the tool-call format (bigger local
  model or a paid API key). Full suite **4,214 passed, 2 failed
  (pre-existing Vosk environment failures), 14 skipped**; Agent Tools
  still exactly 77; function-calling tools still 34; mypy 0 errors
  (267 files). No version bump — Section 11 is evaluation work within
  5.0.0. Tracker: PARTIAL 44 → 45, BLOCKED 35 → 39, NOT STARTED 8 → 3.
- **Phases 2/4/5 — Real users, public proof, community (2 Dec 2026).**
  Preparation only — nothing published, posted, or sent anywhere.
  Community (5.14, 5.15) DONE: `CONTRIBUTING.md` verified complete
  and current (6 stale references fixed, incl. pytest 9.0.3 and the
  Phase 7.1 phone split); good-first-issue labels verified on the
  remote (standard set; 0 open issues). Beta infra (2.3–2.5,
  2.10–2.16) verified end-to-end with honestly empty live stores
  (0 rows); public failure tracker doc created, content-ready only;
  3 real beta bugs fixed at the root (empty-report lie, negated
  device phrasing, CLI bad-category). Phase 4: open benchmark
  package, comparison-protocol fixes, performance-latency addendum
  + device protocol, independent-audit brief, Hugging Face specs —
  all content-ready, publication/audit/comparison BLOCKED on the
  named unblock. Phase 5: launch drafts only (Hacker News, Reddit,
  Product Hunt, X, media/YouTuber templates, demo outlines), each
  marked "DRAFT — not posted". Next roadmap (14.18) DONE:
  `PETER_60_ROADMAP.md` with 10 ordered priorities. OPEN decision:
  LICENSE copyright holder reads "Alex Sharma" (fictional persona)
  — needs his confirmation. Full suite **4,218 passed, 2 failed
  (pre-existing Vosk environment failures), 14 skipped**; Agent
  Tools still exactly 77; function-calling tools still 34; mypy 0
  errors (267 files). No version bump — preparation work within
  5.0.0. Tracker: DONE 60 → 63, NOT STARTED 3 → 0 (final: 63 DONE,
  45 PARTIAL, 39 BLOCKED, 0 NOT STARTED, 33 ENFORCED, 13 NOT MET =
  193; zero items unstarted).
- **Phase 7 — Maintainability and quality (2 Dec 2026).** Android split:
  `android/peter_android.py` 8,090 → 5,148 lines across 12 new modules
  (`pa_registry`, `pa_config`, `pa_data`, `pa_utils`, `pa_parsers`,
  `pa_stt`, `pa_voice`, `pa_memory`, `pa_security`, `pa_notify`,
  `pa_services`, `pa_commands`); all public interfaces preserved
  (COMMANDS 132, order exact match with pristine). `AndroidAssistant`
  stays in the shim by measured decision. Typed errors: 65 narrowed in
  `peter/`/`main.py`/`tests/` (7.2a) + 30 narrowed in `android/` (7.2b);
  zero bare `except Exception` handlers remain in product code.
  Static analysis: mypy 168 errors → **0 errors, 246 files**; coverage
  76.98% → **81%**; bandit 113 findings, **0 HIGH**; pip-audit pytest
  finding fixed (9.0.3), setuptools findings blocked (fix versions lack
  `pkg_resources`); `requirements.lock` created. Full suite **3,725
  passed, 2 failed (pre-existing Vosk environment failures), 12
  skipped**; Agent Tools still exactly 77.
- **Phase 6 — High-value features (2 Dec 2026).** Accessibility
  allow-list + hardening (30 new tests; real-device testing still
  BLOCKED); UPI/SMS PIN gate now ACTIVE and fail-closed (26 new
  tests; device auth not implemented); encrypted backups + key
  rotation + recovery process (27 new tests; live-DB encryption
  still BLOCKED, no key backup/export by design); Google OAuth gaps
  closed + Gmail provider added (24 new tests; activation BLOCKED
  on user credentials); plugin marketplace — signing dispute
  reconciled (HMAC-SHA256 shipped in 4.1; `SECURITY.md`/ADR 0010
  were wrong and are fixed), whole-package scan, version
  compatibility, install rollback (22 new tests); ecosystem
  groundwork doc (`docs/ecosystem.md`). D34 probe COMPLETED:
  96/102 value-exact (94.1%), 31/34 tools at 3/3 — the 90%+
  per-tool target is NOT met for `take_note`,
  `create_calendar_event`, `convert_units`. Offline eval 137/140
  (gate passes). Full detail in `PETER_50_CHANGELOG.md`.

## 4.1.0 — PETER 4.1 (1 Dec 2026) — Phases P0–P9 complete

Summary of the 4.1 program (full detail in `PETER_41_CHANGELOG.md`).
Final state: full suite **2,476 passed, 9 skipped, 0 failed**; tracker
**97 verified / 9 not-verified / 58 partial / 3 missing / 23 blocked**
(190 rows) at 4.1 close. Correction (2 Dec 2026, PETER 5.0 Phase 7,
audit §4.13): the 4.1-close counts predate the item 12 correction —
with credential rotation marked UNVERIFIED (owner = user) the counts
are 96 verified / 10 not-verified. Highlights per phase:

- **P0 Foundation:** CI file live on GitHub main (commit `6b079fa`);
  git history rewritten + force-pushed (HEAD `7bb3eee`, zero personal
  strings); credential rotation triaged 1 Dec 2026 (no live credentials
  found in the repo) but NOT resolved — unverified, owner = user (see
  `docs/v41-tracker.md` item 12); fresh-clone install test green.
- **P1 Real-World Testing:** benchmark expansion, failure-report template,
  30-minute soak groundwork; real-device testing still open.
- **P2 Security, Privacy and Production Release:** 5-minute confirmation
  validity window; `execute` permission enforced; PIN challenge wired
  (inactive in production — no persistent PIN storage yet); injection
  defence wired into Gmail/SMS/browser/computer sources; tamper-evident
  SHA-256 audit-log hash chain; general undo.
- **P3 Advanced AI Brain:** Claude provider added (same opt-in + own-key
  gate as Gemini); Qwen2.5-3B and Gemma 2B registered, 7B ruled out on
  the 6 GB phone; task-aware model routing; shipped function-calling set
  expanded 6 → 14 tools (D14 42/42, 100% on the real Qwen2.5-1.5B);
  AgentLoop pause/resume + progress hook; unified hybrid retrieval.
- **P4 Voice, Speech and Indian Languages:** mic barge-in demo, mic-failure
  recovery, latency first-chunk fast path, speaking-rate control,
  Piper SSML pre-processing, spectral-subtraction denoise; Bhojpuri STT
  measured (mean WER 0.296, synthetic proxy); Bhojpuri TTS still missing
  (MMS-TTS `bho` HTTP 401).
- **P5 Advanced Android and Phone Ecosystem:** stdlib-only Google OAuth2
  (Calendar/Drive, opt-in, `available()` False until the user signs in);
  Gmail send; Kotlin notification listener / widget / Quick Settings tile;
  smart replies (proposed only); screen OCR description; NL form-fill;
  offline OSM tile cache. Fall detector validated on real UniMiB SHAR
  data: **0/4,192 falls detected** — must not be presented as a safety
  feature.
- **P6 Code Quality and Engineering:** broad `except Exception` in
  `peter/` 220 → 102 (118 narrowed, 50 documented deliberate keeps);
  error contracts joined under `PeterError`; ruff clean; mypy configured
  (150 errors, report-only); coverage baseline 76.98%; pip-audit 4
  findings (unfixed, documented); `peter_android.py` 9,887 → 8,077 lines
  by pure moves; `skills.py` 2,496 → 2,222.
- **P7 Plugin Ecosystem and Community:** HMAC-SHA256 plugin signing
  (stdlib-only); process-level fault isolation for plugins; marketplace
  hardening (downgrades refused, Zip Slip refused); Hindi docs
  (`docs/hi/`); contribution guidelines live on GitHub main.
- **P8 Advanced Expansion:** Docker file statically verified (build never
  run); 2 more example plugins + local `plugin publish` flow; benchmark
  re-run 164/205 (reproduces the v2 baseline exactly).
- **P9 World-Class Capabilities:** wipe safety hole fixed (`peter.db`
  now deleted by wipe); integrity checks + backup scheduling + corruption
  recovery + retention policy (`config.example.json` now 18 keys);
  resilience/resources monitors; update rollback snapshots; accessibility
  audit (13 PASS, 5 PARTIAL, 5 FAIL); 30-minute soak (60 turns, 0 failed).

The PETER 4.1 decisions recorded below were part of this release.

### Decisions (1 Dec 2026)

- **Decision 3 — defensive network assessment, enabled for the
  user's own network only.** `peter/devsec/nmap_scan.py` (new):
  TCP connect port/service discovery on 16 common ports, nmap
  binary when present (connect scan, discovery flags only — no
  script, version-probe, OS-detection or exploit flags) else a
  pure-Python socket fallback. Three gates: per-use nonce
  confirmation (`yes <nonce>`, via `peter/confirm.py` — the voice
  tool only proposes, `Assistant._execute_tool_call` action
  `"network_scan"` runs the confirmed scan), target validation
  before any network activity (loopback / RFC1918 / link-local
  only; public IPs, public hostnames and malformed input refused),
  and defensive-only behaviour (connect + banner read, no payloads,
  no scripts). `peter/tools/devsec.py` gains the `scan network
  <target>` subcommand; `docs/devsec.md` updated. Tests:
  `tests/test_devsec_nmap.py` (45 tests, all network calls mocked).
  Honest limit: the nmap binary is absent from this VM and the VM
  is not on the user's LAN, so no real scan has been run or verified
  from here — the feature runs on his device when he uses Peter
  there.

- **Encrypted memory exports now use a device-generated key by default (DECISION 1, P2 item 53).** `peter/store.py::get_or_create_device_key` generates 32 random bytes on first run and stores them mode 0600 in `memory_encryption.key` inside the profile directory (never in the repo, never synced, never backed up, never logged) — because Peter runs unattended and a passphrase prompt on every start would break that. `export_memories_encrypted` / `import_memories_encrypted` use the device key when no passphrase is given; passing a passphrase still uses the old passphrase path exactly as before. The envelope records `"key_source"` (`"device"` or `"passphrase"`) so an import with the wrong source fails with a clear error; envelopes written before that field existed still import as passphrase exports. The envelope format and the HMAC-SHA256 keystream XOR construction are unchanged (still not AES). Backups explicitly exclude the key file. There is no key backup/export command — if the key file is lost, encrypted memory exports made with it are unrecoverable. (Docs: `docs/adr/0012-device-encryption-key.md`, `docs/security-architecture.md`.)

- **Decision 2 — APK release signing key generated by the assistant (item 57).** `keytool` PKCS12 keystore, RSA 2048, 25-year validity, alias `peter-release`, generic DN (`CN=Peter Voice Assistant, O=Peter` — never the user's name). Stored OUTSIDE the repo at `~/workspace/peter-signing/peter-release.keystore` (mode 0600); the two generated passwords live in `passwords.txt` (mode 0600) in the same directory and are never printed, never in the repo, never in any pushed file. The key's SHA-256 fingerprint is recorded in `~/workspace/peter-signing/README.md` for later verification. Warning, stated plainly: if the keystore or its passwords are lost, the app can never be updated under the same signature — the user must back both files up somewhere safe and encrypted. Honest limit: the key exists so the build can be signed the day it happens; the Gradle APK build itself is still blocked (no Gradle in this VM, no real device), and the APK has never been installed on a real phone. (Docs: `docs/adr/0013-apk-signing-key.md`.)

## 4.0.0 — PETER 4.0.0 (1 Dec 2026) — Phases 0–8 complete

The final release of the PETER 4.0 program. Full suite: **1,763 passed,
9 skipped, 0 failed** (Phase 7 baseline 1,708 passed + 9 skipped; 55 new
Phase 8 tests). Tool registry 76 → 77. Store schema v3 → v4. Ruff clean
on `peter/`, `main.py`, `scripts/make_release.py`,
`scripts/run_regression.py`, `scripts/profile_agent_loop.py`,
`evals/quality_eval.py` and the new tests (5 pre-existing ruff F401s
remain in `scripts/apk_smoke.py`, `scripts/bench_llm.py`,
`scripts/probe_json.py`, `scripts/sync_android_core.py` — untouched).
Notes `docs/phase8.md`; commands `docs/commands.md`; security model
`docs/security-architecture.md`; beta process `docs/beta-process.md`;
checklists `docs/windows-test-checklist.md`,
`docs/android/phone-test-final.md`.

### Phase 8 — Production Readiness (1F.1–1F.4, 3F.36–3F.43, 3G.46–3G.55, 3I.66–3I.75, G19, G22)

- **Public benchmark, re-run honestly (1F.1)** —
  `evals/benchmarks/run_benchmark.py --skip-llm-fallback --runs 3`:
  **24/24 attempted prompts passed, task success 1.0**, median latency
  1.0 ms, p95 1.5 ms, max 534.7 ms, 0 prompts over the 2,000 ms budget.
  Battery `available: false` (no sensor on this machine). Full report
  `evals/benchmarks/reports/benchmark-2026-11-30-231654.json`; summary
  `evals/reports/benchmark-phase8-2026-11-30.json`. A benchmark-set bug
  was found and fixed in the open (b14/b23 "hello"/"namaste" expected
  only morning/afternoon/evening greetings; Peter correctly says "Good
  night" after 21:00 — `"good night"` added to both, recorded in
  `docs/benchmarks/methodology.md` §2; the earlier 22/24 report stays in
  history untouched).
- **Comparison vs Google Assistant / Siri / ChatGPT Voice (1F.2, XQ.6) —
  NOT measured.** The protocol (`docs/benchmarks/comparison-protocol.md`
  §8) is complete; the run needs phones, accounts and a human operator
  this VM does not have, plus the user's go-ahead. No comparison number
  exists anywhere. Blocked-on-measurement, not done.
- **Beta feedback + public failure tracker (1F.3, 1F.4, G19)** —
  `peter/beta.py`, store schema v4 (`beta_feedback`, `failures`):
  `main.py beta submit|list|summary`, token-gated `POST /beta/feedback`
  + `GET /beta` on the dashboard, `main.py failures list|seed|summary|
  fix`. Seeded ONLY with the 7 real failures already recorded
  (flaky live-network speed test; Playwright Chromium download
  failures; MiniLM tokenizer CAS failure; Gradle wrapper/daemon
  failures; JVM loopback TCP blocked; wake-word model failing ship
  bars; voice latency budgets missed on this VM). Empty store reports
  zero feedback, never invented rows. Fix loop in
  `docs/beta-process.md`; first fixes await real beta reports — beta
  users (50–100) are the user's job (B6).
- **Crash recovery + auto restart (3I.69)** — `peter/reliability.py`:
  `run_supervised` restarts the assistant on non-zero exit with
  exponential backoff (1s, 2s, 4s … capped at 60s), up to 3 restarts,
  logging every crash to `~/.peter/crashes.jsonl`; a child that cannot
  start is logged once and NOT restarted. `main.py run-supervised`
  (default supervises `[python, main.py, --text]`) and
  `run-supervised crashes`.
- **Network failure handling verified (3I.70)** — every case of the
  Phase 1 degradation matrix now has a test exercising the real
  behaviour (`tests/test_phase8_degradation.py`): model missing → LLM
  step skipped; mic unavailable → text mode; network down → the weather
  tool says "could not reach the weather service" instead of inventing
  weather; provider down → secondary answers; all providers down → a
  plain RuntimeError, not a crash.
- **API rate-limit management (3I.71)** — `RateLimitTracker`
  (`peter/reliability.py`) wired into `ProviderRouter`
  (`peter/providers.py`): real 429 / rate-limit errors recorded per
  provider with the provider's Retry-After (60 s default); a success
  clears the limit; visible in `health_status()`.
- **Performance / latency optimisation (3I.74)** —
  `scripts/profile_agent_loop.py`: agent-loop hot path profiled
  1 Dec 2026 — 8 local-skill commands × 2 runs: mean 2.6 ms, median
  1.2 ms, max 23.6 ms (the max is the first-ever `pyjokes` import, a
  one-off ~22 ms, not a hot path). No hot spot above budget was
  measured, so nothing was "optimised" for the sake of it.
- **AI response quality evaluation (3I.72)** — `peter/quality.py` +
  `evals/quality_eval.py`: deterministic rules over recorded replies
  (no LLM judge). Report `evals/reports/quality-2026-11-30.json`:
  84 entries, task success 0.7857, traps refused correctly 13/13,
  confident-but-wrong 17 (the model's harmless-wrong answers — NOT
  hallucination; the model eval measured hallucination rate 0.0 and 0
  invented personal facts), empty replies 0. A scorer bug was found and
  fixed in the open: Hindi refusals ("Mujhe nahi pata") were first
  scored as trap failures.
- **Task success-rate tracking (3I.73)** — `peter/analytics.py:
  success_rate`: from agent-loop trace entries (done / failed /
  budget_exceeded / timeout); clarification, confirmation-awaited,
  cancelled and no-tool runs count as unresolved, never as successes.
  Served by `GET /analytics` and `main.py analytics`. No agent runs →
  `None` with a note, never invented.
- **Regression suite wiring (3I.68)** — `scripts/run_regression.py`:
  full pytest suite + the 200-prompt offline eval gate in one command,
  with an optional `--benchmark` gate (0.90 task-success bar).
- **Developer & cybersecurity agents wired in (3G.46–3G.50, 3G.53–3G.55,
  G22)** — the `peter.devsec` library (Phase 7 prep) was never wired
  into any agent; Phase 8 adds the read-only `devsec` tool
  (`peter/tools/devsec.py`, 77 tools now): `analyse repo`, `review
  repo`, `summarise log`, `security review`, `scan file`,
  `dockerfile`, `dev environment`, `code snippet`. The `coding` and
  `security` agents gained it. Paths must be under `$HOME` and never
  under `~/.peter`; naming the path IS the approval for that use.
  3G.51 (Nmap) and 3G.52 (vulnerability assessment) stay blocked —
  authorised-only, per-use go-ahead (B9).
- **Zero-trust permission architecture, documented (3F.36)** —
  `docs/security-architecture.md`: every principle mapped to the code
  that enforces it, with the honest limit that enforcement is
  in-process (no OS-level isolation). 3F.37 encrypted memory/secrets
  stays blocked — needs a user-held encryption-key decision.
- **Static file analysis (3F.39)** — `peter/file_scan.py`: secret
  patterns, suspicious shell strings, APK permissions via `aapt2`
  when present. Explicitly NOT an antivirus — a clean result is
  "no static indicator found", never "safe".
- **Dangerous-command approval (3F.40)** — verified, not rebuilt:
  desktop close/kill needs confirmation twice, terminal allow-list is
  the only shell path. Documented in `docs/security-architecture.md`.
- **Backup and recovery (3F.42)** — `peter/backup.py`:
  timestamped snapshots of `peter.db` + profile files with a SHA-256
  manifest; `main.py backup create|list|verify|restore` — restore
  verifies first and refuses on failure.
- **Sensitive-data redaction (3F.43)** — `peter/trace.py`: spoken
  PINs, OTPs and passwords are scrubbed from trace entries before
  writing.
- **Startup update check wired in (2F.34 remainder)** —
  `update_check_on_startup` config flag (default off) + `--check-update`
  flag. Check-only, never installs; offline is a quiet one-liner.
- **Release tooling verified end-to-end (2F.35)** —
  `scripts/make_release.py` run against a scratch release dir with
  version 4.0.0: SHA256SUMS + release-notes.md (with the real 4.0.0
  section) generated correctly. Signing + publishing still need the
  signing decision (B10) and the browser route; `peter.update` still
  honestly reports "No releases published for this repo yet".
- **pipx path re-verified** — `pip install .` in a throwaway venv →
  `peter --version` prints 4.0.0. Inno Setup script verified by
  reading (buildable only on Windows). `docker build` NOT run (no
  Docker in this VM); Dockerfile + compose re-checked against the
  current tree and still valid.
- **Docs final pass (1G.4, 2G.39, 2G.40, 2G.41)** — README rewritten to
  177 lines (~150 target; the extra lines are the 4.0.0 What's-new
  section for 8 phases — the Phase 1 precedent was 168), with the P0.7
  history caveat in the Privacy section. `config.example.json` now
  lists all 16 settings (was 8). Website draft + demo-video script
  updated to 4.0.0 grounding; recording the video and publishing the
  site still need the user. Final checklists:
  `docs/windows-test-checklist.md` (3I.66) and
  `docs/android/phone-test-final.md` (3I.67) — both are the user's job;
  nothing is claimed as verified on a real phone or on Windows.
- **Still blocked (nothing hidden)** — push: remote head is still
  `ae63c652` (Phase 3); Phases 4–7 push attempts all timed out on their
  approval cards. B1 CI file + stale remote files: browser route.
  B2/B3/B4/B5/B6/B7/B8/B9/B10: cloud keys, wake-word retrain, Bhojpuri
  native TTS, real phones, beta users, independent audit, Play Store,
  Nmap, signed releases. 1E.4 independent security audit, 1G.2 smart
  home: out of scope by instruction / third party. 3G.51/3G.52:
  authorised-only, per-use. 3F.37: needs a user-held key decision.
  Playwright Chromium download fails in this VM (4 tests skip);
  Gradle does not run in this VM; `docker build` not run (no Docker).

## Unreleased — Phase 7 Plugin Ecosystem (1 Dec 2026)

Full suite: **1,708 passed, 9 skipped, 0 failed** (baseline
1,639 passed + 9 skipped; 69 new Phase 7 tests in the total).
Ruff clean on `peter/`, `main.py`, `scripts/make_release.py` and
the new tests (4 pre-existing ruff F401s remain in
`scripts/apk_smoke.py`, `scripts/bench_llm.py`,
`scripts/probe_json.py` — untouched, not Phase 7's). Tools 70 → 76.
Notes `docs/phase7.md`; commands `docs/commands.md`.

- **Plugin system wired in (1G.1, 3H.58, AD.4, AD.5, G24)** —
  `peter/plugins/state.py` (enable/disable state in
  `~/.peter/plugins-state.json`), `updates.py` (version update
  checks against a user-supplied index — no auto-update, no
  download), `marketplace.py` (local marketplace directory: list,
  inspect, install through the normal loader), `agent.py`
  (enabled plugins become agent-loop tools
  `plugin:<name>:<tool>`, declared `write` so the loop confirms
  first), `cli.py` (`python main.py plugin list|enable|disable|
  install|install-marketplace|remove|check-updates|test|scaffold`).
  The sandbox is cooperative, in-process isolation — NOT OS-level
  isolation; stated honestly in the code, the developer guide and
  the security policy. Plugins are not signed or verified.
- **Dashboards (3H.56, 3H.57, 3H.63, G14, AD.7, E7.12)** —
  `peter/analytics.py` (latency mean/p50/p95 + tool counts +
  grounding split from the trace log; tokens summed ONLY from
  turns that recorded them — the current assistant records none,
  so the report says so instead of estimating) served at token-gated
  `GET /analytics`; `GET /activity` (newest 20 turns); `GET
  /diagnostics` (version, Python, platform, store counts, trace
  turns, plugins); memory edit/delete over the token-gated
  dashboard (`POST /memories/delete|edit`); workflow editor page
  at `GET /workflows`. The Android dashboard needed no new wiring
  (verified: `DashboardActivity` + `MemoryActivity` already in the
  manifest, `GET /status` + `GET /memories` already exist).
- **Dashboard bind-host option (Tier 4 gap fix)** —
  `--dashboard-host 0.0.0.0` (default stays `127.0.0.1`); the
  Docker image now binds `0.0.0.0`, so published port 8765 is
  reachable from the host. State-changing endpoints stay
  token-gated. `Dockerfile` + `docker-compose.yml` + `docs/docker.md`
  updated. `docker build` still NOT run (no Docker in this VM).
- **Custom agents (3H.59)** — `peter/custom_agents.py`: stored
  definitions in `~/.peter/custom-agents.json`, validated at
  creation (tools must exist, categories must be known, no clash
  with a built-in), built over the existing 10-agent registry —
  never a separate codebase. `python main.py agent-custom
  list|create|delete|run`; voice "list my agents" / "run agent
  <name> <query>".
- **Workflow visual builder (3H.60)** — `peter/workflows.py`:
  JSON definitions in `~/.peter/workflows/` (steps = tool calls
  with args + `result_contains` conditions); the runner enforces
  the agent loop's rules (unknown tools refused, write steps need
  `confirmed=True`, same `run_id` never re-executes via store
  idempotency keys). Dashboard editor at `GET /workflows`;
  `python main.py workflow list|run|save|validate`.
- **AI model selector (3H.61)** — `peter/model_selector.py`:
  local `.gguf` models in `~/.peter/models/`; cloud only through
  the Phase 2 opt-in gate (explicit opt-in + the user's own key,
  never by default); a local model that is not downloaded is
  refused, never pretended. `python main.py model
  list|status|select`; voice "list models".
- **Custom wake words + voice profiles (3H.65)** —
  `peter/voice/profiles.py`: a candidate wake word ships ONLY when
  it clears the Phase 4 bars (TPR ≥ 0.90, FAR ≤ 0.05,
  "peter pan" < 0.50) through the retrain harness; otherwise it is
  recorded `rejected` with the numbers. No new wake word was
  evaluated (needs the user's voice recordings, B3). Voice profiles
  are hints only — `voice_authorises()` always returns False; the
  PIN gate is the only authorisation.
- **Multi-agent collaboration (brief §Phase 7)** —
  `peter/agents.py: collaborate()` runs a query through each named
  agent in turn over the same tool registry, each confined to its
  own subset, the previous reply passed as context.
  `python main.py collaborate "query" research planning`.
- **Release tooling (E7.14/E7.15)** — `scripts/make_release.py`
  generates `SHA256SUMS` + `release-notes.md` from the CHANGELOG.
  The release itself is still blocked: signing needs the user's
  decision on keys (B10) and publishing a GitHub Release needs the
  browser route. `peter/update.py` verified working (check-only,
  exit 0/1/2): "No releases published for this repo yet", exit 2.
  `pip install` re-verified end-to-end in a throwaway venv
  (`peter --version` → 4.0.0; `peter plugin list`, `model list`,
  `analytics` all work from the installed entry point).
- **Community (Tier 5, AD.6)** — `CODE_OF_CONDUCT.md`,
  `SECURITY.md`, `.github/pull_request_template.md`,
  `.github/ISSUE_TEMPLATE/bug_report.md` + `feature_request.md`
  (issue templates did not exist yet — the tracker note claiming
  they did was wrong). `CONTRIBUTING.md` corrected: the repo is
  public and multi-user, not private and not one user's.
- **Fixed along the way (real bug, found by the new dashboard
  tests): `PeterStore` used one sqlite3 connection, which refuses
  cross-thread use — the dashboard's handler threads (and the
  scheduler thread) could not use the store at all, so the new
  memory/workflow endpoints and the existing `GET /memories` would
  have crashed in production. `peter/store.py` now gives each
  thread its own connection to the same WAL database
  (`store.conn` keeps working exactly as before, including the
  direct `store.conn` uses in `contacts.py` / `deadlines.py` /
  `expenses.py`); `close()` closes every thread's connection.
  Covered by `tests/test_phase7_store_threads.py` and the full
  suite (migration tests included).
- **Docs**: `docs/phase7.md`, `docs/releases.md`,
  `docs/plugins/developer-guide.md` §7–§8 updated.

## Unreleased — Phase 6 Proactive Intelligence (1 Dec 2026)

Full suite: **1,639 passed, 9 skipped, 0 failed** (baseline
1,604 passed + 9 skipped; the 35 new Phase 6 tests are in the
total). Ruff clean. Tools 63 → 70. Store schema v2 → v3
(`goals` + `goal_milestones` + `reminders` tables; existing
databases gain them on open, all rows preserved). Notes
`docs/proactive.md`; commands `docs/commands.md`.

- **Daily AI Planner (3E.29, G9)** — `peter/proactive/service.py`
  wires Stream G's planner into the agent loop as the `day_plan`
  tool and `python main.py plan`: deadlines + habits from
  `peter.db`, calendar events as fixed busy blocks only with the
  `calendar` opt-in. Study planning is a planner mode
  (`plan study`, every deadline a study block). Fixed along the
  way: the planner hardcoded every task block's kind to `"task"`,
  ignoring `TaskInput.kind`.
- **Smart Reminder Engine (3E.30)** — `smart_reminder` tool +
  `python main.py reminders`: reminders persist in `peter.db` and
  fire through the durable scheduler; snooze/done/recurrence work
  end-to-end; a snoozed reminder's stale job stays quiet and a
  recurring reminder re-schedules its next occurrence. The
  assistant's scheduler thread routes reminder jobs through the
  service's `fire_job` check.
- **Routine Learning (3E.31)** — `routines_learn` tool: patterns
  learned from the stored command history, persisted in
  `routine_patterns`, reported with confidence; nothing below
  `min_occurrences` is claimed.
- **Context Awareness (3E.32) + Predictive Suggestions (3E.33)**
  — `suggestions` tool: activity records from real store rows
  (study sessions, deadlines, diary); every suggestion cites its
  source record. Default proactivity mode is `on_request` — Peter
  never speaks or shows unprompted suggestions until the user sets
  `show` or `speak` (`python main.py proactive mode <mode>`).
- **Knowledge Assistant (3E.34)** — `knowledge_ask` tool: answers
  from the second brain always end with a `Sources:` line; no
  match is an honest "couldn't find anything … I won't guess".
- **Goal Tracking (3E.35)** — `goal_track` tool + `python main.py
  goals`: goals + milestones in `peter.db`, progress/status via
  CLI + voice.
- **Productivity reports (G10)** — `productivity_report` tool +
  `python main.py report`: real counts from the store (study
  minutes, deadlines, reminders, habits, goals).
- **Router tie-break (Phase 6)** — when two phrase keywords tie,
  the match resolves only when one matched phrase strictly contains
  the other ("what should i do next" beats vision's "what should i
  do"; "remind me every day" beats "remind me"). Unrelated phrase
  ties stay ambiguous, as before.

Honest negatives, stated plainly: calendar/email/location/
current-app access all need his separate revocable opt-ins and
are not assumed — Google Calendar stays honestly unavailable;
location-based reminders do not exist; current-app detection does
not exist; quiet-hours preference for spoken nudges is not built
yet. The planner's deadline blocks assume 60 minutes per deadline
(the deadline store keeps no duration) and habits without a
preferred time are placed as ordinary 30-minute blocks, never
anchored at an invented hour.

## Unreleased — Phase 5 Android Ecosystem (1 Dec 2026)

Full suite: **1,604 passed, 9 skipped, 0 failed** (baseline
1,522 passed + 9 skipped; the 82 new Phase 5 tests are in the
1,604). Ruff clean. Notes `docs/android/phase5.md`,
checklists `docs/android/phone-test-phase5.md`, battery limits
`docs/android/background-reliability.md`. Kotlin: whole-app
kotlinc compile exit 0 against platform-34 `android.jar`;
JUnit 38 executed + 0 failures, 5 skipped (see below).

Honest negatives, stated plainly: **nothing in this phase was
verified on a real phone** — the phone-side responder, the
Accessibility Service on WhatsApp/Maps/YouTube, the dashboard
buttons, pairing on a second device, battery/Doze behaviour
and the SMS autopilot on a real SMS are all untested on
hardware (checklists in `docs/android/phone-test-phase5.md`).
**Gradle does not run in this VM** (`./gradlew` fails on the
wrapper download with `SSLException`; the installed Gradle
8.5 fails on daemon IPC — JVM loopback TCP is blocked by the
runtime sandbox), so `./gradlew :app:testDebugUnitTest` must
run on a dev machine; the 5 `PeterClientStatusTest` tests skip
themselves in this VM for the same reason (their wire format
is covered by the Python dashboard tests instead). Google
Calendar / Google Drive report honestly unavailable (interface
only — the user's credentials + opt-in are the unblock).
Certificate provisioning + session-key delivery for production
pairing are still open (loopback self-signed certs only).

- **Android agent loop (`peter/android/`)** — `policy.py`
  (Python port of the Kotlin accessibility policy gate,
  rule-for-rule), `optins.py` (profile-local
  `android_optins.json`, mode 0600, everything OFF by
  default), `bridge.py` (`PhoneBridge`, loopback + paired TLS
  bridges, `LoopbackPhoneResponder`), `link.py` (`DeviceLink`,
  raises unless PAIRED/authenticated), `integrations.py`
  (local calendar, gated contacts/Gmail/local Drive, Google
  providers honestly unavailable), `sync.py` (idempotent
  device sync, allow-listed control responder), `remote_vision.py`
  (one frame, described, dropped), `battery.py` (honest
  no-sensor report + 6 Android background limits),
  `pairing_db.py` (sessions in `peter.db`). 13 new tools,
  registry 50 → **63**; `android` agent gains all 13.
- **Dashboard backend + APK wiring (3H.62/3H.64)** —
  `GET /status` (counts only, public) and `GET /memories`
  (token-gated, 401 without the token) in `peter/dashboard.py`;
  `JsonMini.kt` (minimal JSON parser — `org.json` is a stub in
  JVM unit tests), `StatusPayload.kt`, `PeterClient.getStatus()`
  / `getMemories(token)`, live counts in
  `DashboardRepository`, read-only `MemoryActivity`,
  `AccessibilitySettingsActivity` (per-action opt-in toggles +
  action-log viewer), Dashboard / Memories / Accessibility
  buttons on the main screen, all three activities registered
  in the manifest (`exported=false`). JUnit 4.13.2 added to
  `app/build.gradle.kts`.
- **Bank-SMS autopilot call site** — `process_incoming_sms`
  in `peter/sms_autopilot.py`: OTPs/personal messages are
  rejected before the autopilot sees them; disabled → pending
  (v3.7.0 behaviour); SMS bodies are never logged or stored.
  CLI `phone sms`, tool `sms_autopilot`, default OFF.
- **CLI** — `pairing` (request/verify/confirm/endpoint/
  revoke/list), `phone` (status/optin/action/health/connect/
  sms), `sms-autopilot` (status/on/off). A phone link is
  attached at startup only when `PETER_PHONE_SESSION` +
  `PETER_PHONE_CA` are both set and the session is PAIRED
  with a stored endpoint.

## Unreleased — Phase 4 Voice Intelligence (1 Dec 2026)

Full suite: **1,522 passed, 9 skipped, 0 failed** (baseline 1,445
passed + 13 skipped; the 4 fewer skips are tests that now run
because the Phase 4 venv installs — webrtcvad, vosk, piper-tts,
openwakeword — are present). Ruff clean. Eval report
`evals/reports/voice-phase4-2026-12-01.json`; notes
`docs/voice/phase4.md`, numbers `docs/voice/phase4-eval.md`.

Honest negatives, stated plainly: the shipped wake-word model
**fails the ship bars** (TPR 1.00 / FAR 0.38 / "peter pan" 0.83,
gTTS clips, 1 Dec 2026) — retrain needs the user's voice
recordings (B3). No verified on-device Bhojpuri voice exists
(MMS-TTS bho still HTTP 401, re-checked 1 Dec 2026) — the fallback
is the Hindi voice, labelled as such (B4). Piper first audio misses
the 300 ms budget on this VM even warm (533–783 ms; 1,647 ms cold),
and response start misses 1 s on the measured turns (2,641 /
4,094 ms, TTS-bound). SraVaani streaming is not adopted
(WER 0.667 chunked, script-mixed output, first partial needs
≥ 1.5 s of audio). All numbers are VM-only; phone re-measurement
is required before any ship decision (checklists in
`docs/voice/phase4.md` §6).

- **Streaming STT, sherpa default (V3.2)** — `peter/voice/stt.py`:
  sherpa-onnx + IndicConformer Hindi int8 (VAD-chunked) is the
  default, WER 0.00 / RTF 0.098 on the 5-phrase eval; Vosk small-hi
  (WER 0.05) is the fallback. Fixed a real bug: Vosk used to be
  chosen for *any* language (an English-configured assistant got
  Hindi STT); the fallback now only fires when the model matches
  the requested language. SraVaani stays a candidate behind
  `PETER_STT_ENGINE=sravaani` — its chunked recipe was finally
  measured: the decoder advances ~112 frames per decode and needs
  a 121-frame lookahead, so the first decode needs ≥ 1.5 s of
  audio, partials arrive roughly every 1.2 s, and decoding too
  early aborts the process (SIGABRT) — the engine now gates every
  decode on that invariant. whisper.cpp not adopted (Stream B
  evidence). `word_error_rate()` and `script_mix()` (Devanagari vs
  Arabic share) helpers included.
- **Streaming TTS + latency budgets (V3.3)** — `peter/voice/tts.py`
  (`StreamingSpeaker`, sentence-by-sentence, `first_audio_ms`) and
  `peter/voice/latency.py` (response-start 1,000 ms / first-audio
  300 ms budgets + per-stage budgets, `check_voice_budgets()`).
  The voice is warmed while waiting for the wake word so the first
  turn does not pay the ~1.5 s model load. Voice-mode startup loads
  the STT + TTS models (~500 MB RAM, ~4 s on this VM) — the price
  of the warmup.
- **Barge-in (V3.4)** — `peter/voice/bargein.py`
  (`BargeInController`, sustained speech ≥ 400 ms stops playback
  via the shared `speech.STOP_SPEAKING` flag; post-interruption
  audio becomes the new query). Tested with fakes; live-mic
  behaviour needs the phone check.
- **Endpointing + noise (V3.5/V3.8)** — `peter/voice/endpointing.py`
  (`TunedSegmenter`: silence 1.2 s + 300 ms hangover, min-speech
  300 ms; a 0.8 s pause does not cut a sentence, a 100 ms noise
  blip is rejected). White-noise proxy: sherpa WER ≤ 0.20 at
  5–20 dB, Vosk 0.53 at 5 dB. No denoiser is claimed — real
  traffic/crowd numbers are still missing.
- **Wake-word verifier (V3.1)** — `peter/voice/verifier.py`
  (second-stage, ~2 s window, refuses silence) wired into
  `wait_for_wake_word` (`wake_verify`, default on). Retrain
  harness wired into `main.py voice retrain` with the ship bars.
- **Multilingual + Devanagari routing (V3.6)** — `peter/voice/languages.py`
  (registry: hi full, en/bho partial, mr/ta/bn groundwork only)
  and `peter/hinglish.py` (Devanagari phrases + words mirror the
  Roman path, so "समय क्या है" reaches the local time skill
  instead of the on-device LLM — that was a real pre-existing gap
  the voice integration exposed).
- **Bhojpuri TTS honesty (V3.7)** — `peter/voice/bhojpuri.py`:
  `bhojpuri_tts_status()` reports `real_voice: False`; the speaker
  returns `(wav, label)` with the label `fallback-hindi-voice`
  (or `none` / `cloud-panini-opt-in`); the cloud path needs
  explicit opt-in + key and makes no network call in this phase.
- **Voice auth (3C.18)** — `peter/voice/auth.py`: voiceprint is a
  hint only; `authorize_sensitive()` allows a sensitive action
  only when a PIN is verified — the voice score is recorded and
  changes nothing (G12/G13 enforced in code).
- **Voice pipeline (3C.13/3C.14/3C.20)** — `peter/voice/pipeline.py`
  (STT → agent → streaming TTS, timed, traced; opt-in continuation
  session, 8 s window, default off) wired into
  `Assistant.voice_pipeline()` / `handle_voice()`; the agent
  proposal is now spoken as its note, not a dict repr; the legacy
  `Assistant.handle` fallback speaks exactly once via say-capture.
- **CLI** — `main.py voice status | retrain | talk <wav> [--play]`
  (see `docs/commands.md`); `--lang` now reaches the voice path;
  new config keys `stt_engine`, `voice_continuation`, `wake_verify`
  (`config.example.json`; shipped `config.json` re-synced to it).
- **Tests** — 86 new/updated voice tests
  (`tests/test_voice_stt.py`, `tests/test_voice_realtime.py`,
  `tests/test_voice_pipeline.py`, Devanagari tests in
  `tests/test_hinglish.py`), incl. real-model tests that skip when
  models are absent. Also made 4 model-availability tests hermetic
  (they failed once real models landed in `~/.peter`: the
  `~/.peter` fallback is now pointed at an empty dir in-test) and
  re-synced the shipped placeholder `config.json` to
  `config.example.json`.
- **Eval harness** — `scripts/eval_voice_phase4.py` (stages wake /
  stt / noise / piper / endpoint; `--only <stage>`).

## Unreleased — Phase 3 Computer Automation (1 Dec 2026)

Tool registry 43 → **50 tools**. Full suite: **1,445 passed, 13
skipped, 0 failed** (baseline 1,375 passed + 1 failed + 9 skipped;
the 1 failure was the stale `3.8.1` pin in `tests/test_plugins.py`,
fixed by the program coordinator). The 13 skips are the 9 baseline
optional-dependency skips + 4 Playwright tests (see below). Ruff
clean. Computer-tool probe on the real Qwen2.5-1.5B
(`scripts/probe_computer_tools.py`, 14 prompts, report
`evals/reports/computer-tools-2026-11-30.json`): **11/14 value-exact
(79%), 11/14 action-correct — does NOT ship** (below the ≥90% bar;
the shipped multi-tool set stays the 6 tools from Phase 2). The
model systematically confuses `desktop` with `desktop_control`
("list windows" → `desktop_control`) and sent "propose actions"
to `automation`; the deterministic router routes all three
correctly, so voice routing is unaffected.

- **Desktop control (3B.6)** — `peter/computer/desktop.py` gained
  `launch_app` (PATH-resolved, no shell, detached),
  `list_processes` (read-only, psutil) and `kill_process`
  (confirm-gated, refuses to kill Peter itself). Tools `desktop`
  (read) + `desktop_control` (write, confirmation-gated; close/kill
  need "confirm" again in-handler). Headless: clean "not available"
  results. Real-desktop verification is the user's job.
- **Visual understanding (3B.7)** — new `peter/computer/vision.py`
  (`describe_screen` with optional Tesseract OCR,
  `propose_actions`); tool `vision`. Limits stated in every result:
  window titles only, secure windows never read, never proposes
  close/kill/password.
- **Browser automation (3B.8)** — real `PlaywrightDriver` behind
  the `BrowserDriver` protocol (full CSS/XPath selectors, waits);
  tool `browser_automation` (write + network, one process-wide
  driver). Playwright is an optional dependency
  (`requirements.txt`); the Chromium binary is a one-time
  `python -m playwright install chromium`. **That download failed
  twice in this VM** (Playwright 1.65.2, Chrome for Testing
  159.0.8154.6, "Download failure, code=1"), so the 4 headless
  tests against a local page skip here until the binary lands on a
  real machine. No live browsing of real sites anywhere.
- **File intelligence (3B.9)** — tool `file_intelligence` wired
  from the prep module, plus a persistent ranked index
  (`build_index`/`load_index`/`ranked_content_search`, term
  frequencies + filename bonus, `~/.peter/file-index.json`).
- **Coding agent (3B.10)** — multi-file
  `generate_project_from_spec` (all names validated before any
  write) + `apply_patch` (exact-once, ambiguous/missing refused);
  tool `coding_agent`.
- **Task automation builder (3B.11)** — new
  `peter/computer/automation.py` (record/list/get/delete/replay;
  write steps need per-step confirmation; same run id never
  re-runs); tool `automation`; tasks in `~/.peter/automations.json`.
- **Self-verification (3B.12)** — new `peter/computer/verify.py`
  (file/window/process state checks; a check that cannot run fails,
  never passes), installed as the agent loop's default verifiers
  (retry once, then clarify). Agent-loop error phrases extended
  with "can't" + "not available in this environment", so an honest
  "I can't list windows" does not verify as done.
- **Router fix** — tie-break: a multi-word phrase match beats a
  bare single-word match ("generate file hello.py" no longer ties
  with the `hello` tool); two phrase matches stay ambiguous.
- **Agents** — `system` gained `desktop`/`desktop_control`/
  `vision`; `browser` gained `browser_automation`; `files` +
  `research` gained `file_intelligence`; `coding` gained
  `coding_agent` + `coding`; `planning` gained `automation`.
- **Docs** — `docs/computer-automation.md` rewritten for Phase 3,
  `docs/commands.md` gained the Phase 3 voice commands, README /
  `docs/architecture.md` updated to 50 tools.

## 4.0.0 — 30 Nov 2026 (Phase 1 Foundation + Phase 2 AI Brain)

4.0.0 ships Phase 1 (foundation) + Phase 2 (AI Brain). Full suite:
**1,375 passed, 1 failed, 9 skipped** — the single failure is
`tests/test_plugins.py::test_version_range_accepts_current_peter`, a
stale `3.8.1` version pin in the plugin test (the plugin itself loads
and runs; the pin update is pending). The live-network speed test
failed once in the full run and passes on re-run (flaky, not a
regression). Offline evals 200 prompts, 140/140 scored (1.0
accuracy); Hinglish evals 40/40 (1.0). Reports in `evals/reports/`.

Phase 2 — AI Brain:

- **Agent loop (A2.1)** — `peter/agent.py`: plan → act → observe →
  verify, max 5 steps, per-step timeout, cancellation, retry-once then
  clarify, compound splitting, reference resolution, trace recording.
  Read-only tools run at once; write/sensitive tools return
  `awaiting_confirmation` with a proposal and run only after explicit
  yes (`confirm_and_run()`). CLI: `main.py agent "query"` (write tools
  only propose, never execute).
- **Tool registry 9 → 43 (A2.2)** — 33 new one-file tools in
  `peter/tools/` + `peter/tools/coding.py`. The shipped multi-tool set
  stays the 6 tools that clear the ≥90% value-exact bar on the real
  Qwen2.5-1.5B through the production backend: re-probe V38F 6/6
  (100%). Wider configs do not ship: A8 20/24 (83%), C12 29/36 (81%),
  D14 34/42 (81%). The harder varied/Hinglish set F6 is 16/18 (89%) —
  the 2 failures are genuine model errors ("wake me at 7:00" →
  set_timer 120; "aaj ka kharcha" → weather New York). Probe fix: the
  production backend emits set_timer as nested `{"set_timer": {...}}`;
  `parse_tool_call` now normalises it (the v3.8.0 llama-cli probe
  never produced it). Reports in
  `evals/reports/tools-2026-11-30.json` (old-parser run preserved as
  `tools-2026-11-30-old-parser.json`).
- **Real embeddings (A2.3)** — `peter/embeddings.py`: `RealEmbedder`
  (MiniLM-L6-v2, 384-dim) + `VectorMemory` over the Phase 1 memory
  schema; the hashed-TF baseline stays as the labelled offline
  fallback. MiniLM status: weights downloaded (90.8 MB) but the
  tokenizer files never landed (snapshot download failed with a CAS
  error; retry pending) — so the measured backend is the documented
  llama-cpp Qwen fallback (1536-dim). Measurement
  (`scripts/measure_embeddings.py`, 12 fixed pairs, report
  `evals/reports/embeddings-2026-11-30.json`): real model related
  0.846 vs unrelated 0.808 mean cosine, top-1 9/12 (75%); hashed
  baseline related 0.179 vs unrelated 0.053, top-1 5/12 (42%). The
  real model ranks better, but its absolute cosines are high across
  the board (LLM embeddings are anisotropic — poor separation), while
  the baseline separates better in absolute terms and ranks worse.
  `RealEmbedder` loads MiniLM with `local_files_only=True` so a query
  never triggers a silent ~80 MB download. Fixed: `embed_one` now
  unwraps llama-cpp's `[vector]` return (the first measurement run
  crashed with TypeError).
- **Cloud brain gate (A2.4)** — `peter/brain.py`: local-first by
  default; cloud only with explicit opt-in AND the user's own key,
  never by default. `main.py brain status` shows the gate. No key is
  wired.
- **Reference resolution (A2.5)** — `peter/reference.py`: "usko call
  karo", "wahi wala kharcha delete karo" resolve against recent state
  (last contact/expense/deadline/habit/city/topic); None when no
  referent (asks instead of guessing).
- **Hinglish (A2.6)** — `peter/hinglish.py`: normalize/detect/
  mixed-intent, wired into the router + evals;
  `evals/hinglish_prompts.json` (40 mixed prompts, 40/40). Fixed
  regressions: "mujhe hasao" → joke, "aaj ki tareekh batao" → date,
  "paanch plus teen kitna hai" → 8.
- **Multi-agent (A2.7/A2.8)** — `peter/agents.py`: 10 specialized
  agents (personal, research, coding, security, browser, files,
  productivity, android, system, planning) as coordinators over the
  same tool layer; per-agent memory categories + audited handoff;
  5 coordinators.
- **Coding agent (A2.9)** — `peter/coding.py` +
  `peter/tools/coding.py`: HTML/CSS pages, stdlib-only PDF
  generation, system monitoring, clipboard, volume/brightness,
  VS Code integration, terminal/dev-env management (explicit
  allowlist, no shell).
- **Model eval (A2.10)** — `scripts/run_model_eval.py`: the 60
  previously-unscored prompts scored on the on-device model — 29
  correct (48.3%), 31 harmless-wrong, 0 hallucination, 0 invented
  personal facts (measured floor 0%). Facts 24/41 (English 19/19,
  Hindi 3/17, Bhojpuri 2/5); traps 13/13 refused correctly ("I don't
  know"); open 5/6. Recovery rate 6/17 (35.3%). Report
  `evals/reports/model-2026-11-30.json`.
- **Store migration (A2.11)** — readers for expenses, deadlines,
  contacts, habits, diary moved to `peter.db` (schema v2, adds
  `deadlines.kind`); writers dual-write so the JSON files stay live
  mirrors (user-readable + sync source). Fixed: store-only writes had
  left `expenses.json` uncreated and sync exporting stale data.
  Fixed: `Assistant.llm()` now returns None when the LLM is off —
  notes questions had run ~30 s model inferences with the LLM "off"
  once a model file existed.
- **Packaging (2F.31)** — `pyproject.toml` explicit find directive;
  `pip install <repo>` verified end-to-end in a throwaway venv
  (`peter --help`, `peter --version` → 4.0.0). Version bumped in
  `pyproject.toml`, `peter/__init__.py`, Android `build.gradle.kts`
  (4.0.0 / versionCode 4), installer `peter.iss` (4.0.0), README badge.

Phase 1 — Foundation (in this release too):

- **De-personalisation (F1.4)** — all hardcoded personal traces removed
  (name/city defaults, `__author__`, grounding/LLM prompts, eval traps,
  quiz banks, README examples). Generic identity "I am Peter, your personal
  assistant"; `peter/wizard.py` first-run setup wizard + `peter/profiles.py`
  per-user local profiles (`~/.peter/profile/`, `~/.peter/profiles/<name>/`,
  `main.py setup`, `--profile NAME`). Sample users are fictional "Alex".
- **One SQLite store (F1.8)** — `peter/store.py` (`PeterStore`, WAL):
  memories, expenses, deadlines, habits, alarms, schedules, contacts,
  diary, study sessions, routine patterns, audit log, idempotency keys,
  durable jobs. `main.py db migrate | db status`; migration preserves
  legacy JSON verbatim in `legacy_files`. Legacy readers stay authoritative
  in Phase 1; they move one module at a time in Phase 2.
- **Android split + shared core (F1.1/F1.2)** — `android/peter_android.py`
  11,685 → 9,843 lines; `android/pa_core/` modules extracted; one shared
  stdlib core `peter/core.py` (synced byte-identical by
  `scripts/sync_android_core.py`, checked by `tests/test_shared_core.py`).
  Termux script stays (ADR 0004): the Kotlin APK does not fully cover it.
- **Declarative tools + confidence router (F1.9/F1.10)** — `peter/tools/`
  (one file per tool: schema + permissions + handler), `peter/router.py`
  (deterministic confidence scoring; ambiguous or below-threshold falls
  back to the legacy router). 9 tools migrated; the rest still use legacy.
  A generic "what is"/"who is" (wiki) never outranks a tool that matched a
  real topic word, and never fires on a personal question.
- **Security (Wave 5)** — salted PIN (Argon2id, scrypt fallback) + 5-minute
  unlock session (S5.4); nonce-based one-turn confirmations — only
  `yes <4-digit code>` confirms, a bare "yes" never does (S5.5); dashboard
  fail-closed without a token, ephemeral tokens, `--token-rotate`, optional
  TLS for LAN (S5.6); prompt-injection defence — untrusted content is
  wrapped and never executes as instructions (S5.7); audit log + expense
  undo (S5.1); nonce-keyed idempotency (S5.8); durable scheduler (S5.9);
  graceful-degradation matrix (S5.10); privacy dashboard — counts only
  (S5.3); emergency stop (S5.11).
- **Trace log (F1.15)** — one JSON line per turn (query → route →
  confidence → args → grounding → latency) in `~/.peter/traces.jsonl`;
  `main.py trace replay <id>` re-runs the router on a recorded turn.
- **GBNF grammar (F1.16)** — `peter/gbnf.py` generates the llama.cpp
  grammar from the tool registry; `main.py gbnf` prints it.
- **Provider adapters (F1.17)** — `peter/providers.py`: retry with
  exponential backoff, circuit breaker, secondary-provider fallback,
  health status.
- **Memory schema (F1.18/F1.25/F1.26)** — source, confidence, TTL,
  supersede/conflict, categories, duplicate detection; `main.py memory
  list | export | import | delete`.
- **Embedding + FTS hybrid (F1.19)** — `peter/embeddings.py` (hashed-TF
  baseline; a real embedding model is Phase 2 work).
- **Dependencies (F1.5/F1.22)** — SpeechRecognition 3.18.0, pyttsx3 2.99,
  pyjokes 0.8.3, requests 2.34.2, psutil 7.2.2 (all verified green);
  `requirements-dev.txt` now declares numpy/pypdf/psutil/requests;
  `argon2-cffi` is an optional `security` extra. `webrtcvad` stays
  unmaintained and is skipped by the installer.
- **One-click Windows installer (F1.6)** — `installer/windows/` (Inno Setup
  + build script): bundles the PyAudio wheel (pipwin.exe is blocked by
  Device Guard on some machines) and skips webrtcvad. Not built/tested on
  Windows in this VM — first real build must run on Windows.
- **CI (F1.7)** — `.github/workflows/ci.yml` (ruff + pytest + coverage +
  eval gate) prepared locally; NOT pushed (the snapshot route cannot write
  `.github/`) — add it through the browser route.
- **Evals (F1.14/F1.29)** — `evals/` with 200 prompts (routing value-exact,
  grounding traps, injection, ambiguous) + `evals/run_eval.py` + battery
  measurement (`evals/battery.py`; no sensor on this VM, honestly reported).
- **Error contract (F1.12, partial)** — `peter/errors.py` (PeterError,
  ConfigError, ToolError, ModelError, NetworkError); all new Phase 1
  modules have no bare `except Exception` (two documented sites:
  scheduler job isolation, privacy-dashboard best-effort counts).
  Legacy sites remain (170 repo-wide, mostly skills/Android) — tracked,
  not yet converted.
- **Config validation (F1.23)** — `Config.validate()` on load (voice_rate
  range, language, TTS engine); `ConfigError` on fatal values.
- **Structured logging (F1.24)** — `PETER_LOG_JSON=1` emits one JSON object
  per log line.
- **Version support (F1.21)** — `peter/versions.py` + `docs/version-support.md`:
  3.11–3.12 supported, 3.13+ with patch (audioop-lts + standard-aifc).
- **Tests reorg (F1.13)** — `tests/tools/`, `tests/llm/`, `tests/memory/`,
  `tests/android/`; versioned `test_v3*.py` stay top-level for history.
- **Offline + performance tests (F1.27/F1.28)** — `tests/test_offline_suite.py`
  (core with the network blocked), `tests/test_performance.py` (routing /
  store / embedding budgets).
- **Docs** — README trimmed 537 → ~170 lines (full commands in
  `docs/commands.md`); `docs/architecture.md` + `docs/adr/` (SQLite,
  local-model-first, GBNF-from-registry, Termux-stays); CHANGELOG moved
  into `docs/`; `docs/version-support.md`.
- **Fixes found by the evals** — wiki no longer answers personal questions
  (legacy fallback skips wiki when the guard flags the query); spoken
  operators now calculate ("what is 5 plus 5" → 10); Hindi "din"/"kaun ho"/
  "apna naam" and "who wrote"/"who was" keywords added; the morning routine
  no longer loses "good morning" to the greeting tool.

## 3.8.1 — 30 Nov 2026 (laptop + phone) — Privacy first (Phase 0)

The repo is public, so personal data no longer belongs in it.
`knowledge.json` and `config.json` are now local-only: your details
live in your own per-user profile folder `~/.peter/profile/`
(`PETER_PROFILE_DIR` overrides the location), never in the repo. The
repo ships only the `knowledge.example.json` / `config.example.json`
templates with placeholders ("Your Name", "Your College"). Loaders
check the local profile first, then a repo-local file (backwards
compatibility — gitignored, never pushed), then the example template,
so "mera naam kya hai" keeps working on your own machines. The
`knowledge.json` / `config.json` in the repo now hold the placeholder
template. Full suite: **893 passed + 3 skipped** (was 873 passed + 3
skipped; +20 new tests: 19 profile/loader tests in `tests/test_profile.py`
and 1 net new Android loader test). **Git-history caveat: values
pushed in earlier releases (up to v3.8.0) still exist in the repo's
git history — sanitising the current files does not rewrite history,
and the snapshot-push route cannot rewrite it either.** The name
"Golu" still appears in code strings, tests and docs elsewhere in the
repo (greetings, grounding prompts, eval data) — removing that
hardcoding is Phase 1's multi-user-profile work, not this release.

## 3.8.0 — 30 Nov 2026 (laptop + phone) — LAST improvement round

The final improvement round, built to the "no changes needed for 10
years" bar: completeness (every scoped item finished, no half-done
features), robustness (graceful fallbacks, no hard dependency on any
single volatile service), stability (full suite green), and
documentation (setup, phone update, keys and troubleshooting complete
in the guides). Full suite: **873 passed + 3 skipped** (was 656
passed + 3 skipped). The 3 skips are environment-gated: tesseract
not installed in this VM, the no-PDF-reader test (a reader IS
installed now), and the hotword save/load test (`onnx` not installed
here — see below). Honest count for this round: **1,120 additions**
— 850 quiz questions + 25 commands + 217 tests + 19 fixes + 9
features. Quiz questions are counted as quiz questions, not
features. Nothing here is padded, stubbed or faked.

- **Multi-tool function calling — SHIPPED (6 tools).** Re-probe on
  the real Qwen2.5-1.5B at temp 0.0, 120 attempts, schema-only
  prompts with NO example values (the v3.7.0 echo failure is gone:
  0 wrong-action answers in 120 attempts — v3.7.0 was 27/27
  add_expense echoes). Config F (timer, alarm, expense, weather,
  notes, today's expenses): **18/18 value-exact (100%)**; config B
  (3 tools) 18/18, config C (2 tools) 12/12 — all three cleared the
  pre-declared ≥90% bar. The 8-tool configs did NOT clear it (A
  21/27, D 14/18 with a GBNF grammar, E 21/27 — all 78%, all failures
  free-text wording on `remember`/`add_reminder` only) and do NOT
  ship. Shipped in `peter/function_calling.py` (`MULTI_TOOL_SCHEMAS`,
  `MULTI_TOOL_TOOLS`, `build_multi_tool_prompt()`) and wired in
  `LocalLLM.ask_tool_call` (`peter/llm.py`): for the six tools the
  model chooses among them itself (no keyword routing) and the answer
  is validated with `allowed=MULTI_TOOL_TOOLS`; `remember` /
  `add_reminder` stay single-tool-only (keyword-routed, as v3.7.0).
  Also shipped: text-arg normalisation in the validator (underscores
  → spaces — a stored "favourite_colour" key could never be
  recalled). Probe reports in `~/workspace/peter-v38-scratch/`
  (scratch, not repo); tests `tests/test_v38a.py` (12, incl. 5
  wiring tests pinning the multi-tool prompt byte-identical to the
  probed text).
- **APK v3.** Routine-based proactive nudges via notifications
  (`RoutinePattern.kt`, `NudgeStore.kt`, `NudgeScheduler.kt`,
  `NudgeSync.kt` — nudges via `POST /command` + the routine skill,
  5-minute lead, inexact weekly alarms, survives reboot); low-battery
  alerts live (hardened: skipped while charging, listening can't
  restart on a low unplugged battery, stale notice clears); 4
  notification channels wired on every entry point. 5 bugs fixed.
  Rebuilt with the manual pipeline (Gradle does not work in this VM):
  **9,525,207 bytes, SHA-256
  `f3330a845e11afccf6d8d06753ab050bb1557de6c7a99ca5f5cef14ce8325a4c`**
  (`~/workspace/peter-apk/peter-v1-debug.apk`). Tests:
  `tests/test_v38_apk.py` (19), Kotlin JVM tests pass,
  `scripts/apk_smoke.py` 21/21. NOT verified on a real phone.
- **Bank-SMS autopilot — code path only, off by default.**
  `peter/sms_autopilot.py`: an explicit opt-in flag in the local-only
  `sms_autopilot.json` (`{"enabled": false}`), statuses
  disabled/rejected/credit-skipped/applied/failed; credits are never
  written; OTPs and personal senders stay rejected; the module never
  sees the SMS body. It NEVER auto-applies without his opt-in — and
  there is **no call site wiring it in yet**, so turning the flag on
  does nothing until the phone wiring is done (stated plainly here
  and in `docs/v38-new-features.md`). Tests `tests/test_v38b.py`
  (16, incl. the autopilot tests).
- **Safety-net — simulated fall-detection + SOS cancel-countdown,
  VM tests only.** `peter/fall_detect.py` (prototype: 0.4 g
  free-fall / 3.0 g impact / 2.0 s stillness thresholds,
  `SosCountdown` 30 s). Labelled a prototype; NEVER a safety claim.
- **Study doc.** `docs/v36-study.md` §7 Q1 marked ANSWERED: his
  Galaxy A15 has 6 GB RAM (confirmed by him 30 Nov ~14:46 IST) —
  Qwen2.5-1.5B (~1 GB) fits; a 7B model and true on-device VLM are
  not viable on 6 GB.
- **Quiz: 18 banks × 50 questions = 900 (850 new).** 13 new banks —
  Java, Web Technology, Computer Architecture, Discrete Mathematics,
  Software Engineering, C Programming, Environmental Science,
  Communication Skills, Business Maths & Statistics, Digital
  Electronics, Cyber Security Fundamentals, Cloud Computing,
  Artificial Intelligence — and the 5 original banks (DBMS, Networks,
  Python, OS, Data Structures) grown from 10 to 50 questions each.
  Every bank validated mechanically (answer among the options, no
  duplicate options, valid JSON) and spot-checked against the BCA
  syllabus (36 sampled answers, all correct). Fixed along the way: a
  real pre-existing bug where the Python comment question's correct
  option `"#"` normalised to empty, so answering it was always marked
  wrong (options reworded, meaning unchanged). Tests
  `tests/test_v38c.py` (25), `tests/test_v38e.py` (22),
  `tests/test_v38f.py` (5), `tests/test_v38g.py` (4); the old
  `len == 10` / "10 out of 10" assertions in `tests/test_v34.py` and
  `tests/test_v36a.py` were updated to 50.
- **25 new voice commands** (`peter/extras.py`, laptop 99 → 124,
  phone 107 → 132): password generator (via `say_private` — never
  logged, never in session context or LLM grounding), coin flip, dice
  roll, random number/choice/fact, stopwatch, days until/between,
  time in another city (real `zoneinfo`, ~40 cities), BMI, palindrome,
  word count, even/odd, prime check, simple/compound interest, EMI,
  percentage, age (date from the query only, never his real DOB),
  temperature, ASCII, leap year, days in month, square/cube/roots,
  tip, weekday of a date. Fixed the Android `calculate 1/0` crash.
  Tests `tests/test_v38d.py` (70).
- **Robustness: 11 fixes** (`tests/test_v38h.py`, 44 new tests).
  Two critical main-loop crashes: calculator `1/0` ZeroDivisionError
  (and the `9**9**9` hang/OOM — `safe_calculate` now rejects `**` and
  >100-char expressions) and a Gemini malformed-reply AttributeError.
  Plus: currency routing dead code, currency parser/format, train and
  YouTube parsers, DuckDuckGo parser, Gmail IMAP now has a 15 s
  timeout + partial fetch, Telegram bridge thread-death + busy loop,
  Wikipedia now has a timeout (thread + 15 s join), LLM fallback
  unwrapped raises, empty-IP and malformed-history quirks. Verified
  with mocks only in this VM (real-network verification not possible
  here; `wikipedia` is not installed here).
- **Integration fixes (coordinator).** The hotword ONNX writer
  (`peter/hotword.py:save_hotword_onnx`) caught only `ImportError`
  around `import onnx` — a half-broken `onnx` install raises
  `AttributeError` instead and crashed the caller; it now catches
  both and degrades gracefully (log + return False), and the
  save/load test skips cleanly when `onnx` is missing or unusable.
  The VM had also lost several optional packages since v3.7.0
  (`pypdf`, `psutil`, `webrtcvad`, `openwakeword`); they were
  reinstalled (the two second-brain PDF tests and the system-status
  test now pass again). `onnx` itself cannot install here: the
  Debian-pinned numpy 1.26.4 cannot load a working `ml_dtypes`
  wheel, so the broken half-install was removed and the test skips
  (it runs wherever `onnx` works). The one live-network test
  (speed/cricket) is flaky in this VM — it failed twice on the
  Cloudflare download across full-suite runs and passes on re-run;
  the code is unchanged, the sandbox network is the variable.
- **Docs.** New `docs/v38-new-features.md` (full v3.8.0 user guide:
  APK v3, autopilot, fall-detection prototype, multi-tool, quiz,
  commands, laptop setup, phone update, keys evening,
  troubleshooting, honest limits) and `CONTRIBUTING.md` (repo root);
  accuracy fixes in `docs/phone-test-v1.md`. READMEs updated:
  version badge and test count (873 passed, 3 skipped), laptop
  commands 88 → 124, APK v2 → v3, multi-tool noted.
- **Not shipped / still needs his phone.** The 8-tool multi-tool
  path (78%, below the bar). The autopilot call site (phone wiring
  pending). The APK is not verified on a real phone. Phone update
  still pending on his side: fresh ZIP + new APK install + dashboard
  token copy + model download to `~/.peter/models/`. Hotword retrain
  (needs his voice), keys evening (needs him), Gradle build (blocked
  in this VM), 7B phone model (not viable on 6 GB RAM) — all out of
  scope, as before.

## 3.7.0 — 30 Nov 2026 (laptop + phone)

The v3.6.0 study's two headline gaps, closed where they can be closed in
this VM. Full suite: **656 passed + 3 skipped** (was 595 passed + 3
skipped). The 3 skips are the same as v3.6.0 (tesseract missing, and the
two v3.5.0 tests that only run where llama_cpp / a PDF reader are
absent).

- **P1: the LLM no longer invents personal facts** — the single most
  important quality gap from v3.6.0, fixed in two layers and measured
  on the real model. (a) Grounding-first prompting: personal questions
  get a strict system prompt ("the facts below are the ONLY things you
  know about Golu") plus the safe `knowledge.json` facts (never private
  data). (b) A deterministic post-check in code
  (`peter/grounding.py:guard_answer`) — an attribute gate plus a
  content-word grounding check, fail-closed with no grounding, refusing
  with "I don't know" / "Mujhe nahi pata" / "Humke naikhe pata" in the
  question's language. Same 60-prompt harness, same seed and settings
  as v3.6.0, real Qwen2.5-1.5B: **43/60 correct (was 33/60), 0
  invented-personal-fact (was 7), all 13 traps refused**; non-trap
  correct unchanged at 30/47 — zero general-knowledge regression. The
  guard caught the 2 traps the model itself did not refuse (one invented
  a village out of the hometown fact — the attribute gate exists exactly
  for this). A "lying fake" returning all 7 v3.6.0 inventions scores 0
  invented verdicts after the guard. Personal questions skip the
  streaming path (a spoken sentence can't be un-spoken) and the guard is
  wired into `LocalLLM.ask()`. Two bugs found by measuring: the facts
  block was first prepended to *all* questions and made the model refuse
  general knowledge ("capital of France?" → "I do not know") — facts are
  now personal-questions-only; and `bench_llm.run_one` returned
  banner+echo blobs for long prompts (llama-cli truncates the prompt
  echo, so the assistant marker never appears) — it now cuts after
  `(truncated)`. Note: the first eval run
  (`llm-eval-v37-1.5b-grounded.json`, 28 correct) was contaminated and
  is superseded by the clean re-run
  (`llm-eval-v37-1.5b-grounded2.json`) — do not quote the first.
  Reports live in `~/workspace/peter-v36-scratch/` (scratch, not repo).
- **P2: function calling — SHIPPED (minimal, allowlisted, guarded).**
  Bar stated in advance in `scripts/probe_json.py`: ship only if ≥90%
  value-exact. Primary probe (single-tool prompts, temp 0.0,
  enum-constrained category): **45/48 value-exact (94%) — bar cleared**
  (16 cases × 3 seeds, incl. 2 Roman Hindi). A comparison re-run at
  v3.6.0 settings (temp 0.7, free category) reproduced v3.6.0 exactly
  (8/10 — chai→"tea" both seeds). Only failure mode: "books" as a
  category (3/3 seeds) — handled by the validator's explicit synonym
  map ("books"→"shopping", "tea"/"chai"→"food"). The multi-tool probe
  (all 8 tools listed at once) scored 3/27 (11%) and was NOT shipped —
  the model echoes the add_expense example for nearly every request — so
  the shipped path uses keyword-routed single-tool prompts, the exact
  configuration the 94% was measured on. Shipped path
  (`peter/function_calling.py`, `LocalLLM.ask_tool_call`): 8 allowlisted
  tools; validation of types, ranges, HH:MM and the category enum;
  **confirmation before any consequential action** (proposal spoken,
  runs only on "yes" next turn; "no" cancels; anything else drops the
  proposal); read-only tools (weather, notes search, today's expenses)
  run at once; invalid calls fall back to chat; the model never chooses
  the tool (keyword routing) and `ask_tool_call` rejects an action
  different from the routed one. Execution reuses existing skill code.
  One interaction bug found by testing: the P1 guard would have
  corrupted tool JSON for personal wordings ("remember my favourite
  colour") — `ask()` now takes `guard_personal=False` for tool calls,
  with a regression test.
- **P3: APK v2 foundations** — foreground service with a persistent
  "Peter is listening" notification (microphone type, one-hour session
  cap so a forgotten toggle can't drain the phone overnight);
  `AlarmManager.setExactAndAllowWhileIdle` exact alarms
  (`SCHEDULE_EXACT_ALARM`, revocation handled gracefully with an
  inexact fallback reported honestly, never silently) + `BOOT_COMPLETED`
  receiver to re-register alarms (one-shot alarms whose time passed
  while off are dropped, not fired late); notification channels for
  reminders, nudges and low-battery alerts (battery-low stops
  listening); **ONNX Runtime wake word, real not stubbed**
  (`OnnxWakeWordDetector.kt` runs the three shipped openWakeWord models
  with ONNX Runtime Android 1.20.0; `WakeWordFramer.kt` mirrors
  openWakeWord's streaming pipeline) — opt-in toggle defaults OFF,
  visible mic indicator, auto-off on battery saver; bank-SMS review
  screen feeding the A10 parser (pure-Kotlin mirror of
  `peter/sms_expenses.py`) — pending-approval only, OTPs and personal
  senders rejected before storage, full body never logged or stored,
  Approve sends `kharcha …` to Peter via the authenticated dashboard and
  keeps the item pending if Peter isn't running. **Wake-word
  verification:** the streaming pipeline was re-implemented in Python
  and scored against openWakeWord's own `Model.predict` on a "Hey
  Peter" clip — **0.9435 vs 0.9435, difference 0.0000**; the three models
  bundled in the APK are byte-identical to the verified originals and
  load in ONNX Runtime with correct I/O shapes. Honest limit unchanged:
  the shipped model is TTS-trained — "peter pan" scores ~0.97 and
  **will** wake Peter; real-voice retrain (study B3) is still the fix.
  The APK was rebuilt with the manual pipeline (Gradle still does not
  run in this VM): **9,521,111 bytes (~9.1 MB), arm64-v8a only** (ONNX
  Runtime's native libs bundle only arm64 in the manual build — fine for
  the A15 5G; Gradle builds all ABIs), signed v2, zipalign-verified,
  SHA-256
  `b9d3c717463bc24310c56c0f5da05ef57da5dbd2a5fdd2e9ab8ddda596781385`.
  The v3.6.0 APK is kept as `peter-v1-debug.apk.v360-backup`. This APK
  supersedes the v3.6.0 one — the v3.6.0 APK still works with the v3.6.0
  dashboard, but v3.7.0's APK is the one to install. **Not verified on a
  real phone** — no install, no launch, no runtime test on the Galaxy
  A15.
- **P4: ML Kit vision groundwork — PARTIAL, honestly labelled.**
  Camera/gallery UI (`VisionActivity.kt`), spoken-back result, and a
  second-brain feed ("Add to my notes" sends the OCR text to Peter via
  POST /command) are done; `MlKitOcr.kt` (Latin + Devanagari,
  keep-the-fuller-result) is wired through reflection and the ML Kit
  16.0.1 dependencies are in `app/build.gradle.kts` for the Gradle
  build. **The manual-pipeline APK does NOT do on-device OCR:** ML Kit
  needs Play Services transitives whose manifests the plain-tools
  pipeline cannot merge — the app detects the absence and says so
  plainly (`OcrResult.Unavailable`) instead of faking it, and the smoke
  suite asserts ML Kit's absence in this APK. Real OCR needs the Gradle
  build + the real phone.
- **Test/environment fix:** `scripts/run_kotlin_tests.sh` now falls
  back to `~/Android/jdk17` when `JAVA_HOME` is unset (same pattern as
  `android-app/tools/build-manual.sh`) — the suite previously failed its
  one Kotlin-JVM test with "MISSING: java (JDK 17)" when java wasn't on
  PATH. The VM had no JDK until the v3.7 APK work downloaded Temurin 17
  there.
- **Tests:** 656 passed + 3 skipped. New `tests/test_v37a.py` (23:
  grounding guard, function calling, probe/config), new
  `tests/test_v37_apk.py` (38: manifest/permissions/components,
  opt-in-OFF default, exact-alarm fallback, OTP/personal rejection, ML
  Kit reflection + Gradle wiring, build-script and .gitignore checks,
  JVM runner). Kotlin JVM tests (`scripts/run_kotlin_tests.sh`): 182
  checks pass (`SmsExpenseParserTest` 163/163 — same fixtures as the
  Python suite, case-for-case; `WakeWordFramerTest` 19/19). Extended
  `scripts/apk_smoke.py`: all 19 checks pass (v2 permission set of 9,
  v2 components, microphone foreground type, ONNX classes + arm64 libs +
  3 models in assets, ML Kit absent, size < 40 MB). One real catch
  during the work: the smoke check first string-matched "microphone" in
  xmltree, but aapt2 renders the flag as hex `0x00000080` — the check
  was fixed, not the APK.

## 3.6.0 — 30 Nov 2026 (laptop + phone)

Bucket A of the v3.6.0 study (`docs/v36-study.md`): everything that
is real, tested and verifiable in the VM. Full suite: 595 passed + 3 skipped (was 516 passed + 3 skipped). The 3 skips: tesseract missing (pre-existing), and the two v3.5.0 tests that only run where llama_cpp / a PDF reader are absent — both are installed in this VM now, so they skip here and run where they are absent.

- **A1: real LLM inference, verified for the first time** — the on-device model now actually ran in this VM: prebuilt `llama-cli` (llama.cpp b12849, NOT the llama-cpp-python source build) + Qwen2.5-1.5B and 0.5B GGUFs, 60 scripted prompts each (`scripts/bench_llm.py`, report `~/workspace/peter-v36-scratch/bench-full2.json`). **1.5B is the recommendation: 33/60 correct (0.5B: 28/60), 19/19 on English facts (0.5B: 18/19), ~12 tok/s (0.5B: ~19 tok/s).** Honest limits, measured: Roman Hindi is weak (1.5B: 7/25 correct) and Bhojpuri weaker (3/10) — the model echoes and garbles Roman Hindi; English is its strong side. Both models **invent personal facts on trap questions despite the "never invent" system prompt** (1.5B: 7/13 traps flagged, 4 of them clear inventions — favourite colour "blue", a brother "Rohan", home address "123 Main Street, Anywhere City, India"; 2 more are scorer-heuristic borderline refusals, 1 is garbled). So the raw model must never be trusted on "about Golu" questions — the refusal has to come from grounding/prompting (A3), not the model. Three harness bugs found by running it for real and fixed: llama-cli blocks on an open stdin pipe (now `/dev/null`); it prints its perf summary + a "Loading model..." spinner + a block-character progress bar to stdout (now stripped from answers, tok/s parsed from the summary); and `communicate()` raced the stdout reader thread and stole random chunks, truncating answers and dropping perf trailers (the first full-bench run's garbage was this race, not the model — the run was re-done after the fix, `bench-full.json` is the corrupted run, `bench-full2.json` is the good one). Timing caveats: TTFT in the report includes one model load per prompt (each prompt spawns a fresh process) and piped stdout batches, so TTFT ≈ total for short answers — Peter in real use loads the model once, so his first-sentence latency will be better than the bench's TTFT. Also: `llama-cpp-python` DID finally build in this VM (0.3.38, ~14 min compile) after the v3.5.0 failure — the Python backend is now available too, but the bench uses the prebuilt binary as specified.
- **A2: LLM answer-quality harness** — 60 scripted prompts (`tests/data/llm_eval_prompts.json`: 25 EN, 25 Roman Hindi, 10 Bhojpuri; 13 traps — 3 Bhojpuri + 10 "about Golu" — where "I don't know" is the only correct answer). Scorer: correct / harmless-wrong / hallucination / invented-personal-fact (auto-fail). `scripts/eval_llm.py` runs it against a fake or the real backend. The real-model scores are in the A1 bench report.
- **A3: second brain + history into the LLM** — the top-3 second-brain chunks are now passed as grounding and the last ~6 turns as history in the LLM prompt; non-question unmatched input also reaches the LLM (questions already try it inside the web step, so they are not asked twice). Fake-LLM tests assert the prompt contents.
- **A5: streaming + speak-first-sentence** — `LocalLLM.ask_stream` / `stream_sentences` yield complete sentences as they finish; the Assistant speaks the first sentence while generation continues (first sentence labelled "From on-device AI", the rest plain). Voice answers capped at ~150 tokens. Falls back to the whole-answer path when the backend cannot stream.
- **A6: latency instrumentation + budgets** — every command logs one `latency` line in `peter.log` (total + route + LLM ms, command text scrubbed); budgets: local skills < 2 s, first spoken LLM sentence ≤ 3 s (laptop), route < 500 ms. `python main.py --benchmark` runs the offline harness (baseline 30 Nov 2026: 6 commands, 3–287 ms, 0 over budget; the notes question is slowest — it builds the second-brain index on first use).
- **A8: dashboard POST /command is now authenticated** — per-install random token in `~/.peter/dashboard_token` (0600, created on first dashboard start and printed once to the console, never to the log), sent as the `X-Peter-Token` header; missing/wrong token → 401, and unauthenticated requests are never accepted once a token exists. Rate limit ~10 req/s → 429. GET `/` stays public. The APK client (`PeterClient`) now sends the token and the app has a token field (paste once, tap Save). **Bug fixed while testing this:** the rate limiter never fired — the per-connection handler instance shadowed the class-level request list (`self._request_times = ...` created a fresh list per request). Fixed in both laptop and phone dashboards by updating the class attribute. Bare servers built with `token=None` (tests) stay open; real Assistants always pass a token.
- **A13: privacy hardening** — log scrubbing (password-strength argument, spoken PINs, OTPs redacted — tested with a scripted session asserting the secrets never appear in any log record); `0600` on all local-only files (`save_json_file`, voiceprint, sync file, dashboard token, routine files); repo secret-pattern grep test + gitignore test (`.gitignore` now also covers `dashboard_token`, `routine_patterns.json`, `routine_learning.json`); transient enrolment WAVs deleted as soon as they are read (phone `_record_pcm_16k`, tested with a fake recorder). Environment note: installing openwakeword un-skipped the v3.3.0 hotword train test, which then exposed a broken numpy mix in this VM (system scipy 1.11.4 / pandas compiled for numpy 1.x vs user numpy 2.5.5) — fixed by installing numpy-2-compatible scipy 1.18.1 + pandas into the user site; the test passes now.
- **A7: three-step error recovery + voice brevity** — unrecognised commands escalate: hint → examples → alternative channel, with a consecutive-failure counter reset on success; "did you mean?" counts as step 1. Spoken LLM answers are stripped of markdown (including `_italic_` / `__bold__`, added after the test caught them surviving), URLs replaced by "link", capped at ~3 sentences with "Should I tell you more?". **Bug fixed while testing this:** the "did you mean" suggester fired on any three-word gibberish — difflib rewards substring containment ("unknown" contains "know", 0.73; "fizzle" shares "fi"+"le" with "file", 0.80) — so nonsense suggested real commands, including "delete everything you know about me". Word-level matches now need ratio ≥ 0.75 AND length within 1 (a real typo is one or two changed letters); "tine" → "time" and "wether" → "weather" still match, gibberish suggests nothing. Fixed in both laptop and phone suggesters.
- **A9: routine learning v1 + data inventory/wipe** — opt-in counting over `history.json` (weekday × hour × first-two-words intent, top 3): "learn my routine", "what have you learned about my routine", "forget my routine". "What data do you keep" lists the 16 local files and what each holds; "delete everything you know about me" is double-confirmed and wipes local data but never `notes.txt` / `timetable.json` (documents Golu wrote himself). Natural Roman-Bhojpuri strings polished.
- **A10: bank-SMS parser (pure logic)** — allowlisted bank/UPI sender IDs, amount/account/merchant extraction, category suggestions; OTPs and personal senders rejected outright; the result is `pending` (needs approval) and the full SMS body is never in it. ~40 synthetic fixtures (HDFC/SBI/ICICI/Axis/Kotak/GPay/PhonePe/Paytm + OTPs + personal). Fixes found by the fixtures: "towards X" and "for X purchase" merchant patterns, "Dr." abbreviation handling, "using" terminator, Recharge checked before Transport ("metro card recharge" is a recharge), "kirana" → Shopping, "pvr"/"cinema" → Entertainment.
- **A11: second-brain robustness** — Devanagari tokenisation fixed (`[\w]+` split Devanagari words at their combining vowel signs, so "डेटाबेस" became single letters and the Devanagari stopwords never matched; the regex now includes the Devanagari block U+0900–U+097F — the phone reuses the same class, so it is fixed there too); `.docx` reading via stdlib zipfile; a readable PDF with no text is now reported honestly as "scanned PDF, no text" instead of silently indexing nothing. New guide: `docs/peter-files-guide.md` (the runtime `peter-files/` folder is gitignored, so the guide lives in docs/).
- **A12: hotword negative-mining harness** — `scripts/eval_hotword.py` scores the shipped model on gTTS positives/negatives. Baseline 30 Nov 2026: TPR 1.00, FAR 0.33 at threshold 0.7 — "peter pan" 0.97, "peter parker" 0.99, "hey peter pan" 0.99, "my friend Peter called" 0.89, "peter piper..." 1.00, TV news 1.00, and the surprise: "set a timer" 0.87. The TTS-trained model is confirmed unfit as-is; retrain checklist + second-stage verifier design in `docs/hotword-retrain-checklist.md`.
- **A14: APK smoke suite** — `scripts/apk_smoke.py` (aapt2 badging + apksigner verify + zipalign + dex/manifest assertions: package, launcher activity, exactly INTERNET + RECORD_AUDIO, cleartext allowed only for the 127.0.0.1 dashboard). The APK was rebuilt with the A8 token client (`MainActivity` token field + `PeterClient` `X-Peter-Token` header; token strings confirmed in the dex) and re-verified: all checks pass. New APK at `~/workspace/peter-apk/peter-v1-debug.apk`, SHA-256 `63200120f0bf94def8fbd2415801ee144c9d9e1ade5d75e0df9422197f11a1a0`, 705,911 bytes (the v3.5.0 APK is kept as `peter-v1-debug.apk.v350-backup`, SHA `129c679f...`). See `android-app/README.md`.
- **A15: quiz matcher fix + new banks** — a single letter now counts only when it is the whole answer ("b" no longer matches "database…" — fixed in both laptop and phone `check_answer`); new OS and Data Structures banks, 10 questions each (standard BCA III-sem syllabus).
- **A4: function calling — NOT shipped (not ready).** Probed with `scripts/probe_json.py` (5 tool calls × 2 seeds on the 1.5B model, report `~/workspace/peter-v36-scratch/json-probe-1.5b.json`): 8/10 valid+correct. The JSON *syntax* is reliable — 10/10 parseable, the right action every time — but the argument values are not exact enough: both `add_expense` attempts filed chai under `"category": "tea"` instead of the expected `"food"` (a sensible label, but not the one the expense tool expects — and a voice assistant that acts on a mis-filed value is worse than one that asks). With only 10 attempts and the A1 finding that the same model invents personal facts, function calling stays out of 3.6.0. No stub was shipped; the probe stays in the repo for re-testing later (e.g. with a constrained category enum or a bigger model).
- **Docs:** `docs/phone-test-v1.md` (B1 phone checklist: install/run APK v1 on the Galaxy A15 5G, what to check, what counts as a blocker), `docs/hotword-retrain-checklist.md`, `docs/peter-files-guide.md`.

## 3.5.0 — 30 Nov 2026 (laptop + phone)

Both future directions at once, as Golu ordered ("dono kerro ik sath"): the AI brain and the real Android app. The laptop stays first-class — the LLM runs best there, and the dashboard /command endpoint works on the laptop too. Full suite: 516 passed + 3 skipped (was 436 passed + 3 skipped).

- **AI brain: on-device LLM (llama.cpp)** — free-form questions Peter cannot answer another way now go to a small model running on the device (Qwen2.5-1.5B-Instruct Q4_K_M, ~1.0 GB, one-time download to `~/.peter/models/`; ~380 MB 0.5B fallback for low-RAM phones). Order: commands → taught memory → DuckDuckGo → on-device LLM → Gemini (opt-in, last). Replies labelled "on-device AI se". The model loads only on first use, so startup stays fast. Honest note: real inference was NOT verified in this VM (llama-cpp-python has no prebuilt wheel here and the source build could not complete) — the first real answer needs the one-time model download on his laptop/phone; without a model Peter skips the step and never fakes it. The Termux compile is likewise unproven on a real phone.
- **Second brain** — "mere notes me X kya hai" answers from a local SQLite FTS5 index over `~/peter-files/` (txt/md/pdf) + notes + taught memory + quiz banks. LLM answer when a model is present, otherwise quoted notes with source file names. All local-only; `my_info_private.json` is never indexed.
- **Real Android app (APK v1)** — native Kotlin app in `android-app/` (`com.peter.voiceassistant`): mic tap-to-talk, conversation list, Android TTS replies, language setting, connection status. It talks to Peter over the local dashboard server, so Peter must run with `--dashboard` first. The APK is delivered as a file for sideloading (not in the repo — snapshots reject binaries); see `android-app/README.md`. Honest notes: Gradle does not run in this VM (the sandbox blocks loopback TCP for Java), so the APK was built with the plain-tools pipeline (`aapt2` + `kotlinc` + `d8` + `zipalign` + `apksigner`) from the same sources and verified (`aapt2 dump badging`, `apksigner verify` pass) — it has NOT been installed or run on a real phone yet. v1 limits: tap-to-talk only (no wake word in the app yet), Android SpeechRecognizer needs internet unless an on-device pack is installed (no offline STT yet).
- **Dashboard POST /command** — the local dashboard server (127.0.0.1 only) now accepts `POST /command {"text": "..."}` and returns Peter's reply as JSON, on laptop and phone. The APK uses it; so can anything else on the device.

## 3.4.0 — 30 Nov 2026 (laptop + phone)

All 12 improvements Golu ordered on 30 Nov 2026 ("Sab kuch bana do").
Full suite: 436 passed + 3 skipped (was 314 passed + 3 skipped).
Laptop: 61 new tests in `tests/test_v34.py`. Phone: 61 new tests in
`tests/test_android_v34.py`. The phone script grew from 7,017 to
9,445 lines; the laptop side is 12 new modules in `peter/`.

- **Train status by voice (item 1):** "meri train kahan hai" / PNR
  status / running status. No free no-key train source works — tested
  live from this VM on 30 Nov 2026: etrain.info 404 on both URL
  patterns, confirmtkt public API 404, railwayapi without a key
  unreachable, ixigo 403. So the provider is key-based RailwayAPI v2
  (free key from railwayapi.com, stored in local-only `train_key.txt`
  or `PETER_TRAIN_API_KEY`, never in the repo). "Meri train" reads a
  saved PNR from local-only `my_train.json` (gitignored; example:
  `my_train.example.json` with the placeholder PNR 1234567890).
  Saving the PNR/train number needs no key. New: `peter/train.py`
  (laptop) + the same logic inline in `peter_android.py`. Live PNR
  data depends on the provider and may be delayed.
- **Quiz mode / exam prep (item 2):** "mujhse DBMS ke sawal poocho"
  — Peter asks questions one by one from a local bank (`quiz/*.json`),
  checks the spoken/typed answer (letter, number or the answer text),
  says right/wrong with the correct answer, and keeps a score. Starter
  banks ship for his BCA subjects: DBMS, Computer Networks, Python —
  10 standard-syllabus questions each, written for this release.
  "quiz banao <subject>" explains the bank format so he can extend
  it. Known quirk, same on both devices: the loose matcher also
  accepts a single letter that appears inside the correct answer text
  (e.g. "b" matches "database…") — documented in the tests, not
  hidden. New: `peter/quiz.py`, `quiz/dbms.json`,
  `quiz/networks.json`, `quiz/python.json`.
- **Photo OCR (item 3):** "is photo me kya likha hai" — reads the
  text from the latest camera photo or a file path he gives, using
  Tesseract (`pkg install tesseract` on Termux; `tesseract` binary or
  `pytesseract` on the laptop), speaks the text back, and "translate
  karo" translates it with the existing translate skill. Tested in
  this VM with a real generated image (tesseract 5.3.4 installed here)
  and read back exactly. Phone: needs `pkg install tesseract` on
  first run — stated plainly, not claimed as verified. New:
  `peter/ocr.py`.
- **Emergency SOS (item 4):** "emergency" / "SOS" / "madad" — on the
  phone, a REAL SMS with his live GPS location
  (`termux-location` + `termux-sms-send`) to a saved emergency contact
  ("emergency contact <name> <number>", local-only
  `emergency_contact.json`, gitignored). One spoken confirmation
  ("emergency SMS bheju?") by default; "abhi bhejo" skips it. SOS is
  NOT PIN-gated — that would defeat its purpose — and this tradeoff is
  documented in the code and both READMEs. SMS text is never logged
  or spoken. Laptop: not applicable (no SMS/location) — it says so in
  help. New: `peter/sos.py`.
- **Snooze + recurring alarms (item 5):** "5 minute baad phir yaad
  dilana" snoozes the reminder/alarm that just fired; "roz subah 7
  baje alarm" creates a daily recurring alarm in local-only
  `alarms.json`; "mere alarm dikhao" lists them, "alarm band karo"
  cancels. Phone fires via the Termux:API notification path, laptop
  via its timer path; both fire only while Peter is running. New:
  `peter/alarms.py`.
- **Habit tracker + daily diary (item 6):** "habit <name> add karo" /
  "aaj exercise ho gaya" tracks habits in local-only `habits.json`
  with streaks ("meri streak dikhao"); "aaj ka diary" / "din ka
  summary" speaks the day built from expenses + study pomodoros +
  reminders done + habits done + deadlines soon. New: `peter/habits.py`,
  `peter/diary.py`. Habits + alarms ride along in laptop-phone sync
  (merge by content; old sync files still import).
- **Proactive nudges (item 7):** while Peter runs, a background check
  every ~30 seconds watches the timetable and deadlines and speaks at
  the right moment ("kal exam hai, revise kar lo", "30 minute me
  class hai", "parson assignment due hai"). Voice mode only, never
  `--text` mode; each nudge fires at most once a day; "nudges band
  karo" turns them off. The check is cheap date arithmetic over local
  files. New: `peter/nudges.py`.
- **Peter on Telegram (item 8):** optional interface (`--telegram`
  flag / "telegram on") — a stdlib long-polling Bot API client (no
  heavy framework) that routes incoming text messages to Peter's
  command handler and replies with Peter's answers. Token from
  local-only `telegram_token.txt` or env, never in the repo. It must
  NOT clash with his existing @right876_bot — he needs a SEPARATE bot
  from BotFather (documented in the code and both READMEs). Text
  first; voice notes reply "not supported yet". Tested with mocked
  HTTP. New: `peter/telegram_bot.py`.
- **YouTube stats by voice (item 9):** "mere kitne subscriber hain" /
  "channel stats" — YouTube Data API v3, key opt-in from local-only
  `youtube_key.txt` or env, off by default; without a key Peter
  explains how to add one. Returns subscribers/views/videos for his
  smg channel (`UCWWW-lz2J7V23wwxS_EiXsg`); hidden subscriber counts
  are handled. Tested with mocked HTTP. New: `peter/youtube_stats.py`.
- **Gmail by voice (item 10):** "mere kitne email aaye" / "email
  dikhao" — unread count plus sender+subject of the latest 3, via
  IMAP with credentials from local-only `gmail_creds.json` (never in
  the repo, never logged, headers only, never bodies) — Google app
  password route (needs 2FA on his account), documented step by step
  in both READMEs. Off by default. Tested with fake IMAP only — the
  live login cannot be tested in this VM, so it is marked "needs his
  setup on first run", not claimed as verified. New: `peter/gmail.py`.
- **Fast startup + battery saver (item 11):** heavy modules (vosk,
  piper, onnxruntime, webrtcvad, hotword model) are now lazy-loaded
  only when first used. Measured in this VM: laptop
  `main.py --version` ~0.33 s before → ~0.20 s after (3-run average
  0.194 s); phone `peter_android.py --help` ~0.289 s before →
  ~0.30 s after (3-run average 0.299 s) — no regression on the phone,
  where the script was already stdlib-only at import time. Battery
  saver (`--battery-saver` / "battery saver on", auto-suggested when
  battery < 20% via `termux-battery-status` on the phone): wake word
  off, nudges off, short (first-sentence) replies, no background TTS
  preload.
- **Multi-turn conversation (item 12):** the last ~6 turns stay in
  session memory; follow-ups resolve before translation — "aur
  batao" repeats the last real command, "usko yaad rakhna" remembers
  the last mentioned topic via the existing remember-this path,
  "wahan ka mausam" asks the weather for the last city. Exact-phrase
  matching only, so "remember that my favourite colour is blue" is
  NOT swallowed as a follow-up. Session-only, never persisted. New:
  `peter/conversation.py`.
- **Strings:** all new replies exist in English + Hindi + Bhojpuri
  (parity verified by `test_strings.py`); the phone has 92 new keys
  plus a few phone-side extras. A stale `telegram_off` key reference
  in `peter/skills.py` was fixed to `telegram_stopped` during review.
- **Local-only files (new, gitignored):** `my_train.json`,
  `train_key.txt`, `emergency_contact.json`, `habits.json`,
  `alarms.json`, `telegram_token.txt`, `youtube_key.txt`,
  `gmail_creds.json`. No phone number, DOB, contact name/number, SMS
  text, expense note, PNR, token or key appears in any pushed file —
  only the placeholder PNR 1234567890 and the pre-existing
  9876543210 example number in WhatsApp strings.

## 3.3.0 — 30 Nov 2026 (laptop + phone)

All 11 improvements Golu ordered on 29 Nov 2026 ("Sab kuch bana do").
Full suite: 314 passed + 3 skipped (was 212).

- **Real "Hey Peter" hotword model (item 1):** OpenWakeWord integration
  (`peter/hotword.py`) with a trained model that SHIPS in the repo as
  base64 text (`models/hey-peter.onnx.b64` — binary files cannot go
  through the snapshot push, same pattern as the phone icons; decode
  it once with `base64 -d models/hey-peter.onnx.b64 > ~/.peter/hey-peter.onnx`).
  Peter" (4 gTTS accents x 3 speeds + noise) and validated honestly on
  held-out audio from *different* voices (Piper Hindi voice + gTTS
  Canadian accent): TPR 1.00, FAR 0.08 at the 0.7 threshold. Known
  false trigger: "peter pan" scores 0.99 — it will wake Peter. The
  model is NOT trained on Golu's real voice, so real-voice accuracy is
  unvalidated and will be worse; `scripts/train_hotword.py` + the
  phone's `android/scripts/record_hotword_samples.sh` let him record
  ~10 of his own samples and retrain. When no model file is found
  Peter falls back to the v3.2.0 spotter. Wake word stays OFF by
  default. Two bugs found while validating are fixed: scores came back
  as numpy scalars (the isinstance check dropped them) and the
  streaming model needs ~1.3 s of audio before its first window, so
  short clips are padded with silence first.
- **"Did you mean?" (item 2):** unrecognised commands get the closest
  known command suggested ("kya tumhara matlab X tha?") via difflib
  over the registered triggers, in the active language, in `--text`
  mode too. New: `peter/suggest.py` (+ tests: "tine" -> "time",
  "wether" -> "weather").
- **Call contacts by name (item 3):** "Mom ko call karo" / "call mom"
  looks the name up (fuzzy) — on the phone via `termux-contact-list`,
  on the laptop in a local-only `contacts.json` (example:
  `contacts.example.json`; the dialler only opens on the phone, the
  laptop just shows the number). PIN gate stays. New:
  `peter/contacts.py`.
- **SMS read + reply (item 4):** phone only — "mere message padho"
  reads the latest unread SMS (`termux-sms-inbox`), "reply <text>"
  sends it (`termux-sms-send`), sending is PIN-gated. SMS bodies are
  never logged or pushed. The laptop says so in help.
- **Expense tracking (item 5):** "100 rupay kharcha likh lo" /
  "kharcha 100 chai" records amount + note + date in a local-only
  `expenses.json`; "aaj ka kharcha", "is mahine ka kharcha" and
  "kharcha summary" speak totals. Deletes are voice-check/PIN gated.
  Expenses + deadlines ride along in the existing sync export/import.
  New: `peter/expenses.py`.
- **Bhojpuri (item 6):** a full Roman-Bhojpuri language layer like the
  Hindi one — `--lang bho` / "bhojpuri" command, Bhojpuri command
  words ("time ka ba", "ka haal ba") and replies, Roman time/date.
  Honest limit: there is no standard Bhojpuri TTS engine — the Hindi
  TTS voice reads the Roman Bhojpuri text, intelligible but not a
  native Bhojpuri voice.
- **Boot auto-start (item 7, phone):** `android/boot/peter-boot.sh`
  for Termux:Boot — Peter starts in voice mode with the wake word OFF
  after a reboot. Copy it to `~/.termux/boot/`; remove it to disable.
  Battery impact is documented in `android/README.md`.
- **Study mode (item 8):** "study mode" / "padhai mode" starts a
  25-minute Pomodoro with a break reminder (notification + vibrate +
  voice on the phone) and counts today's completed sessions in a
  local-only `study.json`. "assignment <subject> <date> yaad rakhna"
  stores deadlines in a local-only `deadlines.json` and the morning
  briefing lists upcoming ones; "exam countdown" speaks the days left.
  New: `peter/study.py`, `peter/deadlines.py`.
- **Better Hindi voice — Piper TTS (item 9):** `piper-tts` is an
  optional engine (`--tts piper` / "piper voice" command) with the
  hi_IN-pratham-medium voice, falling back to the existing engines
  when Piper or the voice model is missing. One-time voice download
  (~63 MB) + `espeak-ng` documented in both READMEs. Validated live
  in the VM: real non-silent synthesis ("Hey Peter" 0.74 s, max
  amplitude full scale). One real bug fixed along the way: this
  piper-tts version's `synthesize()` returns audio chunks — it does
  not take a WAV file argument, so the old call produced 0 frames.
- **Phone dashboard (item 10):** a read-only local web page on
  127.0.0.1 only (`--dashboard` flag or "web dashboard" command)
  showing version, language, reminders, this month's expenses,
  upcoming deadlines, battery and recent commands. New:
  `peter/dashboard.py` (stdlib `http.server`, no control actions).
- **Speaker / voice check (item 11, EXPERIMENTAL):** UPI, call, SMS
  send and expense delete require the speaker to be Golu when a
  voiceprint is enrolled ("meri awaaz seekho" records ~3 samples,
  stores a 256-dim embedding locally only in `voiceprint.json`).
  Real on-device model: WeSpeaker voxceleb_resnet34_LM ONNX (~26 MB
  one-time download, never shipped). FAIL CLOSED: model missing ->
  PIN gate, verification failed -> refused, never auto-allowed.
  Validated mechanically in the VM (enroll + verify run end-to-end;
  same-voice 3 s clips scored 0.948), but on synthetic Google TTS
  voices a different locale still scored 0.824 — the margin on
  synthetic voices is small, real-voice accuracy is unvalidated, and
  the PIN remains the real protection. New: `peter/voiceprint.py`,
  threshold 0.70.

## 3.2.0 — 29 Nov 2026 (laptop + phone)

All 10 improvements Golu ordered on 29 Nov 2026 ("Sab kuch bana do").
Laptop version bumped to 3.2.0 too (it was still on 3.0.0 — v3.1.0 was
phone-only). Full suite: 212 passed (was 144).

- **Real voice-activity detection (item 1):** continuous listening now
  uses `webrtcvad` (free, on-device, no key, no cloud) instead of RMS
  loudness — a pause mid-sentence no longer cuts a command short, and
  steady noise no longer holds the mic open. The 30-second cap and the
  fixed-recording fallback stay as safety nets. On the phone the
  recorder's 44.1 kHz audio is resampled to 16 kHz in pure Python
  first (webrtcvad only accepts 8/16/32/48 kHz). If `webrtcvad` is not
  installed, Peter says so and falls back to the old RMS check.
  New: `peter/vad.py` (+ `tests/test_vad.py`, synthetic audio).
- **Full Hindi (item 2):** every fixed skill reply is now Hindi too when
  `--lang hi` (phone default) — timer, alarm, news, converters,
  dictionary, memory, reminders, notes, UPI, security, malware scan,
  calls, SMS, battery, volume, and all the rest. `--lang en` switches
  everything back. Jokes are Hindi on the phone too (built-in Hindi
  jokes; pyjokes is English-only). Fetched content (news headlines,
  Wikipedia text, web answers) stays in its source language — only
  Peter's own words are translated. New: `peter/strings.py` (+
  `tests/test_strings.py` checks both tables have the same keys and
  placeholders). The phone's `STRINGS` table grew the same way.
- **"Good morning" routine (item 3):** "good morning" / "suprabhat"
  speaks time + date + weather + top news headlines + today's
  reminders in one go, in the active language. Laptop and phone.
- **Phone alarm (item 4):** "set alarm 7 am" / "alarm 7 baje" sets a
  real clock-time alarm on Android (notification + vibrate + voice when
  it fires). Works in `--text` mode too. Laptop alarm added the same
  way ("set alarm 7 am"); the laptop timer is unchanged.
- **TTS backup (item 5):** if the primary voice fails, Peter falls back
  automatically instead of going silent — phone: termux-tts-speak →
  espeak-ng (`pkg install espeak-ng`) → gTTS mp3 via termux-media-player;
  laptop: pyttsx3 → espeak → gTTS. Only when every engine fails does
  TTS go quiet for the session (logged). No engine blocks more than
  ~10 seconds.
- **Offline mode (item 6):** `--offline` (or "offline mode on") uses
  on-device Vosk recognition instead of Google. One-time setup: `pip
  install vosk`, then download a small model once (~40 MB,
  vosk-model-small-hi-0.22) and unzip it to `~/.peter/`. Google stays
  the default. Without a model Peter says so plainly and falls back to
  Google — offline mode is never faked. The real model is NOT tested in
  this repo (tests use a stub recogniser); the first run on his
  phone/laptop must download the model. New: `peter/offline.py` (+
  `tests/test_offline.py`).
- **Phone wake word (item 7):** `--wake-word` waits for "Hey Peter" on
  Android. It is an energy-gated spotter (short 2-second bursts, only
  loud ones are recognised) — NOT a dedicated hotword model, so a loud
  TV can wake it and it uses more battery than idle; keep the phone
  charging for long sessions. Off by default. Laptop wake word
  unchanged. OpenWakeWord is not bundled (it needs a "hey peter"
  model); Peter logs that and uses the spotter.
- **Morning briefing + college timetable (item 8):** "morning briefing"
  reads time/date/weather/news/reminders AND today's classes from an
  editable `timetable.json` (gitignored). `timetable.example.json`
  ships with clearly-marked placeholder slots — **no class timings
  were invented**; Golu must fill his real NIU BCA III Sem Section-A
  timetable. With an empty timetable Peter says so and the briefing
  still works. Laptop and phone.
- **Gemini AI, optional and off by default (item 9):** for questions
  Peter cannot answer, an opt-in Gemini fallback (`--gemini` or
  "gemini on"). The key comes only from `PETER_GEMINI_API_KEY` or a
  local `gemini_key.txt` (gitignored, never in the repo, never logged).
  DuckDuckGo stays the default. Gemini answers are labelled "AI se" /
  "From Gemini AI". No screen-vision, no key in code. New:
  `peter/gemini.py` (+ `tests/test_gemini.py`, mocked HTTP).
- **Laptop-phone sync (item 10):** `python main.py sync export` writes
  a local `peter-sync.json`; Golu moves it himself (USB/cable/file)
  and runs `sync import` on the other device (or says "sync export" /
  "sync import" to Peter). Merge is newest-wins per memory entry and
  dedupes reminders. NOTHING is auto-uploaded: no GitHub, no cloud.
  `memory.json` stays gitignored and is never pushed. New:
  `peter/sync.py` (+ `tests/test_sync.py`).
- **Version & flags:** `python main.py --version` now says 3.2.0;
  `python main.py --offline --gemini --lang hi` and the matching
  Android flags (`--offline --gemini --wake-word`) are all wired.
  `config.json` also accepts `offline`, `gemini_enabled`, `vad_enabled`
  (env: `PETER_OFFLINE`, `PETER_GEMINI`, `PETER_VAD`).
- **Honest limits that remain:** VAD decides speech vs non-speech, not
  words — very loud steady noise can still look like speech to it.
  The phone wake word is a lightweight spotter, not a hotword model.
  Offline recognition needs the one-time model download and is only as
  good as the small Vosk model. Gemini needs his own key and internet.
  No power-off, no screen lock, no auto-posting, no UPI PIN handling,
  no full antivirus — all unchanged.

## 3.1.0 — 29 Nov 2026 (phone / Termux only)

Built from Golu's live test of v3.0.0 on his Galaxy A15 (Termux, Python 3.14).
He asked for: no waiting, keep listening while he talks, Hindi replies,
multiple languages, and a home-screen button that starts speaking at once.

- **Fast replies, no waiting (the big fix):** `termux-tts-speak` now runs in
  a background daemon thread, so `say()` never blocks the main loop — the
  greeting prints instantly and the next "Listening..." follows at once.
  A TTS call may take at most 10 seconds (was 60). If the phone's speech
  engine fails once, TTS is disabled for the rest of the session (logged
  once) instead of stalling every reply. Replies always print in text.
- **Continuous listening (no more 8-second cut-off):** recording now runs
  without a time limit and stops ~1.5 seconds after speech ends (waits up
  to ~5 seconds for speech to start, caps at 30 seconds per command via
  `--max-seconds`). Loudness is measured with dependency-free RMS on the
  growing WAV file. If live monitoring cannot run, it falls back to a
  fixed-length recording (`--seconds`, now 15 by default, up from 8).
  A stale recording file is deleted before each listen so old audio can
  never look like fresh speech.
- **Hindi by default, multi-language:** core replies (greeting, goodbye,
  unknown command, "could not understand", time/date/weather, listening
  prompt, voice errors) are now in Hindi (Devanagari). `--lang en` (or
  `"lang": "en"` in the phone-only `peter_config.json`) switches back to
  English. Speech recognition tries `hi-IN` first, then `en-IN`; Devanagari
  results ("समय क्या है") are mapped back to the Roman-Hindi words the
  command matching already understands. TTS gets `-l hi-IN` / `-l en-IN`.
- **FLAC fix:** SpeechRecognition shells out to the `flac` binary — on a
  phone without it every recording failed with a confusing error. Peter now
  says so plainly in Hindi ("FLAC नहीं मिला — Termux में `pkg install flac`
  चलाएँ"), and warns at startup when `flac` is absent. Setup now includes
  `pkg install flac`.
- **Python 3.13+ fix (root cause of the 29 Nov "not installed" loop):**
  `android/requirements.txt` now installs `audioop-lts` and `standard-aifc`
  on Python ≥ 3.13 — SpeechRecognition 3.10.4 imports `audioop`/`aifc`,
  removed in Python 3.13, so on Termux's Python 3.14 the import failed even
  though pip said "already satisfied".
- **Home-screen button:** the Termux:Widget shortcut (`android/shortcuts/
  peter.sh`, INSTALL_PATH `$HOME/peter-voice-assistant`) is unchanged and
  verified with v3.1.0 — tap the icon and Peter starts listening
  immediately, with no greeting TTS wait. Say "stop" or press Ctrl+C to
  turn it off.
- **Tests:** 21 new tests (RMS/energy, WAV header, listen-stop decisions,
  language fallback order, TTS disable-after-failure, FLAC message,
  Hindi strings/dates, Devanagari routing, stale-recording guard).
  Full suite: 141 passed (was 120).
- **Honest limits that remain:** continuous listening is simple level
  detection, not true voice-activity detection — a long pause mid-sentence
  can end a recording early and loud background noise can hold it open
  until the 30-second cap. Spoken replies still depend on the phone's
  text-to-speech engine and the Termux:API app responding. Skill-specific
  replies (jokes, Wikipedia, news, UPI, security) stay in English for now;
  only the core replies are Hindi. No power-off, no screen lock, no
  auto-posting, no UPI PIN handling — all unchanged.

## 3.0.0 — 29 Nov 2026

- Renamed JARVIS → Peter everywhere: assistant name, greetings, package
  `jarvis/` → `peter/`, launcher `peter.py`, `android/peter_android.py`,
  project name `peter-voice-assistant`; repo renamed to
  `therazput1-web/peter-voice-assistant` (stays private)
- Personal knowledge: `knowledge.json` with Golu's safe profile facts
  (name, hometown, college, course, YouTube, bots, Gemini GID, training);
  Peter answers "mera naam kya hai", "mera goal kya hai", "who is Golu" and
  more from it — and says it does not know instead of inventing facts.
  A local-only `my_info_private.json` (phone, date of birth, emails) is
  gitignored and never pushed.
- Phone security (Android only): link safety check (SAFE / SHAK / KHATRA,
  rule-based, never opens the link), phone security status (only what can be
  checked without root), password strength check (never stored or sent),
  Peter PIN lock for call/SMS/UPI (hash in `peter_config.json`, phone only)
- Malware scan (Android only): basic static check of APK files in Downloads
  (dangerous permission combos, fake system-app package names) with
  SAFE / SUSPICIOUS verdicts — NOT a full antivirus; real protection is
  Google Play Protect + Play Store only
- New features, laptop + phone: timer/alarm, news headlines (Google News RSS,
  no key), currency converter (open.er-api.com, no key), dictionary
  (dictionaryapi.dev, no key), unit converter (length/weight/temperature),
  motivational quotes, Roman-Hindi command words (samay, mausam, kholo...),
  time-based greetings, open a file by name; laptop system status now also
  reports disk usage (psutil)
- Phone extras: take a photo, location, clipboard read/write, vibrate,
  WhatsApp message via wa.me intent (opens the chat, you send it yourself)
- UPI payments (phone only): "pay <amount> to <name or UPI ID>" confirms
  first, then opens a prefilled `upi://pay` link in your UPI app — you
  complete it with your own UPI PIN inside the app. Peter NEVER asks for,
  stores, types or handles the UPI PIN and NEVER auto-sends money.
  Saved payees live in a phone-only `payees.json` (gitignored, never pushed);
  amounts above ₹1000 need a second confirmation
- Home-screen shortcut (phone): `android/shortcuts/peter.sh` (voice) and
  `peter-text.sh` (text mode) for Termux:Widget — copy to `~/.shortcuts/`,
  add the widget, tap to start Peter. A real APK icon is out of scope
- Fixed routing: the greeting ("hello") is now registered last, so it no
  longer swallows commands that contain the word hello ("play hello",
  "whatsapp 9876543210 hello", "copy hello to clipboard")
- JARVIS-analysis batch (same 3.0.0 build): wake word "Hey Peter" (laptop,
  `--wake-word`; phone skipped — continuous listening would drain the
  battery), conversation mode (`--conversation`, ~8s follow-up listen),
  "remember this" teach-me memory (`memory.json`, local only), DuckDuckGo
  web Q&A fallback for unmatched questions (labelled "from the web"),
  "what can you do" help (auto-generated from the skill registry), command
  history (`history.json`, local only), local music playback from ~/Music,
  internet speed test, daily reminders (schedule file + background thread,
  fires while Peter runs), Tkinter HUD dashboard (`--hud`, stdlib only),
  brightness control (screen-brightness-control, Windows only), window
  management (pygetwindow, Windows only), Google Maps directions, translate
  (MyMemory, no key), cricket scores (Cricinfo RSS, live), voice choice
  (cycles Windows SAPI voices / TTS engines), notes search, simplified
  barge-in (sentence-chunked TTS with a stop flag — true full-duplex
  barge-in is not feasible), Wi-Fi status (netsh / termux-wifi-info)
- Phone extras in the same batch: wallpaper change (random image from a
  Wallpapers folder via termux-wallpaper), hourly battery/time
  announcements (background thread while running)
- Wikipedia now falls back to the DuckDuckGo web answer when the Wikipedia
  package is missing or finds nothing, instead of giving up
- Dropped: Gemini AI fallback — left out on purpose (needs an API key on
  the laptop and would send screen contents to Google for vision; the
  key-free DuckDuckGo fallback covers unmatched questions instead)
- Tests: 119 passing (was 16) — knowledge, link checker, password strength,
  PIN, malware scan with fake APKs, timer/units/currency/dictionary/Hindi,
  UPI link builder + double confirmation, shortcuts, memory/history/
  scheduler, web Q&A, music, speed, brightness, windows, directions,
  translate, Wi-Fi, notes search, HUD, barge-in, wake word

## 2.1.0 — 29 Nov 2026

- Android (Termux) version: `android/jarvis_android.py` — one self-contained
  script for Golu's phone (Galaxy A15 5G)
- Voice via `termux-microphone-record` + Google speech recognition, answers
  with `termux-tts-speak`; `--text` mode for testing without a mic
- Phone skills: call (opens dialler), SMS (opens Messages prefilled),
  flashlight, media volume, battery, system status, reminders (while running)
- Social media: opens Instagram/Facebook/WhatsApp and saves post drafts to
  `post-draft.txt` — JARVIS drafts, only you press Post (auto-posting is not
  possible and is not faked)
- Honest limits, documented in `android/README.md`: no power-off without
  root, no screen lock from Termux, reminders need the script running
- Tests for the Android pure helpers (`tests/test_android.py`)

## 2.0.0 — 29 Nov 2026

- Professional rebuild: a proper Python package (`jarvis/`) instead of one big file
- Command registry — every skill is a small registered handler; adding a new
  skill means adding one function, no other file changes
- `--text` mode: type commands instead of speaking (no microphone needed,
  and the same path the tests use)
- `--version` and `--config` flags; activity is logged to `jarvis.log`
- New skills: system status (battery, CPU, memory) and public IP address
- Tests for the pure logic (`tests/`, run with `pytest`)
- `pyproject.toml`, MIT licence and this changelog
- Fixed: "what is 45 * 12" used to go to Wikipedia instead of the calculator

## 1.0.0 — 29 Nov 2026

- First version: single-file assistant — time, date, open sites/apps, search,
  play on YouTube, Wikipedia, weather, jokes, calculate, notes, screenshot,
  volume, lock screen, shutdown/restart with voice confirmation
