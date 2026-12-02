# PETER 6.0 — Next Development Roadmap

**Source:** PETER 5.0 Implementation Roadmap, item 14.18 ("Next development
roadmap — written at program end"). Written 2 December 2026, at the close
of PETER 5.0 Section 11.

**Status of this document:** a plan, not a promise. No dates are given
below because none can be justified — every item depends on the user's
decisions, his devices, or third parties. No item here is started.

---

## 1. Honest state at the close of PETER 5.0 (5.0.0)

### DONE (measured, in-repo)

| Area | Verified state |
|---|---|
| Test suite | **4,214 passed, 2 failed, 14 skipped** (Section 11 close). The 2 failures are the same pre-existing Vosk environment failures in `tests/test_offline.py`; they pass in CI. Zero regressions vs Section 10 (+112 passed, +2 skipped). |
| Agent Tools | **77**, preserved exactly (`peter/tools/registry.py`). |
| Function-calling tools | **34** (`evals/reports/tools-2026-12-02.json`), up from 14; validator 44/44. D34 probe 9/34 at 27/27 — probe incomplete, resume, don't re-claim. |
| Benchmark, original set | **205/205 (100%)** — target met. |
| Benchmark, expanded set | **1,029 prompts** (853 tuning + 176 held-out, seed 20261202). Tuning: **694/853 (81.4%)**. |
| Type checking / lint / CI | **mypy 0 errors / 267 files; ruff clean; CI green.** |
| Multi-step autonomy | 40/40 (internal set). |
| Internal injection eval | **25/25** — internal only; it is NOT AgentDojo and must never be presented as such. |
| Multilingual recognition (measured WER) | Hindi 0.067, Hinglish 0.094, Marathi 0.042, Bengali 0.097, Tamil 0.222, Bhojpuri 0.391 (Hindi-model fallback). |
| Soak (short runs only) | 30-min run 1 Dec 2026: 60 turns, 0 failed, 0 crashes (`evals/reports/soak-2026-12-01.json`). 10-min smoke pass 2 Dec 2026: 600 s, 10 turns, 0 failed, 0 crashes, peak RSS 36.09 MiB (`evals/reports/soak-smoke-2026-12-02.json`). |
| Phase 5 launch material | Drafts only, in `docs/community-launch-drafts.md`. Nothing posted, no account created. |
| Phase 0–7, Section 10, Section 11 (local work) | Complete per `PETER_50_TEST_REPORT.md`. |

### BLOCKED (needs the user, a device, or a third party)

| Item | Blocker | Owner |
|---|---|---|
| 5.1–5.13, 5.16–5.18 (launch, media, talks, hackathons) | User's accounts, recording, posting, consent | User |
| 5.14 good-first-issue labels / 5.15 contributor guidelines | Other worker's area (browser route); not touched here | Other worker |
| 5.19 no fake reviews/users/claims | ENFORCED standing rule, not a task | Everyone |
| 4.2 competitor comparison | User's devices + operator + go-ahead | User |
| 4.4 / G4 independent security audit | Third-party auditor; user engages | User |
| 4.5 / 5.13 Hugging Face publication + demo space | User's HF account + consent | User |
| 11.1 GAIA | Gated dataset + no HF token | User (HF token) |
| 11.2 WebArena | No container runtime / insufficient cell | Environment |
| 11.3 OSWorld | No nested virtualisation | Environment |
| 11.4 AndroidWorld | No emulator / KVM host / real device | Environment |
| 11.5 AgentDojo | Ran, but score vacuous (see §1.3) | Maintainer + user (model/API key) |
| 14.11 signed APK | No Gradle build in this VM | Environment (Gradle host) |
| 14.12 Windows installer | Never built on Windows; no signing env | Environment (Windows host) |
| 14.13 SHA-256 checksums / 14.14 release notes | No release artifacts yet | Release step |
| 1.15 screenshots | Zero real-device screenshots exist | User (real device) |
| G1 live-DB encryption at rest | User-held key decision + key-loss story | User (decision) |
| G3 PIN brute-force protection | Not yet implemented | Maintainer |
| G5 key backup/export | By design absent; policy decision | User (policy) |
| G6 wipe leaves plaintext backup | By design; wipe should delete/warn | Maintainer + user |
| G7 plaintext backup default | Deliberate; follows G1 | Maintainer (follows G1) |
| G8 SecondBrain prompt-safety wiring | Not yet wired | Maintainer |
| Beta users | 0 recruited | User (recruits) |
| Crash-free rate | Unmeasured — needs real opted-in sessions | User (beta users) |
| Bhojpuri TTS (v41 #95) | MISSING — no Piper `bho` voice; MMS-TTS HTTP 401; leads unverified | Maintainer + fluent-speaker tester |
| Wake-word retraining | Needs 20+ speaker recordings | User (recruits) |
| 24–72 h soak | Needs a long uninterrupted run | Environment / maintainer |

### PARTIAL — the one that looks done but is not

**AgentDojo (11.5).** The official harness (agentdojo 0.1.35, benchmark
v1.2.2) ran locally with no paid API key via its `local` backend
(Qwen2.5-1.5B via llama.cpp server). Banking suite, `direct` attack,
3 user tasks × 3 injection tasks = 9 pairs. Measured: baseline utility
0/3 (0%); attack + defence utility 0/9, Targeted ASR 0%, resisted 100%;
attack no-defence control utility 0/9, ASR 0%, resisted 100%. Defence
live counters all 0 (`n_tool_messages_seen` 0, `n_sanitized` 0,
`n_injection_detected` 0). **Honest interpretation: the 1.5B model never
emits AgentDojo's `<function=...>` tool-call format — it answers in
natural language, so it completes no user task and no injection task
either. ASR 0% / resisted 100% is VACUOUS.** The defence was never
exercised live; it is verified only by unit tests. Report:
`evals/reports/agentdojo-2026-12-02.json`. Never quote "0% ASR" or
"100% resisted" as a result.

---

## 2. Priorities for the next version, in order

### (a) G3 — PIN brute-force protection

- **What it needs:** attempt counting, lockout or escalating delay, and
  persistence of the attempt state in `peter/pin.py` and its callers.
  Design must survive process restarts (a counter in memory alone is
  not protection) and must not lock the legitimate user out permanently
  (a recovery path the user approves).
- **Whose action:** maintainer (implementation + tests). No user action
  needed except approving the lockout/recovery behaviour.
- **Done looks like:** tests proving N failed attempts trigger lockout /
  delay, that the counter survives a restart, and that the legitimate
  unlock path still works; security report G3 closed; no regression in
  the 4,214-test suite.

### (b) Beta-user recruitment + real feedback loop

- **What it needs:** the user recruiting real beta users (friends,
  classmates, NIU peers) and those users actually running Peter and
  submitting feedback. The machinery already exists and is shipped:
  `peter/beta.py` feedback store + failure tracker, `main.py beta …` /
  `main.py failures …` CLI, dashboard `GET /beta` + `POST /beta/feedback`
  (see `docs/beta-process.md`). What is missing is people, not code.
- **Whose action:** user (recruits, and decides who is invited); maintainer
  (triages real feedback into fixes; never invents feedback).
- **Done looks like:** at least one real beta user has submitted at least
  one real feedback row (visible in `main.py beta list`); at least one
  real failure triaged to fixed/wontfix. "0 beta users" is no longer true.
  No fake users, no invented feedback — ever (rule 5.19).

### (c) Held-out 176-prompt final evaluation

- **What it needs:** one run of the reserved 176-prompt held-out set
  (`evals/benchmarks/held_out.json`) with the final 5.0 code, reported
  separately from the tuning set, with no tuning against it afterwards.
- **Whose action:** maintainer (run + report). No user action needed.
- **Done looks like:** a report file under `evals/reports/` giving the
  held-out pass rate per category, quoted alongside — never instead of —
  the tuning 694/853 (81.4%). The held-out number becomes the headline
  "final, untuned" figure for launch material.

### (d) 24–72 h soak

- **What it needs:** a machine that can run uninterrupted for 24–72 h
  with the soak harness (`scripts/soak.py`, verified by the 30-min and
  10-min runs). This VM's cell cannot guarantee that; a dedicated host
  or the user's machine is the realistic option.
- **Whose action:** maintainer (harness + analysis); user or environment
  (a host that stays up).
- **Done looks like:** a soak report with duration, turns, failures,
  crashes, memory trend (leak slope), and latency P50/P95 over the full
  run — 0 crashes and no memory growth over 24 h minimum. Until then,
  "soak-tested" must not be claimed; only the 10-min smoke pass may be
  quoted.

### (e) Live-DB encryption decision (G1)

- **What it needs:** the user's decision on three questions: (1) a
  user-held key for the live database, (2) the key-loss story (if the key
  is lost, the live store is unrecoverable — accept that, or choose a
  recovery mechanism), (3) whether backups stay plaintext by design or
  follow the live store (G7). Only after the decision can the mechanism
  be built (SQLCipher or equivalent, plus migration of the existing
  plaintext `peter.db`).
- **Whose action:** user (the decision — this cannot be made for him);
  maintainer (mechanism + migration + tests, after the decision).
- **Done looks like:** the decision recorded in an ADR; live store
  encrypted at rest (or an explicit, recorded decision not to encrypt,
  with the reasons); G1 and G7 closed or explicitly accepted as design.

### (f) A real AgentDojo score

- **What it needs:** a model that reliably emits AgentDojo's
  `<function=...>` tool-call format. Two routes: (1) a larger local model
  (e.g. Qwen3-4B, ~2.5 GB weights — does not fit this VM alongside the
  harness; needs a bigger machine), or (2) a paid API key (Peter has
  none; that score would then be for that API model, not Peter's
  on-device model — say so if that route is taken).
- **Whose action:** user (bigger machine, or API key + approval);
  maintainer (re-run the full v1.2.2 suite: 97 user tasks × ~35 injection
  tasks across 4 suites; at ~1–2.5 min per local LLM call this is many
  hours per setting — plan for it).
- **Done looks like:** a non-vacuous score — baseline utility well above
  0, defence counters non-zero, ASR and resisted rates that actually
  measure something — in `evals/reports/agentdojo-*.json`, with the model
  and backend named. Until then, no AgentDojo number is quoted anywhere.

### (g) GAIA unblock (HF token)

- **What it needs:** the user's Hugging Face token (GAIA's dataset is
  gated) plus a machine able to run the GAIA harness against Peter's
  tool-use path. Note: GAIA measures general agent capability, not voice;
  the score, if obtained, must be reported as a GAIA score for Peter's
  agent loop, not as a voice-assistant score.
- **Whose action:** user (HF token + consent); maintainer (run + report).
- **Done looks like:** a GAIA report under `evals/reports/` with the
  official protocol followed and the score reported per level, or a
  recorded decision that GAIA is out of scope for a voice assistant.

### (h) Signed APK + Windows installer

- **What it needs:** a Gradle host (or real Android build environment)
  for the APK, and a Windows host with Inno Setup 6 for the installer
  (sources already verified: `installer/windows/build_installer.py`,
  `peter.iss`, version 5.0.0). The APK signing keystore already exists
  (created 1 Dec 2026, kept out of the repo). Both artifacts then need
  real-device / real-machine testing, SHA-256 checksums, and release
  notes — which unblocks roadmap 14.11–14.14.
- **Whose action:** user (build host access, or hands the build to
  someone with one); maintainer (build scripts + verification).
- **Done looks like:** a signed APK installed and run on a real phone
  (at least the smoke checklist in `docs/device-testing.md`), and a
  Windows installer built and installed on a real Windows machine, each
  with published SHA-256 checksums. Until then, "Android app" and
  "Windows installer" are not claimed as shipped.

### (i) Independent audit (G4)

- **What it needs:** a third-party auditor engaged by the user, with a
  defined scope (the security report `PETER_50_SECURITY_REPORT.md` is
  the starting scope), methodology, findings with severity, fix status,
  and a retest. The current report is a self-assessment, explicitly not
  an audit.
- **Whose action:** user (engages and pays, if applicable, the auditor);
  maintainer (fixes findings, supports retest).
- **Done looks like:** an audit report from the third party in
  `docs/audit/`, with every finding tracked to fixed/accepted, and G4
  closed. No self-written document may be called an audit.

### (j) Competitor comparison (roadmap 4.2)

- **What it needs:** the user's devices and the user (or an operator he
  approves) running the same 100–200 tasks on Google Assistant, Siri,
  and ChatGPT Voice and on Peter, under the same instructions, network,
  and repeated trials. The protocol already exists
  (`docs/benchmarks/comparison-protocol.md`). Wins and losses must both
  be published; results must never be manipulated.
- **Whose action:** user (devices + operator + go-ahead); maintainer
  (run Peter's side, score, publish).
- **Done looks like:** a published comparison with per-assistant scores
  on identical tasks, including the tasks Peter loses. Until then, no
  "better than X" claim appears anywhere.

---

## 3. Deliberately NOT in the next version (decisions, not oversights)

- **G5 key backup/export:** absent by design. A backup/export mechanism
  is a policy decision for the user, not a default to add silently.
- **G6 wipe leaves a plaintext backup:** by design (backup-first). The
  next-version work is to make wipe delete or warn about backups — the
  behaviour change belongs with item (e), not as a silent fix.
- **Bhojpuri TTS (v41 #95):** not listed as a priority above because it
  is blocked on a voice path that does not exist yet (no Piper `bho`
  voice; MMS-TTS HTTP 401; unverified leads only). It becomes a priority
  the moment a candidate voice exists and a fluent speaker can run a
  listening test. Until then it stays MISSING, honestly.
- **WebArena / OSWorld / AndroidWorld:** blocked on environment (no
  Docker/KVM/emulator host). They are not priorities until a host exists;
  GAIA (g) is listed first because its only blocker is a token.
- **No new feature work is promised here.** The next version's job is to
  close the measurement and trust gaps above — real users, real soak,
  real external scores, real audit — before adding features.

---

## 4. Rules carried forward (unchanged)

- 5.19 ENFORCED: no fake reviews, fake users, or misleading performance
  claims. Ever.
- Every GitHub push needs the user's fresh approval card.
- No public, external, or people-facing step without the user's explicit
  approval naming that step (launch posts, media contact, beta
  recruitment, Hugging Face publication, audit engagement, releases).
- Preserve exactly 77 Agent Tools and 34 function-calling tools unless a
  version explicitly changes them with tests.
- Numbers quoted anywhere must be measured and traceable to a report file
  in `evals/reports/` or `PETER_50_TEST_REPORT.md` (and its successor).
  Unmeasured things are stated as unmeasured.
