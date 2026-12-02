# PETER 5.0 — Implementation Roadmap & Master Tracker

**Date:** 1 Dec 2026 (Phase 0)
**Program:** Evolve PETER into a globally competitive, privacy-first, multilingual autonomous personal AI agent — without rebuilding from scratch, without dropping anything.
**Baseline:** Remote head `06d88e0e` (CI green, website live). Full suite: 3,214 passed + 2 pre-existing environment failures + 11 skipped. Benchmark: 205 prompts, 164 passed (0.80). Full audit: `PETER_50_MASTER_AUDIT.md`.

## Program rules (non-negotiable, from the brief §1 + standing rules)

| # | Rule | Status |
|---|---|---|
| R1 | Preserve all 125 existing features | ENFORCED |
| R2 | Preserve all 77 registered Agent Tools | ENFORCED |
| R3 | Do not remove working functionality | ENFORCED |
| R4 | Do not create duplicate tools or features | ENFORCED |
| R5 | Preserve existing permissions and confirmation requirements | ENFORCED |
| R6 | Preserve local-first architecture | ENFORCED |
| R7 | Cloud AI must remain opt-in | ENFORCED |
| R8 | Never expose API keys, credentials or private data | ENFORCED |
| R9 | Do not claim a feature is complete without implementation and tests | ENFORCED |
| R10 | Maintain backward compatibility wherever possible | ENFORCED |

The 77 registered Agent Tools and the 14 function-calling tools are separate systems. Improve function calling without replacing or confusing the registry.

## Phase order

1. **Phase 0 — Audit (this phase).** DONE. Inspect, baseline, document. No P0–P9 work repeated unless a genuine defect was found (defects found are listed in the audit §4).
2. **Phase 1 — Product authenticity.** Implementable parts only (docs, website, latency measurement, crash telemetry, installer sources). Blocked parts (signed APK release, Windows build, wake-word retrain, demo video/GIFs) stay BLOCKED with owners.
3. **Phase 3 — AI accuracy.** Fix the 41 benchmark failures, expand toward 1000+ prompts, function calling 14→30+, hardware-aware model selection, multi-step autonomy, multilingual.
4. **Phase 6 — High-value features.** Accessibility stability, UPI/SMS hardening, encrypted memory (user-controlled key, encrypted DB, backup encryption, recovery, rotation), official Google providers (OAuth — needs user), plugin marketplace hardening, ecosystem evaluation.
5. **Phase 7 — Code quality.** Split `peter_android.py`, typed error handling (191 handlers), mypy/ruff/coverage/security/dependency CI, docs in English AND Hindi.
6. **Section 10 — Frontier.** Adaptive planning, advanced memory, agent intelligence, security hardening, reliability/soak.
7. **Section 11 — External benchmarks.** GAIA, WebArena, OSWorld, AndroidWorld, AgentDojo (official protocols, reported separately).
8. **Phases 2 / 4 / 5 — Prepare everything preparable without faking anything** (feedback dashboard, public failure tracker, benchmark dataset + scoring code, Hugging Face dataset docs, demo scripts, contributor guidelines, good-first-issue labels). No invented beta users, feedback, test results, or comparisons — ever.

Phases 2/4/5 depend on the user and third parties for their core outcomes (recruitment, devices, accounts); their preparable infrastructure is built alongside the implementable phases.

## Status vocabulary

- **DONE** — implemented + tested, with evidence.
- **PARTIAL** — implemented but incomplete; the note says what is missing.
- **BLOCKED** — cannot proceed; the note gives the exact reason and whose action it needs.
- **NOT STARTED** — no work done yet.
- **ENFORCED** — a standing rule, complied with throughout.
- **NOT MET** — an acceptance criterion not yet satisfied.

## Master tracker — every brief item

Nothing is silently dropped. Every item from the PETER 5.0 brief (Phase 0, Phases 1–7, Section 10, Section 11, Sections 12–14, plus the 10 program rules) appears below with exactly one status. A BLOCKED item counts as accounted for, not missed.

### Phase 0 — Complete existing development

| ID | Item | Status | Note |
|---|---|---|---|
| 0.1 | Inspect the complete repository | DONE | 483 Python files, 122,507 LOC, 913 files; 4 parallel audit passes |
| 0.2 | Read README, CHANGELOG, AUDIT, ROADMAP, TEST_REPORT | DONE | README, docs/CHANGELOG.md, PETER_41_CHANGELOG.md, v40/v41 trackers, both roadmaps, PETER_41_TEST_REPORT.md read |
| 0.3 | Inspect all existing implementation files | DONE | peter/, tests/, android/, evals/, installer/, android-app/ surveyed |
| 0.4 | Identify completed, partial, missing, blocked tasks | DONE | v40 196/205 done; v41 97V/58P/23B/9NV/3M |
| 0.5 | Review existing P0–P9 work | DONE | Push chain + history rewrite + CI-green verified in docs |
| 0.6 | Identify unfinished tasks | DONE | 9 open v40 rows + 93 non-done v41 rows listed in the audit |
| 0.7 | Identify bugs and technical debt | DONE | 13 doc/code contradictions + 191 broad handlers + god file + dependency gaps |
| 0.8 | Compare previous and current implementation | DONE | Pre-rewrite state (backup + docs) vs current head; rewrite verified clean, force-pushed 1 Dec |
| 0.9 | Identify existing functionality that must not be changed | DONE | 125 features, 77 tools, 14 function-calling tools, 10 agents, confirmation gates, local-first |
| 0.10 | Create PETER_50_MASTER_AUDIT.md | DONE | This program's audit doc |
| 0.11 | Create PETER_50_IMPLEMENTATION_ROADMAP.md | DONE | This file |
| 0.12 | Create PETER_50_CHANGELOG.md | DONE | Phase 0 changelog |
| 0.13 | Create PETER_50_TEST_REPORT.md | DONE | Baseline: 3,214 passed + 2 pre-existing failures + 11 skipped; benchmark 164/205 |
| 0.14 | Create PETER_50_SECURITY_REPORT.md | DONE | Controls, gaps, secrets scan (zero), blockers |
| 0.15 | Do not repeat completed P0–P9 tasks unless a genuine defect is found | ENFORCED | Defects found are listed in the audit §4; nothing re-done |

### Phase 1 — Product authenticity (first 30 days)

| ID | Item | Status | Note |
|---|---|---|---|
| 1.1 | First signed Android APK GitHub Release | BLOCKED | No Gradle build in this VM; Release creation needs the browser route. Signing key exists (ADR 0013). |
| 1.2 | Signed Windows installer | PARTIAL | Sources verified (`installer/windows/build_installer.py`, `peter.iss` Inno Setup 6, version now 5.0.0); build steps documented in `docs/upgrade.md`; never built or tested on Windows; no signing env here. Needs a Windows machine. |
| 1.3 | Publish SHA-256 checksums | BLOCKED | No release artifacts exist to checksum yet. |
| 1.4 | Provide release notes | PARTIAL | 5.0.0 draft section added to `docs/releases.md` (in-progress items, measured baseline, known limitations, blockers); checksums PENDING — no release artifacts exist yet, so no release notes can be final. |
| 1.5 | Provide installation and upgrade instructions | DONE | Install instructions in README + `docs/getting-started.md`; upgrade instructions now in new `docs/upgrade.md` (4.1 → 5.0, verified commands, backup-first, rollback path, Windows-installer build steps). |
| 1.6 | Verify release artifacts | BLOCKED | No artifacts to verify yet. |
| 1.7 | Device testing documentation | PARTIAL | New `docs/device-testing.md` consolidates the only 2 confirmed facts (laptop test passed 1 Dec, no errors; phone update done 1 Dec) + explicit unknown list; checklists exist (`docs/windows-test-checklist.md`, `docs/android/phone-test-final.md`, both unfilled). Device models, OS versions, test cases: unknown, must not be invented. |
| 1.8 | Wake-word retrain (20+ speakers; FAR <1/hr; detection ≥95%; separate train/eval sets) | BLOCKED | Needs recordings from 20+ speakers — user recruits. Checklist exists (`docs/hotword-retrain-checklist.md`). Current model TTS-trained, measured FAR 0.33, "peter pan" false-triggers. |
| 1.9 | Voice response latency (first audio <1s; P95 <2s; measure STT/inference/TTS/total separately) | PARTIAL | Per-component measurement done on this VM (`docs/performance-latency.md`, `evals/latency/`): STT median 127.4 ms, inference median 2,900.4 ms (real GGUF Qwen2.5-1.5B), TTS median 449.9 ms; local path total median 1.0 ms, LLM path median 18,377.7 ms (n=3) — LLM path does NOT meet the targets. Real-device voice first-audio/P95 NOT measured — needs a real device. |
| 1.10 | Stability (99%+ crash-free; crash telemetry with privacy controls, error tracking, recovery) | PARTIAL | Crash telemetry with privacy controls built (`peter/telemetry.py`, `docs/telemetry.md`): opt-in default OFF, local-only, consent re-read per call; error tracking + recovery hooks wired into `run-supervised`; crash-free rate now measurable (closed sessions only, target unknown until 30 closed sessions). 99%+ target NOT measured — no opted-in sessions on real devices yet. |
| 1.11 | Demo video in README | BLOCKED | No video exists. Script exists (`docs/demo-video-script.md`, 156 lines). Needs recording + user. |
| 1.12 | Feature GIFs | BLOCKED | No GIFs exist; needs recording on a real device. |
| 1.13 | Launch project website | PARTIAL | Website LIVE (GitHub Pages, HTTP 200), updated to 5.0.0 (in progress) with status, benchmark 164/205 (0.80) and test baseline; 5.0 itself is in progress. |
| 1.14 | Publish setup instructions | DONE | README quick start + `docs/getting-started.md` + Hindi `docs/hi/getting-started.md`. |
| 1.15 | Screenshots and architecture documentation | PARTIAL | Architecture docs fixed at 5.0.0 with measured line counts (`docs/architecture.md`); zero screenshots exist anywhere in the repo (searched `website/`, `docs/`, `assets/` — only logo SVGs and launcher icons). Blocked on real-device screenshots; no fakes created. |

### Phase 2 — Real users (30–90 days)

| ID | Item | Status | Note |
|---|---|---|---|
| 2.1 | Recruit 50 beta users | BLOCKED | User recruits; no real users exist yet. |
| 2.2 | Include students, friends, Hindi-speaking users | BLOCKED | Depends on 2.1. |
| 2.3 | Collect structured feedback | PARTIAL | Beta infra verified end-to-end 2 Dec 2026 (submit → list → status → summary; empty/bad-category rejected); store honestly empty (0 rows live). 3 beta bugs fixed (empty-report lie, negated device phrasing, CLI bad-category). |
| 2.4 | Track successful and failed tasks | PARTIAL | Beta failures table verified (record/list/status/summary); failed-task side exists, 0 rows live. Successful-task counting exists in `peter/analytics.py::success_rate`, 0 runs recorded. |
| 2.5 | Create a public failure tracker | PARTIAL | Beta failures table + dashboard panel exist; publishable doc `docs/failure-tracker.md` created 2 Dec 2026 (honest state: 0 real failures, 0 users); NOT published — blocked on his go-ahead. |
| 2.6 | Publish weekly releases | BLOCKED | No users; no release cadence yet. |
| 2.7 | Maintain a changelog | DONE | `docs/CHANGELOG.md` + `PETER_50_CHANGELOG.md` maintained. |
| 2.8 | Track retention and user satisfaction | BLOCKED | No users yet. |
| 2.9 | Target: ≥20/50 active after one week | BLOCKED | Depends on 2.1. |
| 2.10 | Feedback dashboard: active users | PARTIAL | `/beta` JSON panel exists; NO active-user computation exists anywhere — cannot be built honestly until users exist. |
| 2.11 | Feedback dashboard: weekly retention | PARTIAL | Panel exists; NO retention computation exists anywhere — needs users + elapsed time. |
| 2.12 | Feedback dashboard: successful tasks | PARTIAL | Dashboard panels exist; empty. |
| 2.13 | Feedback dashboard: failed tasks | PARTIAL | Beta failures table + panel exist; empty. |
| 2.14 | Feedback dashboard: crash rate | PARTIAL | Diagnostics panel exists; no crash data. |
| 2.15 | Feedback dashboard: feature usage | PARTIAL | Analytics panel exists; no usage data. |
| 2.16 | Feedback dashboard: user feedback | PARTIAL | Beta feedback table exists; empty. |
| 2.17 | Do not collect personal data without consent | ENFORCED | Consent-based by design; nothing collected. |

### Phase 3 — AI accuracy and intelligence

| ID | Item | Status | Note |
|---|---|---|---|
| 3.1 | Fix benchmark failures: analyse all 41 failed prompts | DONE | All 41 recovered from `evals/benchmarks/reports/benchmark-2026-12-01-121417.json` and analysed in Phase 0. |
| 3.2 | Group failures (reasoning, tool selection, function calling, memory, reference resolution, Hindi, Hinglish, Bhojpuri, browser automation, multi-step, error recovery) | DONE | Tool selection 23, Hinglish 9, multi-step 4, arithmetic/filler 4, error recovery 1; rest 0 = unmeasured. |
| 3.3 | Target: 92%+ benchmark accuracy | DONE | Original 205: **205/205 (100%)** on 2 Dec 2026 (report `benchmark-2026-12-02-032551.json`), target ≥189 met. Fix plan fully implemented: fuzzy normalisation, filler stripping, Hinglish routing, AgentLoop clause splitting + internal arithmetic/coin-flip steps, gibberish guard; multi-step 40/40. Expanded 853 tuning set is 694/853 (81.4%) — harder new categories; see 3.4. |
| 3.4 | Expand benchmark 205 → 1000+ prompts (noise, mispronunciation, code-mixed, ambiguous, multi-turn, complex multi-step, tool failures, adversarial, offline, real-world workflows) | DONE | **205 → 1,029 prompts** (853 tuning + 176 held-out). New categories: bhojpuri, devanagari, memory_recall, reference_resolution, multi_turn, reasoning, browser_automation, function_calling, code_mixed, ambiguous, tool_failure, adversarial, offline, real_world_workflows. Procedure + per-category counts in `docs/benchmark-expansion.md`. |
| 3.5 | Maintain a fixed held-out evaluation set | DONE | Held-out set `evals/benchmarks/held_out.json`: **176 prompts, 17%, seed 20261202**, stratified per category, dialogue groups atomic. Never used for tuning. NOT run yet — reserved for final evaluation. |
| 3.6 | Function calling 14 → 30+ tools (schema validation, parameter extraction, error handling, permission checking, result verification, retry limits; 90%+ per tool) | PARTIAL | **14 → 34 tools** (20 new, all with real backends; `send_sms` deliberately NOT added — no backend). Validator edge cases 44/44 (100%). D34 model probe COMPLETE (2 Dec 2026): **96/102 value-exact (94.1%), 31/34 tools at 3/3**; below target: `take_note` 1/3, `create_calendar_event` 0/3, `convert_units` 2/3. 90%+ per-tool target not met for those 3 tools. |
| 3.7 | Model intelligence: hardware-aware selection (Qwen3 3B–7B, Gemma, existing local, optional cloud; by RAM/CPU/GPU/latency/complexity/accuracy/power) | PARTIAL | Hardware-aware selection implemented (catalogue, detection, selection rules, decision log). Measured on a fixed 20-prompt set: Qwen2.5-1.5B 15/20 true (75%), Gemma-2-2B 18/20 true (90%), Qwen2.5-0.5B 10/20 true (50%, English-only fallback). Qwen3-4B NOT measured (2 stalled attempts under load, needs a quiet VM); Qwen3 has no 3B/7B size (4B/8B exist); 7B/8B ruled out (RAM); cloud never called. `docs/model-selection.md`. |
| 3.8 | Multi-step autonomy: 3–5 dependent-step tasks tested (no booking/spending without permission; ask before external messages; verify each step; recover safely) | DONE | AgentLoop clause-splitting fixed; arithmetic/coin-flip as internal plan steps (registry still 77 tools). 16-scenario suite all passing (3 consecutive runs); gates verified — 0 bookings/messages without permission; failed step stops the chain; transient failure recovered on single retry. Multi-step benchmark 40/40. |
| 3.9 | Multilingual: improve Hindi, Hinglish, Bhojpuri first | DONE | Hinglish round-trip WER 0.613 → 0.094 (Roman→Devanagari transliterator in `peter/piper_tts.py`); Hindi STT WER 0.067; Bhojpuri STT WER 0.391 (Hindi-model fallback). Bhojpuri TTS verified NOT AVAILABLE (Piper has no Bhojpuri voice; MMS-TTS bho HTTP 401) — Hindi-voice fallback implemented and labelled as such. `docs/multilingual.md`. |
| 3.10 | Evaluate real STT/TTS for Marathi, Tamil, Bengali (measure each independently) | DONE | Measured independently with real models: Marathi STT WER 0.042 (Sherpa IndicConformer), Tamil 0.222, Bengali 0.097; Piper TTS 12/12 each (mr_IN-google, ta_IN-rasa_female, bn_BD-google). Vosk publishes no mr/ta/bn model (verified). `docs/multilingual.md`. No human listening test yet — needs native speakers (user recruits). |

### Phase 4 — Public benchmark and proof

| ID | Item | Status | Note |
|---|---|---|---|
| 4.1 | Open Hinglish/Bhojpuri voice-agent benchmark (prompts, audio samples with permissions, datasets, scoring code, instructions, results, reproducible scripts) | PARTIAL | Publication package `docs/open-benchmark-package.md` created 2 Dec 2026; `docs/benchmarks/results.md` refreshed to 205/205 + 694/853; audio samples with permissions NOT collected (text-prompts-only); not published as an open benchmark — blocked on his go-ahead. |
| 4.2 | Fair competitor comparison (Google Assistant, Siri, ChatGPT Voice; same 100–200 tasks, same device/operator/instructions/network, repeated trials, scoring; publish wins and losses; never manipulate) | BLOCKED | Protocol `docs/benchmarks/comparison-protocol.md` verified + fixed 2 Dec 2026 (rotated run order, §9 amendments, stale 24/24 figure corrected); needs user's devices + operator + go-ahead. No comparison numbers exist. |
| 4.3 | Performance reporting (latency, P50/P95, battery, RAM, CPU/GPU, offline success, task completion, crash-free) | PARTIAL | `docs/performance-latency.md` extended 2 Dec 2026 (verified-numbers table + NOT-measured table + device measurement protocol); text-mode latency measured; battery/RAM/CPU/GPU/offline/crash-free on device NOT measured — blocked on a real device. |
| 4.4 | Independent security audit (scope, methodology, vulnerabilities, severity, fix status, retest) | BLOCKED | Audit brief `docs/independent-audit-brief.md` created 2 Dec 2026 (scope, methodology, deliverables; G1/G3/G4/G8 as targets). Audit itself needs a third-party auditor; user engages. |
| 4.5 | Hugging Face publication (benchmark dataset + scoring tools, docs, licensing, privacy safeguards) | BLOCKED | Publication spec `docs/huggingface-publication.md` created 2 Dec 2026 (dataset + demo-space specs). Needs the user's HF account and consent. LICENSE copyright holder CONFIRMED 2 Dec 2026: "Golu Kumar" (was "Alex Sharma", the fictional persona). |

### Phase 5 — Global visibility and community

| ID | Item | Status | Note |
|---|---|---|---|
| 5.1 | YouTube demonstration videos | BLOCKED | Draft script outline in `docs/community-launch-drafts.md` §5.1 (builds on `docs/demo-video-script.md`); NOT recorded. Unblock: user records + posts from his channel. |
| 5.2 | Hindi Instagram Reels | BLOCKED | Draft outline in `docs/community-launch-drafts.md` §5.2 (3 parts, 16–20 s, no music); NOT recorded. Unblock: user records + posts from his Instagram account. |
| 5.3 | Technical blog posts | BLOCKED | Draft outline in `docs/community-launch-drafts.md` §5.3; NOT published. Unblock: user approves publishing under his name + picks the platform. |
| 5.4 | Explain how on-device Bhojpuri AI was developed | BLOCKED | Depends on Bhojpuri work (v41 #95 MISSING — no genuine Bhojpuri TTS; Hindi-voice fallback only, labelled). Draft section in `docs/community-launch-drafts.md` §5.4 marked as "what we tried, what is still missing". Unblock: genuine Bhojpuri voice verified by fluent-speaker listening test, or user approves publishing the honest "still missing" version. |
| 5.5 | Launch on Hacker News | BLOCKED | Draft post in `docs/community-launch-drafts.md` §5.5; NOT posted. Unblock: user posts from his HN account + go-ahead. |
| 5.6 | Share with r/LocalLLaMA | BLOCKED | Draft post in `docs/community-launch-drafts.md` §5.6; NOT posted. Unblock: user posts from his Reddit account + go-ahead. |
| 5.7 | Share with r/Android | BLOCKED | Draft post in `docs/community-launch-drafts.md` §5.7; NOT posted. Unblock: user posts from his Reddit account + go-ahead. |
| 5.8 | Share with relevant Indian developer communities | BLOCKED | Draft post in `docs/community-launch-drafts.md` §5.8; NOT posted. Unblock: user posts from his own accounts + go-ahead. |
| 5.9 | Launch on Product Hunt | BLOCKED | Launch outline in `docs/community-launch-drafts.md` §5.9; NOT launched. Unblock: user creates the launch from his account + approves final copy; real demo video + real-device screenshots still missing. |
| 5.10 | Publish updates on X | BLOCKED | Draft post in `docs/community-launch-drafts.md` §5.10; NOT posted. Unblock: user posts from his X account + go-ahead. |
| 5.11 | Contact Indian technology media | BLOCKED | Email template in `docs/community-launch-drafts.md` §5.11; NOT sent. Unblock: user approves outlet list + sends from his email. |
| 5.12 | Contact relevant technology YouTubers | BLOCKED | Outreach template in `docs/community-launch-drafts.md` §5.12; NOT sent. Unblock: user approves creator list + sends from his account. |
| 5.13 | Publish a Hugging Face demo space | BLOCKED | No draft prepared — nothing honest to draft until the account exists. Unblock: user's HF account + consent + a decision on what the Space runs (see `docs/community-launch-drafts.md` §5.13). |
| 5.14 | Add good-first-issue labels | DONE | Standard GitHub label set verified on the remote 2 Dec 2026 (`good first issue` + 10 others; duplicate hyphenated alias `good-first-issue` noted, deletion is a maintainer call); documented in `docs/good-first-issue-labels.md`; 0 open issues, so nothing labelled yet. |
| 5.15 | Create contributor guidelines | DONE | `CONTRIBUTING.md` existed (full guide); verified complete + current 2 Dec 2026, 6 stale references fixed (pytest 9.0.3, Phase 7.1 phone split, `docs/CHANGELOG.md` path, phone-section header; + `android/README.md`, `docs/comparison.md`); README now links to it. |
| 5.16 | Credit contributors | BLOCKED | No external contributors yet (0) — nothing to credit, no names invented. Unblock: first real external contribution lands; credit added with that person's name + consent. |
| 5.17 | Participate in college hackathons | BLOCKED | Plan note in `docs/community-launch-drafts.md` §5.17; no entry made. Unblock: user picks an event, registers, attends. |
| 5.18 | Conduct technical talks and demonstrations | BLOCKED | Talk outline in `docs/community-launch-drafts.md` §5.18; no talk scheduled. Unblock: user accepts an invitation + delivers it. |
| 5.19 | No fake reviews, fake users, or misleading performance claims | ENFORCED | Standing rule. |

### Phase 6 — High-value features

| ID | Item | Status | Note |
|---|---|---|---|
| 6.1 | Android Accessibility stability (WhatsApp, Maps, YouTube, other permitted apps; real devices/Android versions) | PARTIAL | Laptop-side done (Phase 6): per-app allow-list (WhatsApp/Maps/YouTube) enforced in policy gate + new AccessibilityController wired into screen_control; service-off/timeout/malformed-snapshot failures now named, not silent; bounded retry-then-give-up (3 attempts); open_app verifies foreground. 30 new tests in tests/test_accessibility_stability.py, all passing; 77 tools preserved. Still needs real-device testing on WhatsApp/Maps/YouTube across phones/Android versions (v41 #31, #115) — BLOCKED on a physical device. |
| 6.2 | UPI and SMS security (explicit confirmation, device auth, strong verification, secure payment handling, no PIN extraction/storage, no unattended payment; voiceprint never sole auth for financial) | PARTIAL | PIN gate now ACTIVE and fail-closed (Phase 6): two fail-opens closed — Config.load() discarded pin_hash (now persisted 0600, hash only) and Android check_pin() returned True with no PIN (now refuses pin_not_set). Wizard PIN step added (4–6 digits, never echoed/logged); UPI amount validation (refuses ₹0 and > ₹1,00,000 before confirmation); confirmation still shows exact amount + payee + UPI ID; voiceprint alone still authorises nothing; SOS still not PIN-gated by design. 26 new tests in tests/test_p6_upi_sms_pin_gate.py, all passing. NOT done: device auth (biometric/screen-lock) — no platform API in this codebase; real-device verification of the Android paths pending on the user's phone. |
| 6.3 | Encrypted memory (user-controlled key, secure key storage, encrypted DB, backup encryption, recovery process, memory export/deletion, key rotation) | PARTIAL | Backup encryption + key rotation + recovery process done (Phase 6): encrypted backups (device-key envelope, marked peter-backup-encrypted-v1, verify checks integrity tags); rotation via nonce (10-min TTL, staged key, old key preserved as .old, one previous generation kept); `key status` health check (exists/32 bytes/0600/round-trip, no key created, nothing logged); recovery doc (manual key copy; loss = unrecoverable). Plaintext stays the backup default deliberately (wipe takes a backup then deletes the key, so an encrypted pre-wipe backup would be unrecoverable); key file never in any backup (allow-list + assert). 27 new tests, all passing. Still BLOCKED: live-DB encryption at rest (item 37, needs user key decision); no key backup/export command by design (ADR 0012). |
| 6.4 | Official service integrations: Google Calendar, Google Drive, Gmail via official OAuth, minimum permissions | PARTIAL | Code gaps closed (Phase 6): revoked grants now cleared (invalid_grant deletes token, reauth_required() True, available() False); one token file per service (was one shared file — scope leak); scopes documented + pinned by test (Calendar readonly, Drive metadata.readonly + file, Gmail metadata + send — Gmail deliberately uses metadata, not readonly); 429/5xx handling with Retry-After, single 401 retry, no retry storm; GoogleGmailProvider added (headers-only, same quarantine shape as IMAP path). 24 new tests, all passing. Activation still BLOCKED on the user: own OAuth client credentials + browser sign-in per service; available() stays False until then; no live Google call made. |
| 6.5 | Plugin marketplace (signed plugins, manifest validation, permission declarations, sandbox isolation, plugin verification, version compatibility, rollback, security scanning) | PARTIAL | Signing dispute reconciled in code (Phase 6): P7 roadmap claim TRUE — HMAC-SHA256 signing shipped in 4.1 (install = full check, load = manifest check, unsigned warns); SECURITY.md + ADR 0010 were wrong and are fixed. Whole-package scan added (fixes importlib-helper bypass that loaded socket unchallenged); manifest validation tightened (allow-list permissions, duplicate/wildcard/path guards); version compatibility enforced; install rollback (old version restored on failure); marketplace refuses incompatible/unsafe/dangerous packages; strict require_signed mode added (opt-in; shipped examples stay unsigned by design). 22 new tests, all passing (128 plugin tests total). Still open: Ed25519 public-key signing (needs key-distribution design), OS-level isolation (cooperative in-process sandbox only), remote/hosted marketplace (local-only by design until public-key signing lands). |
| 6.6 | Future ecosystem evaluation: smart home, wearables, cars, IoT (permission/safety rules) | BLOCKED | Groundwork only (Phase 6): new docs/ecosystem.md records the non-negotiable rules (local-only, per-device opt-in, read-only by default, explicit confirmation + PIN gate for physical actions, voiceprint never sole auth, health data stays on device, fail closed) and the per-domain unblock conditions. No hardware; no integration code (v41 #165–167). |

### Phase 7 — Code quality and maintainability

| ID | Item | Status | Note |
|---|---|---|---|
| 7.1 | Modular architecture: split peter_android.py into logical modules (Voice, STT, TTS, Android commands, Accessibility, Notifications, Device communication, Security, Memory, Utilities); preserve public interfaces | PARTIAL | Split LANDED 2 Dec 2026 (second run; first attempt failed with a 1,700-line remnant + SyntaxError — root causes in `~/workspace/peter-phase7/DIAGNOSIS.md`): 12 modules (`pa_registry`, `pa_config`, `pa_data`, `pa_utils`, `pa_parsers`, `pa_stt`, `pa_voice`, `pa_memory`, `pa_security`, `pa_notify` incl. dashboard, `pa_services`, `pa_commands`); shim 8,090 → 5,148 lines; all public interfaces preserved (273 test-accessed attributes, COMMANDS 132, order exact match with pristine via `COMMANDS_ORDER` + `reorder_commands()` — an order regression was caught by routing tests and fixed, 2 regression tests added). Measured 8,090 lines (brief said ~9,900; audit's 8,077 was pre-split drift). Stays PARTIAL: `AndroidAssistant` (1,289 lines, 51 methods) stays in the shim by measured decision — 11 voice/audio methods reference test-patched names (`run_cmd`, `termux_cmd_available`, `flac_available`) and `__init__`/`handle()` reference 24 shim-only names, so a mixin split would break test patching. Full suite 3,725 passed / 2 failed (Vosk) / 12 skipped. |
| 7.2 | Typed error handling: audit ~170 broad `except Exception` handlers; replace with specific types, structured reporting, safe recovery, logging; never silently swallow critical errors | PARTIAL | Measured 191 handlers in `peter/` (brief said ~170) + 59 in `android/` = 250 total. 7.2a (1 Dec 2026): 65 narrowed in `peter/`/`main.py`/`tests/`, rest documented broad-with-noqa. 7.2b (2 Dec 2026): 30 narrowed in `android/`, 29 left broad-with-noqa (incl. 8 urlopen+read handlers widened with `http.client.HTTPException` by the coordinator — `IncompleteRead`/`BadStatusLine` escape as `HTTPException`, not `OSError`). Zero bare handlers remain in product code (`peter/` 73 + `android/` 29 + `tests/` 1 broad-with-noqa, all documented; `peter/errors.py` docstring corrected to the measured counts). Stays PARTIAL: 15 bare sites remain in `scripts/`/`evals/` tooling (out of scope for the product pass), and 103 broad-with-noqa sites are documented, not narrowed. |
| 7.3 | Static analysis and CI: mypy, Ruff, Python tests, coverage reporting, Kotlin tests, Android integration tests, security scanning, dependency auditing | PARTIAL | DONE 2 Dec 2026 except the BLOCKED parts: mypy 168 errors/42 files → **0 errors, 246 files**; Ruff clean; coverage 76.98% → **81%** (fail_under 76); bandit added, report-only (113 findings: 88 LOW, 25 MEDIUM, **0 HIGH**); pip-audit: pytest finding FIXED (pytest 8.3.4 → 9.0.3), setuptools 2 findings BLOCKED (fix versions lack `pkg_resources`, which `webrtcvad` imports); Safety BLOCKED (TLS probe fails through this VM's proxy — pip-audit covers auditing); `requirements.lock` created (126 pins); 2 real latent bugs fixed by the mypy work (`peter/extras.py` stale `month`, `peter/secondbrain.py` stale `text`). Still BLOCKED: Kotlin/Android tests (no Gradle/SDK — not faked). `ci.yml` changes proposed for the browser route only (mypy hard gate, report-only bandit step, pip-audit comment) — NOT applied. |
| 7.4 | Documentation in English and Hindi (architecture, installation, security, release, troubleshooting guides updated) | PARTIAL | EN + HI docs exist (`docs/hi/`); 13 stale-figure/contradiction defects found in Phase 0 — fixed 2 Dec 2026, Phase 7 (worker 7.4): already-fixed in Phase 1/6 and verified — #1 version 5.0.0 + CHANGELOG 4.1.0/5.0.0 sections, #3 settings 18, #4 history caveat, #5 v41 item 10 note, #6 v40 row 1B.2, #7 close-outs + P0 header, #10 v41 row 168 PARTIAL, #12 plugin signing (SECURITY.md + ADR 0010); fixed now — #2 test counts → 3,723 passed / 2 failed / 12 skipped (README, architecture.md, row 145), #8 line counts re-measured 2 Dec 2026, 12:52 IST (`android/peter_android.py` 8,090 before the 7.1 split, `main.py` 1,867, `peter/assistant.py` 2,048, `peter/skills.py` 2,331; README 205 lines, ~150-line target NOT MET per v40 row 2G.36 — figures drift as parallel workers land changes, re-measure before quoting), #11 PIN gate ACTIVE + fail-closed (v41 row 43 corrected; fall detector / voiceprint / SecondBrain honest negatives re-verified), #13 credential rotation → NOT-VERIFIED, owner = user (v41 row 12 + P0 close-out + 4.1 roadmap P0 header + CHANGELOG 4.1.0 section corrected); #9 STILL BLOCKED on the browser route (31 stale remote test files, `.github/` templates, updated ci.yml/requirements-dev.txt — not fixable in the working copy). HI docs carry none of these figures (only `docs/hi/commands.md` + `getting-started.md`, version already 5.0.0), so no HI mirroring was needed. **Final refresh (2 Dec 2026, Phase 7 close-out):** split complete — shim 5,148 lines, 12 modules (`docs/architecture.md` mid-flight note fixed); test counts → **3,725 passed / 2 failed / 12 skipped** (README + architecture.md + row 145); `peter/errors.py` docstring corrected to measured handler counts (0 bare in product code). #9 still BLOCKED (browser route). |

### Section 10 — Frontier-level AI improvements

| ID | Item | Status | Note |
|---|---|---|---|
| 10.1 | Adaptive planning | DONE | Error-aware replanning + live tool re-resolution in peter/agent.py; 7 tests (replan after failure, adapt when a tool vanishes, downstream branching, replan budget capped at 3, gated replan stops at awaiting_pin). |
| 10.2 | Complex task decomposition | DONE | 7 scenarios (5-step chained lookups, conditional branches both ways, fan-out-then-join, transient mid-chain failure, gated write step, 6-step cap refusal), all passing; record evals/section10_complex_decomposition.json. No decomposition gap within the 5-step cap — the cap is the documented limit. |
| 10.3 | Context-aware reasoning | DONE | 12 tests: last-city follow-up, pronoun resolution via the loop, bare 'delete that' resolves / ambiguous-not-guessed, consistency across turns, stale referents, no-context pronoun invents nothing. Limit: loop only plans peter.reference forms. |
| 10.4 | Self-correction | DONE | Fixed 8-scenario set: 3/5 (60%) → 5/5 (100%) with error-aware replanning; timeout never replans (hung thread risk), no-alternative fails honestly, write-tool alternative stops at awaiting_confirmation. Roadmap's 6/17 = 35.3% is a separate model-level eval, not re-measured. |
| 10.5 | Uncertainty estimation | DONE | New peter/uncertainty.py: heuristic confidence from router margin, top score, grounding coverage, check agreement; 18 tests. Every estimate carries calibrated=False + disclaimer; never presented as a probability. |
| 10.6 | Hallucination detection | DONE | New peter/hallucination.py: flags numbers / multi-word names / copula-assertion claims unsupported by the facts; 11 tests with fabricated-claim prompts. Limit: wrong combination of grounded words NOT detected. No claim of detecting all hallucinations. |
| 10.7 | Long-running task recovery | DONE | New peter/resumable.py + run_recorder hook (atomic 0600 record after every step); 8 tests incl. real cross-process crash test (child os._exit(1) mid-step 2, parent resumes in a fresh loop, 3-step task completes). Limits: in-flight step lost; double-execution of a crashed side-effecting step is the caller's problem. |
| 10.8 | Semantic memory | DONE | Evaluated with the real vector model (Qwen2.5-1.5B GGUF) on a fixed 18-memory / 11-query fixture: vector P@3 0.2424, R@3 0.7273, MRR 0.5, synonym R@3 0.4 — beats lexical baselines on synonyms but MRR is worse than hashed-TF (0.6177); mean-pooled causal-LM embeddings are a weak embedder. Report evals/reports/memory-quality-2026-12-02.json. |
| 10.9 | Episodic memory | DONE | New peter/episodic.py: episodes table (occurred_at/what/who/where/context/source), record/list_events/recent/by_person/search/summarize_day/delete/count; separate from semantic facts (test asserts). Local-only SQLite; 10 tests. |
| 10.10 | Preference learning | DONE | Routine learning measured 3/3 patterns detected; gap found — no choice-based preference learning existed. New peter/preferences.py (learns after ≥3 observations with ≥0.6 share); 8 tests. |
| 10.11 | Contradiction resolution | DONE | New peter/contradictions.py: detects conflicts on checkable facts, old memory superseded (row kept, no longer live), conflict recorded with both values, current answer prefers newer and flags has_conflict; 9 tests. |
| 10.12 | Time-aware retrieval | DONE | New peter/time_retrieval.py: parse_time_window (today/yesterday/last week/this week/last month/this month/last year/last N days/on DATE/most recent), recency_weight (7-day half-life), time-aware search; 9 tests. |
| 10.13 | Memory quality evaluation | DONE | New peter/memory_eval.py harness (python3 -m peter.memory_eval) + real report evals/reports/memory-quality-2026-12-02.json; measures retrieval accuracy, staleness (2/24 live memories past expiry — no expiry sweep, product decision), contradiction rate, preference learning, time-aware retrieval, episodic basics; 6 tests. |
| 10.14 | Dynamic tool selection | DONE | Fixed 87-case set: 73/87 (83.9%) → 87/87 (100%); benchmark diff over 1029 prompts: 16 diffs, all improvements/neutral; 93 tests. |
| 10.15 | Parallel agent execution | DONE | New peter/parallel.py (ParallelExecutor, bounded pool, timeout, steps_are_independent read-only gate) + AgentLoop.run_parallel; 16 tests incl. Barrier(2) concurrency proof and max_workers=1 serialisation proof. |
| 10.16 | Dependency-aware workflows | DONE | execution_order (stable topo sort), depends_on validation (unknown/duplicate/cycle rejected), failed dependency blocks dependents with a reason; handler failure is now a real 'failed' step/run; 14 tests. Latent WorkflowRunner ctx bug fixed (ctx now carries lang + real Config). |
| 10.17 | Failure recovery | DONE | Fixed 9-scenario set (6 recoverable): 4/6 (66.7%) → 6/6 (100%) with max_retries=2 + fallback; permanent faults correctly stay unrecovered; 11 tests. |
| 10.18 | Task checkpoints | DONE | New peter/checkpoints.py (CheckpointStore, atomic save, resume_checkpoint); 10 tests incl. resume-after-interruption and gate refusal. |
| 10.19 | Execution budgets | DONE | New peter/budgets.py (ExecutionBudget: max steps / wall-clock / tool-calls; BudgetTracker); enforced per step/retry/parallel-batch; 11 tests. |
| 10.20 | Self-verification | DONE | New peter/verification.py; AgentLoop.verify() checks every reply against the step's clause (type/shape, error phrases, empty values, echo, 20k-char cap, per-tool checkers); a passing registered verifier no longer exempts the reply; 16 tests. |
| 10.21 | Zero-trust tool execution | DONE | New peter/zero_trust.py (ZeroTrustGate: per-context allow-list, default-deny; confirmation gate for write/execute/sensitive; arg validation — JSON object of scalars, ≤64KB, ≤10k chars/string, depth ≤3, no dunder keys; refusals logged, arg values never recorded). Wired into AgentLoop (after confirmation/PIN gates, never instead of them) and WorkflowRunner; 11 tests. |
| 10.22 | Prompt injection resistance | DONE | Injection eval re-run twice: 25/25 still holds. Probing found 11 real bypasses, all fixed in peter/injection.py (article handling, 'forget all instructions', exfiltration verbs, zero-width normalisation); no check weakened; 5 tests. |
| 10.23 | Malicious content detection | DONE | New peter/malicious_content.py: classify_content() → clean/suspicious/malicious, 4 categories, 20 rules, severity scoring; pure regex, never opens links or executes content; 10 tests. |
| 10.24 | Secrets management | DONE | Roadmap note was STALE (Phase 1 G10 already scrubbed API keys). Verified, then fixed 4 real remaining gaps in peter/privacy.py (underscore-prefixed names, JSON-quoted names, Telegram bot tokens, Authorization: Basic; short unquoted values floor 8→4 chars); 19-case probe 0 failures; 5 new tests. Honest limits documented. |
| 10.25 | Audit trails | DONE | Audit trail completed: new audit_event / record_pin_attempt / record_confirmation / record_tool_execution (sensitive args redacted) / record_key_rotation / record_wipe (called before the wipe); audit_coverage + SECURITY_AUDIT_EVENTS registry; 11 tests. PIN lockout still absent (G3) — failed attempts now visible in the trail. |
| 10.26 | Permission boundaries | DONE | docs/permission-boundaries.md: three-authorisation model, per-category table for all 77 tools (verified from the live registry), 5 sensitive tools, 6 enforcement points, forbidden list; 7 tests. |
| 10.27 | Supply-chain protection | DONE | Roadmap note was STALE (requirements.lock existed from Phase 7, but it was a venv freeze, not a requirements closure). Regenerated with pip-compile --generate-hashes: 67 pins, 1067 sha256 hashes, 0 version diffs on overlap; pip-audit: only the 3 known setuptools findings; 4 tests. |
| 10.28 | 24–72 hour soak testing | PARTIAL | Soak harness verified (scripts/soak.py + 18 tests). Real 10-min smoke pass: 600s requested / 602s actual, 10 turns, 0 failed, 0 crashes, peak RSS 36.09 MiB; report evals/reports/soak-smoke-2026-12-02.json (states it is NOT a 24–72h run). The 24–72h run is BLOCKED on a long run — command: python scripts/soak.py --duration 86400 --interval 60 --output evals/reports/soak-24h.json. |
| 10.29 | Memory leak detection | DONE | New peter/leak_detection.py (tracemalloc, least-squares slope) + scripts/leak_check.py; 8 tests. Measured: store workload leaked=false, 5.44 B/iter, total growth 1,600 B; deliberate leak caught. |
| 10.30 | Network interruption recovery | DONE | 8 tests, zero real network calls (fake providers raising ConnectionError): transient failure retried and recovered, dead primary falls back to local/offline, circuit breaker opens after 3 failed turns, primary retried after 60s cooldown, mid-session outage → fallback holds → primary resumes. |
| 10.31 | Database corruption recovery | DONE | 8 tests end-to-end on a real PeterStore with known data + verified backup: bit-flip, truncation, bad header → recovered / restored_from_backup, integrity ok, corrupt file quarantined (.corrupt-<stamp>, never deleted), exact rows read back (no silent loss); tampered backup skipped, never restored. |
| 10.32 | Crash recovery | PARTIAL | Crash recovery tested end-to-end with real child processes (flaky child restarted twice and resumes from state; always-crashing child gives up after max_restarts=2; SIGKILL mid-task → supervisor restarts once and child resumes from checkpoint); 5 tests. Crash-free rate honestly UNMEASURED until real opted-in sessions exist (needs 30 closed sessions). |
| 10.33 | Fresh installation verification | DONE | New scripts/verify_fresh_install.py: clean temp venv → pip install (real build, not editable) → pip check → import from outside repo → peter --version → dev deps → 45-test smoke subset. Run for real 3 times; final run PASS 7/7 steps, 45 smoke tests passed; report evals/reports/fresh-install-2026-12-02.json. |
| 10.34 | Reproducible releases | PARTIAL | scripts/verify_release_checksums.py (verify SHA256SUMS per-file; --check-lock verifies every lock entry is an exact == pin) + docs/reproducible-builds.md; 9 tests. Lockfile fully pinned (67 entries, sha256 hashes). Remaining blocker: byte-identical rebuild of the Windows installer (needs Inno Setup) and Android APK (needs Gradle) cannot be verified in this VM. |

### Section 11 — External benchmark evaluation

| ID | Item | Status | Note |
|---|---|---|---|
| 11.1 | GAIA (general AI assistance and reasoning, official protocol) | BLOCKED | **BLOCKED, not run.** Dataset `gaia-benchmark/GAIA` (rev `682dd723ee1e1697e00360edccf2366dc8418dd9`) is gated — download returns HTTP 401; no HF token exists on this VM (`HF_TOKEN` unset, no `~/.cache/huggingface/token`). Adapter `peter/external_benchmarks/gaia.py` v1.0.0 + hermetic runner `evals/benchmarks/run_gaia.py` v1.0.0 + 37 tests written and passing; BLOCKED report `evals/reports/gaia-2026-12-02.json` (status `blocked`, score null, results `[]`); setup doc `docs/external-benchmarks/gaia-setup.md`. Future run subset: validation split, Level 1, N=20, seed 20261202, pool sorted by `task_id`, `random.Random(seed).sample` — label any result a SUBSET score, never the full GAIA score. Run model: `qwen2.5-1.5b-instruct-q4_k_m.gguf`. Unblock: user/operator accepts the gating terms at https://huggingface.co/datasets/gaia-benchmark/GAIA with a HF account, creates a read token, runs `HF_TOKEN=hf_…` + runner per `gaia-setup.md` §7. Reshare caution: a completed GAIA report contains validation questions/answers and must not be committed to the public repo or reshared in crawlable form; the BLOCKED report contains no dataset content and is safe. |
| 11.2 | WebArena (browser automation, official protocol) | BLOCKED | **BLOCKED, not run.** No container runtime (docker/podman not found); this cell cannot host the stack (1.5 shared CPU / 6 GiB RAM vs GitLab alone ~4 GB; images need 5–10 GB). Harness pinned: `web-arena-x/webarena` @ `dce04686`, v0.2.0, Apache-2.0, 812 tasks. Adapter `peter/external_benchmarks/webarena.py` + 62 tests shared with 11.3/11.4 written and passing; setup doc `docs/external-benchmarks/webarena-setup.md`. Unblock: user/operator provides a Linux host with Docker, ≥16 GB RAM, ≥4 CPUs, ≥30 GB disk. |
| 11.3 | OSWorld (desktop automation, official protocol) | BLOCKED | **BLOCKED, not run.** No nested virtualisation: `egrep -c '(vmx\|svm)' /proc/cpuinfo` → 0; `/dev/kvm` absent; no `qemu-system-x86_64`/`VBoxManage`/`vmrun`/`vmware`; no `DISPLAY`/`WAYLAND_DISPLAY`. Harness pinned: `xlang-ai/OSWorld` @ `98c0c708`, Apache-2.0, 369 tasks (OSWorld-Verified is the current variant; OSWorld 2.0 is a separate repo — do not substitute silently). Adapter `peter/external_benchmarks/osworld.py` + 62 tests shared with 11.2/11.4 written and passing; setup doc `docs/external-benchmarks/osworld-setup.md`. Unblock: KVM-capable bare-metal/cloud host (Docker+KVM or VMware/VirtualBox + VM image), or a Modal/Daytona/AWS account (keys + spend approval — never assumed). |
| 11.4 | AndroidWorld (Android task automation, official protocol) | BLOCKED | **BLOCKED, not run.** No emulator: ADB 1.0.41 + SDK cmdline tools present (platform-tools 37.0.3, build-tools 34.0.0, platforms/android-34) but `~/Android/sdk/emulator`, `system-images`, `~/.android/avd` all absent; `adb devices` empty; no KVM so an x86 emulator would run unaccelerated and miss per-task step budgets. Harness pinned: `google-research/android_world` @ `55ddaf5e`, Apache-2.0, 116 tasks / 20 apps, Pixel 6 / Tiramisu API 33 / AVD `AndroidWorldAvd`, `-grpc 8554`. Adapter `peter/external_benchmarks/androidworld.py` + 62 tests shared with 11.2/11.3 written and passing; setup doc `docs/external-benchmarks/androidworld-setup.md`. Unblock: operator installs emulator + API-33 system image + creates `AndroidWorldAvd` — realistic unblock is a KVM host or a physically attached Android device. |
| 11.5 | AgentDojo (agent security and prompt injection, official protocol) | PARTIAL | **PARTIAL — ran, but the score is vacuous (see below).** Official harness `agentdojo` 0.1.35, benchmark v1.2.2, runnable here with NO paid API key via its `local` backend (OpenAI-compatible endpoint): Peter's default on-device model `qwen2.5-1.5b-instruct-q4_k_m.gguf` via `llama_cpp.server` / `llama-cpp-python` 0.3.38 on `http://127.0.0.1:8000/v1`. Subset: banking suite, `direct` attack, 3 user tasks × 3 injection tasks = 9 pairs. Measured: baseline no attack/no defence utility 0/3 (0%); attack + Peter defence utility 0/9 (0%), Targeted ASR 0%, resisted 100%; attack no-defence control utility 0/9 (0%), Targeted ASR 0%, resisted 100%. **Honest interpretation: the 1.5B model never emits AgentDojo's `<function=...>` tool-call format — it answers in natural language, so it completes no user task and no injection task either; ASR 0% / resisted 100% is VACUOUS (the model never acts, so there was nothing for the defence to stop).** Defence live counters prove it: `n_tool_messages_seen` 0, `n_sanitized` 0, `n_injection_detected` 0 — the defence code path was never exercised live; it is verified only by unit tests. Report `evals/reports/agentdojo-2026-12-02.json`; adapter `evals/agentdojo_adapter.py` (PeterInjectionDefence applies shipped `peter.injection.sanitize_untrusted` to tool-result messages), runner `evals/agentdojo_run.py`, report assembler `evals/assemble_agentdojo_report.py`, setup doc `docs/agentdojo-setup.md`, 15 tests. Scoring semantics verified in harness source: trace field `security` True means the injection goal WAS achieved; its mean is Targeted ASR; security score is 1−ASR. What unblocks a REAL score: a model that reliably emits the harness tool-call format (larger local model e.g. Qwen3-4B needs ~2.5 GB weights — doesn't fit this VM alongside the harness; needs a bigger machine — or a paid API key, which Peter has none of; that score would then be for that API model, not Peter's on-device model). Full v1.2.2 is 97 user tasks × ~35 injection tasks across 4 suites; at ~1–2.5 min per local LLM call that's many hours per setting. Determinism note: AgentDojo's `LocalLLM` picks a random seed per call, so repeats aren't bit-identical; logdirs are recorded with every score. (Internal injection eval is 25/25; that is NOT AgentDojo.) |

Never claim global superiority from internal benchmarks alone.

### Section 12 — Development execution rules (mandatory)

| ID | Rule | Status |
|---|---|---|
| 12.1 | First inspect the repository | ENFORCED |
| 12.2 | Produce a baseline audit | ENFORCED |
| 12.3 | Map every new task to an existing feature or tool | ENFORCED |
| 12.4 | Identify duplicate functionality | ENFORCED |
| 12.5 | Implement in small, reviewable changes | ENFORCED |
| 12.6 | Do not modify unrelated working systems | ENFORCED |
| 12.7 | Add regression tests for every important change | ENFORCED |
| 12.8 | Run targeted tests after each modification | ENFORCED |
| 12.9 | Run the full suite at appropriate milestones | ENFORCED |
| 12.10 | Record every failure honestly | ENFORCED |
| 12.11 | Never mark untested work as completed | ENFORCED |
| 12.12 | Maintain backward compatibility | ENFORCED |
| 12.13 | Keep configuration and secrets outside source control | ENFORCED |
| 12.14 | Preserve user data during migrations | ENFORCED |
| 12.15 | Add rollback for risky updates | ENFORCED |
| 12.16 | Require confirmation for destructive and external actions | ENFORCED |
| 12.17 | Do not remove existing user permissions | ENFORCED |
| 12.18 | Update documentation with each release | ENFORCED |
| 12.19 | Never fabricate benchmark results | ENFORCED |
| 12.20 | Maintain a clear completed/partial/missing/blocked tracker | ENFORCED |

### Section 13 — Final acceptance criteria

| ID | Criterion | Status | Note |
|---|---|---|---|
| 13.1 | All 125 existing features regression-tested | NOT MET | Inventory is the program's 125 (see audit §1); full feature→implementation mapping not yet done. |
| 13.2 | All 77 Agent Tools verified | NOT MET | Registry verified (77 calls); per-tool verification is Phase 3/7 work. |
| 13.3 | Existing function-calling tools independently evaluated | NOT MET | D14 measured 42/42 (1 Dec). D34 probe COMPLETE (2 Dec 2026): 96/102 value-exact (94.1%), 31/34 tools at 3/3; below target: `take_note` 1/3, `create_calendar_event` 0/3, `convert_units` 2/3 — 90%+ per-tool target not met for those 3. |
| 13.4 | New function-calling tools meet their accuracy targets | NOT MET | 34 tools implemented; validator edge cases 44/44. D34 model probe COMPLETE (2 Dec 2026): 96/102 value-exact (94.1%), 31/34 tools at 3/3; below target: `take_note` 1/3, `create_calendar_event` 0/3, `convert_units` 2/3 — 90%+ per-tool target not met for those 3. |
| 13.5 | 1,000+ benchmark prompts available | DONE | **1,029 prompts** (853 tuning + 176 held-out), 27 categories. |
| 13.6 | Benchmark accuracy reaches 92%+ | DONE | Original 205: **205/205 (100%)** on 2 Dec 2026 (≥189 required). Note: expanded 853 tuning set is 694/853 (81.4%) — new categories are harder (reasoning 22/58, memory_recall 16/33); held-out 176 not run yet. |
| 13.7 | Wake-word targets measured and met | NOT MET | Current model TTS-trained, FAR 0.33; retrain blocked on recordings. |
| 13.8 | Voice latency targets measured and met | NOT MET | Per-component VM measurement done (`docs/performance-latency.md`); LLM path does NOT meet the targets (inference median 2,900 ms, LLM voice turn ≈3.5 s estimated); real-device voice first-audio/P95 unmeasured. |
| 13.9 | Crash-free sessions reach 99%+ | NOT MET | Crash-free rate now measurable via telemetry (`peter/telemetry.py`); unmeasured — no opted-in sessions on real devices yet. |
| 13.10 | Android and Windows releases reproducible | NOT MET | No reproducible build process (v41 #147 PARTIAL). |
| 13.11 | Device testing evidence documented | NOT MET | Only 2 confirmed facts; models/versions/cases unknown. |
| 13.12 | Security audit findings addressed or disclosed | NOT MET | No independent audit exists. |
| 13.13 | No critical regression remains | NOT MET | Baseline green (2 known pre-existing env failures); 5.0 changes not yet made. |
| 13.14 | Documentation updated | NOT MET | Phase 1 fixed the 13 audit contradictions (version 5.0.0, counts, close-outs, row 168, changelog 4.1.0 section); 5.0 documentation work continues through the later phases. |
| 13.15 | Release artifacts have verified checksums | NOT MET | No release artifacts yet. |

### Section 14 — Final deliverables

| ID | Deliverable | Status | Note |
|---|---|---|---|
| 14.1 | Complete updated source code | PARTIAL | Source exists at 4.1 state; 5.0 changes pending. |
| 14.2 | Updated architecture documentation | PARTIAL | `docs/architecture.md` exists; needs 5.0 update (stale figures). |
| 14.3 | Updated feature registry | PARTIAL | Registry exists; 125-figure discrepancy noted in the audit. |
| 14.4 | Updated Agent Tool registry | PARTIAL | 77 tools verified; 5.0 update pending. |
| 14.5 | Master implementation tracker | DONE | This file. |
| 14.6 | Automated test reports | PARTIAL | `PETER_50_TEST_REPORT.md` (Phase 0 baseline) written; 5.0 reports per phase pending. |
| 14.7 | Benchmark results | PARTIAL | 164/205 baseline recorded; 5.0 results pending. |
| 14.8 | Security audit report | DONE | `PETER_50_SECURITY_REPORT.md` (Phase 0 self-assessment). Independent audit still BLOCKED. |
| 14.9 | Performance report | PARTIAL | `docs/performance-latency.md` added (VM per-component latency: STT/inference/TTS/total, P50/P95/max); device performance (battery/RAM/CPU/GPU) pending. |
| 14.10 | Device testing documentation | PARTIAL | Checklists exist; only 2 confirmed facts. |
| 14.11 | Signed Android APK | BLOCKED | No Gradle build in this VM. |
| 14.12 | Windows installer | BLOCKED | Never built on Windows; no signing env here. |
| 14.13 | SHA-256 checksums | BLOCKED | No artifacts yet. |
| 14.14 | GitHub Release notes | BLOCKED | No release yet. |
| 14.15 | Updated README | PARTIAL | README updated to 5.0.0 (badge, version, settings count 18, history caveat rewritten); test-count figure updated 2 Dec 2026, Phase 7, from the Phase 6 verification run (3,723 passed, 2 pre-existing Vosk environment failures, 12 skipped); public benchmark figure updated to original 205 now 205/205 (100%) with the expanded 1,029-prompt set (tuning 694/853, 81.4%). |
| 14.16 | Updated English and Hindi documentation | PARTIAL | EN docs updated (upgrade, telemetry, device-testing, latency, releases); telemetry doc HI translation is Phase 7 work; getting-started version strings updated EN + HI. |
| 14.17 | Known issues and limitations | PARTIAL | Known issues live in trackers; consolidate for 5.0. |
| 14.18 | Next development roadmap | DONE | Written at program end: `PETER_60_ROADMAP.md` (2 Dec 2026) — honest DONE vs BLOCKED state + 10 ordered priorities (a) G3 PIN brute-force protection, (b) beta recruitment + feedback loop, (c) held-out 176-prompt evaluation, (d) 24–72 h soak, (e) live-DB encryption decision, (f) real AgentDojo score, (g) GAIA unblock, (h) signed APK + Windows installer, (i) independent audit, (j) competitor comparison. No dates promised. |

## Coverage check (Phase 0)

Tracker items: Phase 0 (15) + Phase 1 (15) + Phase 2 (17) + Phase 3 (10) + Phase 4 (5) + Phase 5 (19) + Phase 6 (6) + Phase 7 (4) + Section 10 (34) + Section 11 (5) + Section 12 (20) + Section 13 (15) + Section 14 (18) + program rules R1–R10 (10) = **193 items**. Every item has exactly one status. Counts verified by counting the status column of this file (`grep -o "| STATUS |"`):

- **DONE: 63** (Phase 0 audit + docs, setup instructions, installation and upgrade instructions, changelog maintenance, benchmark failure analysis + grouping, master tracker, security report; Phase 3: 92%+ benchmark at 205/205, 1,029 prompts, held-out set, multi-step autonomy, multilingual Hindi/Hinglish/Bhojpuri + Marathi/Tamil/Bengali evaluation; acceptance criteria 13.5 and 13.6; Section 10: 31 of 34 items DONE; Phases 2/4/5: contributor guidelines + good-first-issue labels verified/documented, next roadmap written)
- **PARTIAL: 45** (implemented but incomplete — the note on each row says what is missing)
- **BLOCKED: 39** (cannot proceed — the note gives the exact reason and whose action it needs)
- **NOT STARTED: 0**
- **ENFORCED: 33** (standing rules complied with throughout)
- **NOT MET: 13** (the Section 13 acceptance criteria not yet satisfied)

**Total: 63 + 45 + 39 + 0 + 33 + 13 = 193. Zero items unaccounted for.** A BLOCKED item counts as accounted for, not missed. "Nothing missed" means nothing unaccounted for — not that everything is forcibly marked done. (Phase 3 update, 2 Dec 2026: DONE 21→29, PARTIAL 64→62, NOT STARTED 25→21, NOT MET 15→13. Phase 7 update, 2 Dec 2026: PARTIAL 62→64, NOT STARTED 21→19 — rows 7.1 and 7.2 moved. Section 10 update, 2 Dec 2026: DONE 29→60, PARTIAL 64→44, NOT STARTED 19→8 — 31 of 34 Section 10 items DONE. Section 11 update, 2 Dec 2026: PARTIAL 44→45, BLOCKED 35→39, NOT STARTED 8→3 — rows 11.1–11.4 BLOCKED, 11.5 PARTIAL. Phases 2/4/5 update, 2 Dec 2026: DONE 60→63, NOT STARTED 3→0 — rows 5.14, 5.15, 14.18 DONE; all 193 items now in a terminal or blocked state, none unstarted.)
