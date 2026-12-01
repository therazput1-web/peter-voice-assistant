# PETER 5.0 — Master Audit (Phase 0)

**Date:** 1 Dec 2026
**Scope:** Complete repository audit before PETER 5.0 implementation. Working copy `/home/hatch/workspace/github-projects/jarvis-voice-assistant/` (not a git repo; no git commands used). Remote head at audit time: `06d88e0e` (CI green, website live).
**Method:** Read-only inspection of the full working copy (483 Python files, 122,507 LOC; 913 files total) + README, CHANGELOG, both trackers, both roadmaps, eval reports, and a re-run of the full test suite. Four parallel audit passes: (1) repo & trackers, (2) benchmark & evals, (3) code quality & tech debt, (4) security & blockers.
**Baseline verdict:** The repo is in a verified-good state (green suite, green CI, clean history, zero secrets). PETER 4.0 is complete (196/205) and PETER 4.1 is largely complete (97/190 verified, 93 rows not done). The work ahead is: fix 41 known benchmark failures, close 93 open v41 rows, pay down measured tech debt, and close the documented security gaps. Nothing in this audit required re-doing completed P0–P9 work.

---

## 1. Registry verification

| Registry | Claim | Result |
|---|---|---|
| 10 specialised agents | `peter/agents.py` `AGENT_SPECS` | **VERIFIED** — exactly 10 keys: personal, research, coding, security, browser, files, productivity, android, system, planning. Match v40 row AD.1. |
| 77 Agent Tools | `peter/tools/` registry | **VERIFIED** — 76 tool modules, 77 `TOOL = register(` calls (`peter/tools/plugin.py` registers 2). The full 77-tool list was extracted from the live registry this session. |
| 14 function-calling tools | `peter/function_calling.py` `TOOLS` | **VERIFIED** — identical 14 names in `TOOLS` and `MULTI_TOOL_TOOLS`: set_timer, set_alarm, add_expense, remember, weather, search_notes, add_reminder, get_expenses_today, get_time, get_date, tell_joke, get_news, get_quote, wiki_search. Separate system from the 77 Agent Tools. Measured D14 42/42 (100%) value-exact on the real Qwen2.5-1.5B. |
| 125 features | user brief / program inventory | **NOT repo-verified.** No "125 features" string exists anywhere in the repo. Repo-grounded counts disagree with each other: README says "120+ voice commands on laptop, 130+ on phone"; `PETER_4_ROADMAP.md` says 124 runtime commands; `docs/commands.md` has 107 command rows (v41 item 152: "all 107/107 command rows"). The 125 figure is the program inventory (brief + coordinator enumeration of 125 features from README, tools and modules, delivered to the user 1 Dec). **Decision:** keep 125 as the working inventory to regression-test; do not cite it as a repo count. The discrepancy is recorded, not hidden. |

Spot-checks of documented features (devsec tool, dashboard, plugins, backup/restore, wipe, encrypted export, soak harness, offline maps) all have real implementation files. No documented-but-unimplemented feature was found in the samples — but a full 124-command → implementation-file mapping was **not** done; that mapping is Phase 0 follow-up work for the regression suite (acceptance criterion 13.1).

---

## 2. P0–P9 state

### PETER 4.0 — `docs/v40-tracker.md` (205 rows)
**Done `[x]`: 196. Open `[ ]`: 9.** Arithmetic verified: 36 + 42 + 75 + 25 (G1–G25) + 6 (XQ.1–XQ.6) + 7 (P0.1–P0.7) + 14 (AD.1–AD.14) = 205. Final suite at 4.0 close: 1,763 passed, 9 skipped, 0 failed.

All 9 open rows (carried into 5.0 as work, not re-done):
1. **1E.4** Independent security audit — open, needs third party.
2. **1F.2** Comparison vs Google Assistant / Siri / ChatGPT Voice — open, blocked on measurement.
3. **1G.2** Smart home / wearable / car — open, no devices exist.
4. **2F.32** Signed APK in GitHub Releases with checksums — open (signing decision + browser route).
5. **3F.37** Encrypted personal memory and secrets — open (partly decided; live-store encryption needs a user-held key decision).
6. **3G.51** Authorized network diagnostics (Nmap) — open (per-use go-ahead only).
7. **3G.52** Defensive vulnerability assessment (authorized only) — open.
8. **G23** Final-vision line (quality/reliability/privacy over feature count) — open; standing program rule, not a deliverable.
9. **XQ.6** Reproducible public benchmarks vs Google Assistant, Siri, ChatGPT Voice — open (same blocker as 1F.2).

### PETER 4.1 — `docs/v41-tracker.md` (190 rows, parsed row by row, no gaps/duplicates)
**VERIFIED: 97 · PARTIAL: 58 · BLOCKED: 23 · NOT-VERIFIED: 9 · MISSING: 3 = 190. Not done: 93.**
Per phase: P0 17V · P1 4V/9P/6B · P2 14V/5P/5B · P3 26V/4P · P4 3V/10P/2M/2B · P5 4V/8P/8NV/1B · P6 5V/13P/1M · P7 6V/5P/1NV/2B · P8 1V/3P/7B · P9 17V/1P.

**Count discrepancy (bookkeeping, 1 item):** `PETER_41_CHANGELOG.md` P9 section claims "96 verified / 9 not-verified / 58 partial / 3 missing / 24 blocked" — off by exactly one vs the row parse (verified −1, blocked +1). Most likely cause: one row reclassified after the changelog was written (candidate: item 80 — P3 close-out says BLOCKED, row is VERIFIED). Row states govern; the changelog figure is stale by one. There are no P6/P7/P8/P9 close-out sections in `docs/v41-tracker.md` (close-outs end at P5); P6–P9 close-outs exist only in `PETER_41_CHANGELOG.md` and `PETER_41_ROADMAP.md` headers.

**BLOCKED (23):** #18 Gradle APK build on a real dev machine · #19 Install/run APK on actual Android devices · #21 Wake-word retrain, 10–20 consenting participants · #22 Different voices, accents, distances, noisy environments · #27 Recruit 10–20 beta testers · #33 Test on Samsung, Xiaomi, Pixel and other devices · #37 Encrypted personal memory · #38 User-controlled encryption keys + Android Keystore · #39 Secure key-loss and recovery policy · #52 Independent security audit (SMS, UPI, Accessibility) · #57 Publish signed APK releases through GitHub Releases · #100 Test in actual traffic, crowd, outdoor environments · #101 Replace white-noise-only testing with real-world audio · #128 Test all Android features on multiple physical phones · #153 Create professional demo videos · #160 Encourage external developers to contribute · #162 Compare Peter fairly with Google Assistant, Siri, ChatGPT Voice · #163 Use real phones, equivalent tasks, identical testing conditions · #165 Smart-home integration when hardware available · #166 Wearable integrations · #167 Automotive integrations where supported · #168 Implement authorized Nmap network diagnostics · #169 Defensive vulnerability assessment with explicit authorization.

**NOT-VERIFIED (9):** #115 Secure Android app navigation and interaction · #119 Improve background execution reliability · #120 Optimize battery consumption and Doze compatibility · #121 Encrypted laptop-phone synchronization · #122 Universal clipboard synchronization · #124 Secure local-network communication · #125 Camera-based visual input · #127 Device health monitoring · #157 Add issue and pull-request templates.

**MISSING (3):** #95 Genuine Bhojpuri text-to-speech · #102 Improve speaker verification beyond experimental · #138 Add Kotlin Gradle tests to CI.

**PARTIAL (58):** #23 Negative training samples ("Peter Pan") · #24 Measure FAR and TPR · #25 Measure voice latency on actual phones · #26 First audio response within one second · #31 Test Android Accessibility with real WhatsApp, Maps, YouTube · #32 Battery and Android Doze testing · #34 Long-duration operation 24–72 hours · #35 Record memory usage, CPU, crashes, battery drain · #36 Test offline functionality, internet disconnected · #43 Strong confirmation for UPI, payments, SMS, calls, destructive actions · #46 Protect against malicious instructions in emails, SMS, websites, documents · #48 Secure device pairing and revocable sessions · #59 Publish version notes and release documentation · #60 Professional one-click Windows installer · #69 Expand function calling to 30+ properly defined tools · #72 Multi-step tasks involving 3–5 or more actions · #78 Improve long-term memory retrieval · #88 Token usage and monthly API cost controls · #91 Improve wake-word detection, eliminate false triggers · #92 Streaming speech-to-text · #93 Real Indic SR models: Marathi, Tamil, Bengali, Telugu · #94 Improve Hindi and Bhojpuri speech recognition · #96 Natural Indian-language TTS beyond basic Piper · #97 Natural Hindi-English code-mixed conversation · #98 Reliable barge-in using the live microphone · #104 Background noise cancellation · #105 Optimize streaming response latency · #106 Configurable voices, accents, speaking speeds · #108 Real Google Calendar provider integration · #109 Real Google Drive provider integration · #110 Secure Gmail integration · #111 Opt-in notification reading · #116 Offline maps and navigation command support · #117 Peter home-screen widget · #118 Android Quick Settings tile integration · #126 Validate fall detection with real datasets/devices, or remove · #129 Complete modularization of peter_android.py · #130 Refactor large skills.py, main.py, assistant.py · #131 Break large modules into clean, reusable components · #132 Replace ~170 broad `except Exception` blocks with typed exceptions · #133 Consistent error contracts for all tools · #134 Add comprehensive Python type hints · #135 Integrate mypy or Pyright into CI · #136 Add coverage reporting · #137 Establish a minimum coverage threshold · #139 Organize tests by tools, LLM, memory, voice, Android · #142 Add performance and memory profiling · #143 Add dependency vulnerability scanning · #147 Create a reproducible build process · #148 Build a professional plugin marketplace · #150 Implement plugin permissions and isolation · #152 Publish English and Hindi documentation · #154 Build an official project website · #155 Improve README and installation guides · #164 Publish reproducible benchmark results · #171 Create advanced Docker/server deployment · #172 Expand the plugin developer ecosystem · #184 Long-duration stability testing.

### P0–P9 push record (doc-claimed)
4.0: P0/3.8.1 `9a724115`; Phase 2 `5b93f6c8` + `277c2b46`; Phase 3 head `ae63c652`; Phases 4–8 combined snapshot `3249ce65` (180 files), then `71ca7e5a` (README), `51a6ea70` (logo). 4.1: P0 `473683bd`, P1 `6201ec53`, P2 `75faaddf`, P3 `89e5b1f6`, P4 `8a81f496`, P5 `48a5b178`, P6 `df5964ff`, P7 `775b4108`, P8 `7fa11342`, P9 `cf94a8fa`. History rewrite: filter-repo, 48 commits, HEAD `7bb3eee`, force-pushed; re-application `98d8b763`; Decision-2 docs `a9e2c71e`; CI fix `79c450f4`; tracker merge `06d88e0e` (remote head at audit time). CI green on the new head (run 46694471915).

---

## 3. Benchmark & eval baseline

**Public benchmark** (`evals/benchmarks/`): **205 prompts, 164 passed (task success 0.80), 41 failed.** Two runs on 1 Dec gave identical 164/205 (reproducible). Composition: original 30 + 45 noisy_speech + 45 mispronunciation + 45 hinglish_slang + 40 multi_step. Per category: noisy_speech 41/45, mispronunciation 17/45 (37.8% — the decisive weakness), hinglish_slang 41/45, multi_step 36/40; everything else 100% except unknown 0/1. By path: local 155/186 (83.3%), on-device LLM 8/16 (50%), web 1/1. Latency: median 1.8 ms, p95 5,697.1 ms, max 76,642.8 ms (single LLM call on shared CPU); 16 prompts over the 2,000 ms budget (all LLM-path). Scoring is value-exact/rule-based, no fuzzy match, no LLM judge; 3 runs per prompt, majority ≥2/3 must pass; a crash is a failure; a "did you mean …?" suggestion fails the prompt.

**All 41 failures, grouped (recovered in full from `evals/benchmarks/reports/benchmark-2026-12-01-121417.json`):**
- **Tool selection — 23.** Router/skill parsers fail on misspelled words; 19 of 23 end in a "Did you mean …?" suggestion (which never produces an answer). Examples: "wut is the tyme", "tym kya hai", "samae kya hai", "calculet 45 * 12", "convirt 5 kilometers to miles" (misspelled unit read as currency code MYL/MIL), "squar root of 144", "jok sunao", "flip a con".
- **Hinglish — 9.** Romanized Hindi that does not route: "paanch plas teen kitna hai", "tum kon ho", "namste", "namastey", "helo", "kya haal hai (bhai)", "what can you do yaar/please". No Devanagari Hindi prompts exist in the 205 set.
- **Multi-step tasks — 4.** ms37/ms38: AgentLoop passes the full compound query to every step handler (first conversion repeated twice, second missing). ms39/ms40: arithmetic and coin-flip clauses cannot be planned (no such tools in the agent registry) → `needs_clarification`, empty reply.
- **Arithmetic parsing vs filler words — 4.** ns26–ns29: "calculate 45 * 12 umm", "umm calculate 45 * 12", "calculate calculate 45 * 12", "calculate 100 - 37 umm" — filler words / repeated keywords break the arithmetic branch.
- **Error recovery — 1.** b30 "zzqx unknown gibberish": the on-device LLM answers confidently with the capitals of France and Japan (echoed from preceding prompts) instead of clarifying/refusing.
- **Reasoning, function calling, memory, reference resolution, Hindi, Bhojpuri, browser automation — 0.** Unmeasured, not proven absent: the set contains no such prompts.

**Companion evals:** offline eval (`evals/run_eval.py`, 200 prompts): 140 scored, **138 passed (98.57%)**, 2 failures (#114 routing, #185 ambiguous). Model eval on the other 60: **29/60 correct (48.3%)**, 0 invented personal facts, retry recovery 6/17 (35.3%). Quality eval: **66/84 (78.6%)**, 17 confident-but-wrong (20.2%), traps refused 13/13. **Honest reading:** the 0.80 headline is mostly a routing/local-skill number; LLM-answer quality (48.3% model eval, 50% LLM path in the benchmark) is far lower, and a 92% headline built on routing alone would still leave LLM answers far below it.

**What is needed for 92%+ (≥189/205, i.e. fix ≥25 of 41):** (1) phonetic/fuzzy normalisation before routing + a rule that a high-confidence fuzzy match executes instead of suggesting (fixes ~20 of the 28 mispronunciation failures — the decisive lever); (2) strip filler words/false starts/repeated keywords before the arithmetic parser (4 fails); (3) route "kya haal hai" → greeting and strip politeness/slang particles ("yaar", "please") for help (4 fails); (4) AgentLoop passes each clause's text to its step handler + make arithmetic/coin-flip plannable registry tools (4 fails); (5) pre-LLM gibberish guard or post-LLM confidence/echo check (1 fail). **For 1000+ prompts:** no expansion plan exists in the repo; missing — new categories (Bhojpuri, memory/recall, reference resolution, multi-turn, reasoning, browser automation, function-calling-as-prompts), a held-out split (without it, tuning the router against the 205 will overfit), a prompt-generation/review process, and run-time budget (205 prompts ≈ 7.5 min with LLM; 1000 ≈ 35+ min; LLM path has no wall-clock timeout — one call took 45+ min under load on 30 Nov). Noisy/mispronunciation categories are text proxies for ASR errors, not real audio.

---

## 4. Bugs, contradictions & stale docs found

1. **Version is 4.0.0 in code, 4.1.0 in docs.** `peter/__init__.py:3` `__version__ = "4.0.0"`, `pyproject.toml` 4.0.0, README badge 4.0.0 — but `docs/architecture.md`, v41 item 145 and `PETER_41_ROADMAP.md` say 4.1.0. `docs/CHANGELOG.md` has **no 4.1.0 section** (only "Unreleased — PETER 4.1 decisions" plus two `## 4.0.0` sections); the 4.1 changelog lives only in root `PETER_41_CHANGELOG.md`.
2. **README test count stale.** `README.md:178` says "1,764 passed + 9 skipped" (P0 figure); P9 final is 2,476 passed + 9 skipped. `docs/architecture.md:96` says 2,370 passed (P7 figure) while claiming "No stale figures remain" (v41 item 145).
3. **README settings count stale.** README says "All 16 settings" — `config.example.json` now has **18 keys** (`retention` and `backup` added in P9 item 182).
4. **README history caveat stale after the rewrite.** README Privacy section still warns old commits (up to `9e99967e`) contain personal values and "Snapshot pushes cannot rewrite history" — but v41 item 11 records the history rewrite + force-push (HEAD `7bb3eee`, zero personal strings). Only still true for pre-rewrite clones, which it does not say.
5. **v41 item 10's own note is stale.** It says "`docs/v40-tracker.md:366` still says the Phase 4–8 push 'NOT LANDED'" — line 366 (M10) now says "PUSH: LANDED … commit `3249ce65`". M6–M9 "PUSH NOT LANDED" lines remain and are historically correct.
6. **v40 row 1B.2 contradicts the shipped 14-tool set.** It says "the shipped 6-tool set stays shipped; wider configs do NOT ship" — true at Phase 2, superseded by P3/v41 items 69–70 (14 tools shipped, D14 42/42). Row never updated.
7. **Close-out text contradicts later row states (stale close-outs, not wrong rows).** v41 P3 close-out says "Item 80 stays BLOCKED", but row 80 is VERIFIED. P0 close-out says items 3–4 PARTIAL and 11–12 BLOCKED, but all 17 P0 rows are now VERIFIED. `PETER_41_ROADMAP.md` P0 header still says "13 verified, 2 partial, 2 blocked".
8. **Line-count drift vs tracker claims.** `android/peter_android.py` measured 8,077 lines (item 145 claims 8,061); `main.py` 1,712 (item 130 claims 1,585); `peter/assistant.py` 1,950 (claims 1,912). `peter/skills.py` 2,222 matches exactly. README is 197 lines vs the ~150-line target in v40 row 2G.36 (target missed).
9. **Remote/working-copy divergence, acknowledged in-tracker.** Item 147: 32 failures + 1 collection error sit in 31 stale flat test files that exist on the remote but were deleted from the working copy by the P7 reorg — snapshot push cannot delete them; browser-route deletion still needed. Item 157: `.github/` issue/PR templates exist locally but are absent from GitHub main. Updated `ci.yml` + `requirements-dev.txt` still need the browser-route push.
10. **v41 row 168 stale (security-relevant).** Row 168 still says Nmap is "explicitly not built" — but `peter/devsec/nmap_scan.py` exists and is wired (`peter/tools/devsec.py` imports it; `peter/assistant.py:1836–1841` executes the confirmed scan). The tracker should be updated, not the code.
11. **Safety-relevant honest negatives recorded but unresolved.** Item 126: fall detector validated on real UniMiB SHAR data detects **0/4,192 falls** (sensitivity 0.0000, specificity 1.0000); thresholds not retuned, prototype not removed — must not be presented as a safety feature. Item 102: voiceprint still "EXPERIMENTAL … validated on synthetic voices only, NOT strong security". Item 43: PIN challenge wired but **inactive in production** (no persistent PIN storage, no setup/unlock UI). Item 46: `SecondBrain.answer()` still builds its own LLM prompt without the prompt-safety consumer.
12. **Plugin signing disagreement.** The P7 roadmap claims HMAC-SHA256 plugin signing shipped and verified, while `SECURITY.md` still says plugins are "not signed or verified" — needs reconciling in Phase 6.
13. **Credential rotation disagreement.** The P0 close-out calls credential rotation (item 12) "the user's action"; the P6 triage marks it "RESOLVED" — treat as unverified, owner = user.

---

## 5. Tech debt (measured)

- **191 broad `except Exception` handlers** (brief said ~170), 0 bare `except:`. By directory: `peter/` 120, `android/` 59, `main.py` 8, `tests/` 4. Top files: `android/peter_android.py` 58, `peter/assistant.py` 28, `peter/skills.py` 22, `peter/computer/desktop.py` 10, `peter/reliability.py` 9. ~64 of 191 log/print within 2 lines; many silently swallow (`return False`, `pass`, bare `return`, `return None`) with no logging. Newer modules are already protected: `tests/test_wave6.py::test_new_phase1_modules_have_no_bare_except` forbids `except Exception` in 15 newer Phase-1 modules (allowlist: only `scheduler.py`, `privacy_dashboard.py`, `degradation.py`). Narrower tuple handlers (not in the 191): `except (OSError, ValueError)` ×44, `except (TypeError, ValueError)` ×43.
- **God file: `android/peter_android.py` — 8,077 lines** (brief said ~9,900), `__version__ = "3.8.1"`. 296 top-level `def`s, 11 top-level classes, 398 `def` lines total. `AndroidAssistant` alone: 4,085 lines, 53 methods; `handle()` is the god-dispatch. Partial modularisation already exists (`pa_core/`, `android/pa_extra.py`); several blocks are explicitly marked "mirror peter/…" (duplicated logic between `android/` and `peter/`). Split outline ready (audio, voice, knowledge/memory, parsers, services, features, assistant, CLI, security) with `peter_android.py` kept as a thin re-export shim; `AndroidAssistant` last.
- **10 largest Python files:** `android/peter_android.py` 8,077 · `peter/skills.py` 2,222 · `peter/assistant.py` 1,950 · `main.py` 1,712 · `android/pa_core/strings_data.py` 1,509 · `peter/extras.py` 1,482 · `android/pa_extra.py` 1,456 · `tests/test_android.py` 1,373 · `tests/android/test_android.py` 1,373 · `peter/store.py` 1,315. **Test duplication:** the two `test_android.py` files have the same line count but different md5s — near-duplicates, not identical copies.
- **Dependencies:** mostly pinned (`SpeechRecognition==3.18.0`, `pyttsx3==2.99`, `wikipedia==1.4.0`, `requests==2.34.2`, `pytest==8.3.4`, `ruff==0.6.9`, `mypy==2.4.1`, `pip-audit==2.10.1`). Unpinned: `numpy` and `pypdf` (dev), `audioop-lts`/`standard-aifc` (android). Laptop/Android drift: `SpeechRecognition` 3.18.0 vs 3.10.4, `requests` 2.34.2 vs 2.31.0, `pyjokes` 0.8.3 vs 0.6.0. Unmaintained: `webrtcvad==2.0.10` (installer skips it; test suite needs it). No lockfile, no hashes. `argon2-cffi>=23.1.0` lower bound only. Version drift: `pyproject.toml` 4.0.0 vs `android/peter_android.py` 3.8.1.
- **TODO/FIXME/XXX/HACK markers: 21 — all `TODO`, zero of the others — and none is real outstanding work.** All 19 in `peter/devsec/` are string literals inside code-generation templates; the 2 in tests assert those template strings appear. Genuine TODO debt by this marker scan: 0.
- **CI (`.github/workflows/ci.yml`, local copy newer than remote):** single job `test`, matrix Python 3.11/3.12. Ruff hard gate; mypy report-only (`continue-on-error`, 150 errors in 38 files at first local run); pytest + coverage hard gate; coverage upload as artifact (not Codecov; `fail_under = 76` in `pyproject.toml`, not enforced in CI); pip-audit report-only (known findings 1 Dec 2026: 3 in setuptools 80.10.2, 1 in pytest 8.3.4); eval gates hard gate (`python evals/run_eval.py --fail-under 0.90`, offline 200 prompts). **Gaps:** no bandit/safety scan, no Android/Termux job, no lockfile/hash check; mypy excludes `android/`. No scanner (ruff/mypy/pip-audit/bandit/safety) was runnable in the audit shell — live dependency-vulnerability state could not be independently verified here; the only evidence is the CI file's own comment.

---

## 6. Security posture (summary; full detail in `PETER_50_SECURITY_REPORT.md`)

**Controls verified:** SQLite store (WAL, schema v4, audit SHA-256 hash chain); encrypted memory export (PBKDF2-HMAC-SHA256, 200k iterations, device key 32 random bytes, mode 0600, HMAC verified before import); PIN (Argon2id/scrypt, salted, versioned, constant-time compare); Nmap three-gate defence (nonce confirmation, loopback/RFC1918/link-local only, discovery flags only, argv never `shell=True`); prompt-safety consumer on grounding results; injection defence (~27 regex patterns, 25/25 flagged in eval); log scrubbing + 0600 private files; backup with SHA-256 manifest and verify-before-restore (key never backed up, assert-guarded).

**Gaps (open, with owners):**
- **Live DB not encrypted at rest** (v41 item 37, BLOCKED) — `peter.db` is plaintext SQLite; needs the user's key decision. **High.**
- **No PIN brute-force protection** (no attempt counting, lockout, or delay) **and the PIN gate is inactive in production** (no persistent PIN storage; nonce confirmation is the real gate). **High.**
- **Encryption is NOT AES** — HMAC-SHA256 keystream XOR + HMAC tag, stdlib-only; never describe it as AES. No AEAD. **Medium (documented honestly).**
- **No device-key backup/export/rotation** — if `memory_encryption.key` is lost, encrypted exports made with it are unrecoverable. **Medium.**
- **SecondBrain prompt-safety gap** — `SecondBrain.answer()` builds its own LLM prompt without the prompt-safety consumer. **Medium.**
- **Backups are plaintext** (integrity protected, confidentiality not); **wipe leaves a plaintext backup** in sibling `backups/` until the user deletes it. **Medium.**
- **API keys/tokens not scrubbed from logs** (`scrub_log_text` covers only password/PIN/OTP). **Low.**
- **Plugin sandbox is cooperative, in-process** — not OS-level; signing status disputed (see §4.12). **Medium.**
- **No independent security audit** (v40 item 1E.4 / v41 item 52) — architecture doc is a self-assessment, explicitly not an audit. **High (process).**

**Secrets scan (read-only grep, gitignored local-only files excluded):** PNR: ZERO hits anywhere. Real emails: ZERO. API keys/tokens: ZERO real values (test fixtures only). Phone numbers: ZERO non-placeholder 10-digit numbers. Local-only files (`my_info_private.json`, `history.json`, etc.) confirmed gitignored; contents not opened.

---

## 7. Blockers (need the user or third parties — documented, not faked)

| Blocker | Exact reason | Owner |
|---|---|---|
| Signed APK GitHub Release | No Gradle build in this VM; creating a GitHub Release needs the browser route. Signing key itself is NOT blocked (ADR 0013: keystore generated 1 Dec, stored outside repo at mode 0600). `docs/releases.md` still saying "no signing key and no decision" is stale. | Build: machine with Gradle/Android SDK; Release: user / browser route |
| Signed Windows installer | Sources exist but never built on Windows; no Windows build/signing env here. | User (Windows machine) |
| Wake-word retrain | Needs recordings from 20+ speakers (user recruits); recordings on the phone (20+ "Hey Peter" clips across rooms/noise/distances + negatives like "peter pan"). Current model is TTS-trained, measured FAR 0.33, "peter pan" false-triggers. Checklist exists: `docs/hotword-retrain-checklist.md`. | User (recruit + record) |
| 50 beta users + retention | Beta infra shipped (`peter/beta.py`, feedback/failures tables, CLI, dashboard) but store is honestly empty (0 total); recruitment is the user's job. | User (recruit) |
| Independent security audit | Needs an external auditor; none exists. `SECURITY.md` defines the private-report process. | Third-party auditor (user engages) |
| Competitor comparison | Method exists (`docs/benchmarks/comparison-protocol.md`) but needs an Android phone with Google Assistant, an iPhone with Siri, ChatGPT app in voice mode, a human operator, Peter on a real phone, and the user's go-ahead. No comparison numbers exist anywhere. | User (devices + go-ahead + operator) |
| Hugging Face publication | No HF publication flow in the repo; needs the user's HF account and consent. | User (account + consent) |
| Official Google OAuth (Calendar/Drive/Gmail) | Wiring done (stdlib-only OAuth2 + real API calls, mock-tested) but `available()` stays False until the user supplies OAuth client credentials and completes sign-in; no live Google call has been made. | User (consent + credentials + sign-in) |
| Smart home / wearables / cars | No integration code exists (v41 items 165–167 BLOCKED); no devices exist. Tracker 1G.2: "groundwork only, no speculative integrations". | User (hardware) + future build |
| Live-store encryption key decision (item 37) | Needs the user's key decision + key-loss story. | User |
| Nmap per-use go-ahead (items 168–169) | User's go-ahead each time a scan runs. | User |
| Credential rotation (item 12) | Disputed status (see §4.13); owner = user. | User |

---

## 8. Device-testing evidence (confirmed only)

- **Laptop test passed on 1 Dec 2026 (no errors).**
- **Phone update done on 1 Dec 2026.**

Unknown / not stated: device models, Android/Windows versions, test cases run, and any detail of the results — the working-copy docs searched did not record them, so nothing further is claimed. Corroborating limits from the tracker: no real-phone Peter run exists (item 163); the APK has never been built by Gradle here nor installed on a real phone (ADR 0013); no network scan has ever run from this VM (not on the user's LAN). Checklists exist (`docs/windows-test-checklist.md`, `docs/android/phone-test-final.md`) but are not filled with results.

---

## 9. What Phase 0 did NOT do (and why)

- Did not re-implement or re-test completed P0–P9 work (brief rule). Where a completed item was found stale or wrong (e.g. row 168, README caveat, v40 row 1B.2), it is listed in §4 as a defect to fix, not silently re-done.
- Did not run the eval suite's full LLM path beyond the recorded 1 Dec runs (the two identical 164/205 runs are the baseline; re-running is Phase 3 work).
- Did not verify remote-head/commit claims with git (working copy is not a git repo); all commit claims above are doc-claimed.
- Did not invent device models, test results, beta users, or comparison numbers. Anything not in a file is marked unknown.

---

## 10. Phase 0 deliverables

- `PETER_50_MASTER_AUDIT.md` (this file)
- `PETER_50_IMPLEMENTATION_ROADMAP.md` (phases + master tracker of every brief item)
- `PETER_50_CHANGELOG.md`
- `PETER_50_TEST_REPORT.md`
- `PETER_50_SECURITY_REPORT.md`

**Next: Phase 1 (product authenticity — implementable parts) and Phase 3 (AI accuracy), in that order, per the program order. The master tracker in the roadmap carries every brief item with its status; nothing is unaccounted for.**
