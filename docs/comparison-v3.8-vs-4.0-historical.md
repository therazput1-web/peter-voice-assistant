# Existing vs New — v3.8.0 vs PETER 4.0.0 (Phase 1 + Phase 2)

> **Status — Phase 8 note (1 Dec 2026):** this table is HISTORICAL. It
> was built as of v3.8.1 (Phase 1 complete) and is kept as-is for the
> record. PETER 4.0.0 (Phases 0–8) is now complete — see the final state
> in `docs/v40-tracker.md` (milestone M10), `PETER_4_ROADMAP.md` and
> `docs/CHANGELOG.md` (4.0.0 entry). Do not use this table as the current
> feature list; every row here was either shipped in a later phase or is
> listed as blocked in the tracker.
>
> **Status:** comparison table for Phase 7 (tracker 1G.4 / E7.4 and the
> Part 3 "Existing vs new" section). Built from `docs/v40-tracker.md`,
> `PETER_4_ROADMAP.md` and `docs/CHANGELOG.md` as of **v3.8.1 (Phase 1
> complete)**. Every row cites its tracker item.
>
> **How to read the Status column:**
> - **Done (v3.8.1)** — implemented and tested in Phase 1 (or earlier).
> - **In progress** — Phase 2 work has started in the working copy
>   and/or the tracker lists it as the next phase; it is **not** done
>   and must not be presented as shipped.
> - **Planned** — in the tracker, no implementation yet.
> - **Blocked** — needs the user or a third party (need stated).
>
> 4.0.0 ships when Phase 2 (AI Brain) completes (tracker milestone M4).
> Until then the shipped version is 3.8.1. No benchmark numbers, user
> counts or dates are claimed here beyond what the cited sources state.
> Sample user in examples: **Alex** (fictional).

## At a glance

| | v3.8.0 | 4.0.0 (Phase 1 + Phase 2 scope) |
|---|---|---|
| Version | 3.8.0, then 3.8.1 (privacy-first) | 4.0.0 on Phase 2 completion (M4) |
| Test suite | 873 passed + 3 skipped | 966 passed + 7 skipped (Phase 1) |
| Identity | Personal assistant, hardcoded defaults | Multi-user product, generic defaults, setup wizard, per-user profiles |
| State | 20+ JSON files | One SQLite store (`peter.db`, WAL) + legacy JSON readers (authoritative in Phase 1) |
| Router | Keyword first-match | Declarative tools + confidence-based router (9 tools migrated) |
| Memory | Local memory + FTS keyword search | Memory schema (source, confidence, TTL, categories, duplicates) + hybrid retrieval; vector search in Phase 2 |
| Function calling | 6 tools shipped (100%); 8-tool at 78%, not shipped | 6 → 30+ tools (Phase 2) |
| AI | Gemini + local LLM (either/or) | Intelligent routing between local and optional cloud (Phase 2) |
| Security | Several safeguards | Audit log, nonce confirmations, Argon2 PIN, injection defence, privacy dashboard (Phase 1) |
| Android | Native APK + Termux fork | Shared core (Termux script stays; APK is a thin client) |
| Voice | Speech recognition + TTS | Natural real-time conversation (Phase 4 — not in 4.0.0 scope) |
| Testing | Automated test suite | Suite + 200-prompt offline evals; real-device and agent evals later |

## Feature comparison

### AI & agent core

| Feature | v3.8.0 | 4.0.0 (Phase 1 + Phase 2) | Status | Tracker |
|---|---|---|---|---|
| Agent loop (plan → act → observe → retry, max 5 steps, timeouts, cancellation) | Absent | Planned as the core of Phase 2 | In progress | 1B.1, 2C.15, 3A.2, G4, G5 |
| Universal AI brain (auto-select local LLM / Gemini / future models) | Either/or: local LLM first, Gemini only when `--gemini` opted in | Intelligent routing; cloud-first **and** local-first modes; cloud only with explicit opt-in + own key | In progress | 1B.4, 3A.1, G3 |
| Function calling | 6 tools shipped, 18/18 value-exact (100%); 8-tool configs 78%, not shipped | 6 → 30+ tools; ship only ≥ 90% value-exact | In progress | 1B.2 |
| Read vs write tool permissions (write needs confirmation, read does not) | One-turn pending tool call, plain "yes"/"no" | Permission model per tool | In progress | 2C.16 |
| Verifier (tool call actually changed state; retry/clarify on failure) | Absent | Part of the agent loop | In progress | 2C.17 |
| Clarification on low router confidence (ask before guessing) | "Did you mean?" suggestions only | Explicit clarification flow | In progress | 2C.18 |
| Sandbox (fs/net/shell permissions per tool; reads outside `~/peter-files/` blocked) | Absent | Per-tool sandbox | In progress | 2C.19 |
| Multi-agent system (10 specialised agents sharing controlled memory) | Absent | Personal Assistant, Research, Coding, Cybersecurity, Browser, File Management, Productivity, Android Control, System Administration, Planning | Planned | 3A.4, AD.1 |
| Advanced reasoning engine (subtasks, evaluate, revise plan) | Absent | Planned | Planned | 3A.5 |
| Context understanding ("call him", "delete that expense") | Keyword-based multi-turn follow-ups (last ~6 turns, exact phrases) | Real context resolution | In progress | 1B.5, 3C.17 |
| Real Hinglish / code-mixing understanding | Roman Hindi/Bhojpuri keyword matching; LLM weak on Roman Hindi (7/25 correct on the 60-prompt harness) | Real code-mixing understanding | In progress | 1B.6, 3C.16 |

### Memory

| Feature | v3.8.0 | 4.0.0 (Phase 1 + Phase 2) | Status | Tracker |
|---|---|---|---|---|
| Taught memory ("remember that …") | Local `memory.json`; recall by keyword | SQLite store with source, confidence, TTL, supersede/conflict resolution, retrieval top-k | Done (v3.8.1) | 2B.13 |
| Memory categories (preferences, conversations, projects, decisions, tasks, documents) | Absent | Category column on memories, used by list/export | Done (v3.8.1) | G6, 2B.13 |
| Duplicate detection in memory | Absent | Normalised-text duplicate detection in `add_memory` | Done (v3.8.1) | G7, 2B.13 |
| Memory import / export | Sync file only (whole-file export/import) | `main.py memory export \| import` plus list / edit / delete | Done (v3.8.1) | AD.3 |
| Long-term memory (vector search) | FTS5 keyword search over `~/peter-files/` only — no embeddings | Hashed-TF + FTS hybrid retrieval (lexical baseline); real embedding model is Phase 2 | In progress (baseline done) | 1B.3, 2B.14, 3A.3 |
| Grounding (never invent personal facts) | Guard added in v3.7.0: 43/60 correct, 0 invented personal facts on the 60-prompt harness | Same guard; extended evals (200 prompts, 140/140 scored, 1.0 accuracy) | Done (v3.8.1) | 2B.8, G17 |

### Commands & tools

| Feature | v3.8.0 | 4.0.0 (Phase 1 + Phase 2) | Status | Tracker |
|---|---|---|---|---|
| Voice commands | 124 laptop / 132 phone | Same count; 9 tools migrated to the declarative registry, the rest still use the legacy router | Done (v3.8.1, partial migration) | 2A.1, 2B.12 |
| Router | Keyword first-match, no confidence score | Confidence-based router; ambiguous or below-threshold falls back to the legacy router | Done (v3.8.1) | 2A.1 |
| GBNF grammar for constrained model output | Absent | Auto-generated from the tool registry; `main.py gbnf` prints it | Done (v3.8.1) | 2B.10 |
| Provider adapters (retry, backoff, circuit breaker, secondary provider, health status) | Absent | `peter/providers.py` | Done (v3.8.1) | 2B.11 |
| Per-turn trace log (query → route → confidence → args → grounding → latency, replayable) | Latency lines in `peter.log` only | `~/.peter/traces.jsonl`; `main.py trace replay <id>` | Done (v3.8.1) | 2B.9, G21 |
| Goal-based task execution (not one command at a time) | Commands only | Agent loop executes multi-step goals | In progress | 3A.2 (Part 3 "Existing vs new") |

### Security & trust

| Feature | v3.8.0 | 4.0.0 (Phase 1 + Phase 2) | Status | Tracker |
|---|---|---|---|---|
| Audit log + undo | Free-form log rotation only | Audit log in `peter.db`, wired into tool calls + emergency; undo for expenses | Done (v3.8.1) | 1E.1, 3F.41 |
| Prompt-injection defence | Absent — SMS/email/web/document content not marked untrusted | Untrusted content wrapped, never executes as instructions; 25/25 injection eval prompts flagged; covers web/doc text too | Done (v3.8.1) | 1E.2, 3F.38, G13 |
| Confirmations | Plain "yes"/"no" word match, no nonce, no replay protection | Nonce-based, one-turn window; only `yes <4-digit code>` confirms; a bare "yes" never does | Done (v3.8.1) | 1E.3, 2D.21 |
| PIN | Android-only, unsalted SHA-256; no laptop PIN | Argon2id (scrypt fallback), 5-minute unlock session, legacy re-hash on unlock | Done (v3.8.1) | 2D.20 |
| Voice-print for UPI/SMS/calls | Experimental voice check (v3.3.0), unchanged | Same experimental feature; voice alone never authorises financial/sensitive actions (PIN required) | Done (v3.8.1, unchanged) | 1E.3, G12 |
| Dashboard security | Token auth, rate limit; open when token is `None` | Fail-closed without a token; ephemeral tokens, `--token-rotate`, optional TLS for LAN | Done (v3.8.1) | 2D.22 |
| Durable scheduler (survives restarts) | In-memory thread only | `peter/scheduler.py` over store jobs | Done (v3.8.1) | 2D.23 |
| Idempotency (no duplicate expense/reminder on retry) | None | Nonce-keyed claims; a replayed confirmation cannot double-execute | Done (v3.8.1) | 2D.24 |
| Graceful degradation (model missing, net down, mic busy) | Ad-hoc fallbacks | Degradation matrix (`peter/degradation.py`) | Done (v3.8.1) | 2D.25 |
| Privacy dashboard | Absent | Counts only, never contents; wired into dashboard + memory section | Done (v3.8.1) | 1E.5 |
| Emergency stop | Absent | `peter/emergency.py` + voice commands + `main.py emergency-stop/resume` | Done (v3.8.1) | 3F.45 |
| Encrypted personal memory and secrets / secure API-key storage | Credentials in plaintext local files (0600 permissions only) | Planned — no encrypted secret store yet | Planned | 3F.37, G11 |
| Zero-trust permission architecture | Absent | Planned (Phase 2+) | Planned | 3F.36 |
| Dangerous-command approval system | Shutdown/restart ask first; no general system | Planned | Planned | 3F.40 |
| Automatic backup and recovery | Absent | Planned | Planned | 3F.42 |
| Independent security audit | Absent | Needs a third party — prepare the codebase, do not claim it done | Blocked | 1E.4, B7 |
| Malware / suspicious file analysis | Basic static APK check (not a full antivirus) | Honest static scope — still not a full antivirus | Planned (scope unchanged) | 3F.39 |

### Foundation, packaging & docs

| Feature | v3.8.0 | 4.0.0 (Phase 1 + Phase 2) | Status | Tracker |
|---|---|---|---|---|
| Multi-user product | Hardcoded personal defaults (name, city) in config, prompts, tests | All traces removed; generic identity "I am Peter, your personal assistant"; setup wizard + per-user profiles; sample user "Alex" | Done (v3.8.1) | 1A.3 |
| First-run setup wizard | Absent | `python main.py setup` — name, language, city, assistant name → `~/.peter/profile/` | Done (v3.8.1) | 1A.3, D2 |
| Per-user local profiles | File loader only (profile → repo-local → example) | `~/.peter/profile/` (default) + `~/.peter/profiles/<name>/`; `--profile NAME`; `PETER_PROFILE_DIR` override | Done (v3.8.1) | 1A.3, D3 |
| Shared core (laptop / Termux / APK) | Termux file (11,685 lines) is a fork sharing nothing with `peter/` | `peter/core.py` + `peter/pin.py` synced byte-identical to `android/pa_core/`; Android file 11,685 → 9,843 lines; Termux script stays (ADR 0004) | Done (v3.8.1) | 1A.1, 1A.2, 2A.5 |
| State storage | 20+ JSON files, no schema versions, no migrations | One `peter.db` (SQLite, WAL, migrations preserving legacy JSON verbatim); legacy readers authoritative in Phase 1 | Done (v3.8.1) | 2A.2, G2, G15 |
| Structured logging | Free-form logs + prints | `PETER_LOG_JSON=1` emits one JSON object per log line | Done (v3.8.1) | AD.8 |
| Config validation | Absent | `Config.validate()` on load; `ConfigError` on fatal values | Done (v3.8.1) | AD.9 |
| Offline + performance tests | Absent | `tests/test_offline_suite.py` (network blocked), `tests/test_performance.py` (routing/store/embedding budgets) | Done (v3.8.1) | AD.10, AD.11 |
| CI (ruff + pytest + coverage + eval gate) | Absent | `.github/workflows/ci.yml` prepared locally; push blocked — needs the browser route | Blocked | 1A.5, 2B.7, B1 |
| Dependencies | 2023–2024-era pins (SpeechRecognition 3.10.4, pyttsx3 2.90, pyjokes 0.6.0, requests 2.31.0, psutil 5.9.8) | SpeechRecognition 3.18.0, pyttsx3 2.99, pyjokes 0.8.3, requests 2.34.2, psutil 7.2.2 — suite green | Done (v3.8.1) | 2G.42 |
| One-click Windows installer | Absent | Inno Setup + build script, PyAudio wheel bundled, webrtcvad skipped; **not built/tested on Windows yet** | Done (v3.8.1, unbuilt) | 1A.4, 2F.33, 3I.75 |
| pipx install | Absent | `pipx install peter-assistant` (entry point `peter`) | Done (v3.8.1) | 2F.31 |
| Signed APK in GitHub Releases with checksums | APK gitignored; zero releases | Needs a decision on signing | Blocked | 2F.32, B10 |
| Auto-update check | Absent | Planned | Planned | 2F.34 |
| Docker image for server mode | Absent | Planned | Planned | 2F.35 |
| README / docs shape | README 537 lines; CHANGELOG at repo root | README ~168 lines; CHANGELOG in `docs/`; full commands in `docs/commands.md`; `docs/architecture.md` + `docs/adr/` (0001–0004) | Done (v3.8.1) | 2G.36, 2G.37 |
| Version support matrix | Scattered notes | `docs/version-support.md`: 3.11–3.12 supported, 3.13+ with patch | Done (v3.8.1) | 2G.41 |
| Evals | 60 prompts only, no `evals/` folder | `evals/` with 200 prompts + battery measurement; 140/140 scored (1.0); report committed | Done (v3.8.1) | 2B.8, AD.12, G17 |

### Voice (Phase 4 — not in the 4.0.0 Phase 1 + Phase 2 scope)

Listed here only so nobody mistakes 4.0.0 for the voice release. All
rows below are **planned**, not shipped in v3.8.1 and not part of the
Phase 2 milestone.

| Feature | v3.8.0 | 4.0.0 (Phase 1 + Phase 2) | Status | Tracker |
|---|---|---|---|---|
| Wake-word false triggers ("peter pan") | TTS-trained model; false-triggers on "peter pan" | Retrain needs the user's voice recordings; harness + checklist built | Blocked | 1C.1, B3 |
| On-device Whisper / IndicWhisper (Hindi, Bhojpuri, Marathi, Tamil, Bengali) | Absent | Planned (Phase 4) | Planned | 1C.2 |
| Streaming STT + natural TTS, response starts within 1 s | Absent | Planned (Phase 4) | Planned | 1C.3 |
| Barge-in (interruption handling) | Absent | Planned (Phase 4) | Planned | 1C.4 |
| Noise accuracy (traffic, crowds) | webrtcvad VAD; RMS loudness fallback | Planned (Phase 4) | Planned | 1C.5 |
| Real Bhojpuri TTS (not the Hindi-voice workaround) | Hindi voice reads Roman Bhojpuri | Planned; if no on-device Bhojpuri voice exists, say so + ship best honest fallback | Blocked | 2E.30, B4 |
| Natural real-time conversation / no-wake-word continuation | Absent | Planned (Phase 4) | Planned | 3C.13, 3C.14 |
| Speaker recognition + secure voice authentication | Experimental voice check only | Planned (Phase 4); voice alone never authorises financial actions | Planned | 3C.18, G12 |

### Android ecosystem & proactive features (Phases 5–6 — not in 4.0.0 scope)

| Feature | v3.8.0 | 4.0.0 (Phase 1 + Phase 2) | Status | Tracker |
|---|---|---|---|---|
| Accessibility Service app control (WhatsApp, Maps, YouTube) | Absent | Planned (Phase 5); live use needs the user's phone + explicit grants | Blocked | 1D.1, B5 |
| Screen understanding from screenshots | Absent | Planned (Phases 3/5) | Planned | 1D.2, 3B.7 |
| Calendar / contacts / email / Drive integration | Contacts + Gmail + YouTube stats exist (each needs the user's own key/credentials) | Deeper integration planned (Phase 5); each behind opt-in + credentials | Planned | 1D.3 |
| Real testing on many phones (APK verified on no real phone yet) | Not verified on any real phone | Checklists only; never claim verification | Blocked | 1D.4, B5 |
| Real-time encrypted laptop–phone sync | Manual file export/import only (plaintext, no encryption, no live sync) | Planned (Phase 5) | Planned | 3D.21 |
| Daily AI planner / smart reminders / routine learning / goal tracking | Timers, alarms, reminders, Pomodoro, nudges, deadlines exist | Proactive intelligence planned (Phase 6) | Planned | 3E.29–3E.35 |
| Computer control, browser automation, file intelligence, coding agent | Absent | Planned (Phase 3) | Planned | 3B.6–3B.12 |

### Proof & ecosystem (Phases 7–8)

| Feature | v3.8.0 | 4.0.0 (Phase 1 + Phase 2) | Status | Tracker |
|---|---|---|---|---|
| Public benchmark (Hinglish accuracy, latency, battery, task success) | Absent | Planned (Phase 8); no numbers exist yet | Planned | 1F.1 |
| Comparison vs Google Assistant / Siri / ChatGPT Voice | Absent | Only where fairly measurable; never invent numbers | Planned | 1F.2 |
| 50–100 beta users' feedback | Absent | Needs real users; scaffolding only, no fake users/feedback | Blocked | 1F.3, B6 |
| Public failure tracker | Absent | Real failures only | Planned | 1F.4 |
| Plugin / skill system | Absent | Manifest, loader, sandbox and testing harness scaffolding in the working copy; **no marketplace, plugins not signed or verified** | In progress | 1G.1, AD.4, AD.5 |
| Smart home / wearable / car | Absent | Out of scope — no devices exist; groundwork only | Out of scope | 1G.2, N5 |
| Good UI + onboarding | Local dashboard (status page) + setup wizard | Premium desktop dashboard planned (Phase 7) | In progress (wizard done) | 1G.3, 3H.56 |
| English docs, demo video, website | README + guides (English/Hindi mix) | This document set: `docs/website.md`, `docs/demo-video-script.md`, `docs/getting-started.md` | In progress | 1G.4 |
| Open-source community (contributors, issues, roadmap) | `CONTRIBUTING.md` exists; roadmap public; `good first issue` + standard labels live on the repo (see `docs/good-first-issue-labels.md`); code of conduct, security policy, issue + PR templates in place | No external contributors yet — needs real people | In progress | 1G.5, 2G.38, AD.6 |

## What did NOT change in 4.0.0 (Phase 1 + Phase 2)

- **Local-first privacy.** Still the design: data on the device, no
  uploads, cloud AI opt-in only with your own key.
- **Free and open source (MIT).** No account, no subscription.
- **Windows + Android (Termux) + Kotlin APK.** All three runtimes stay;
  the Termux script stays a first-class runtime (ADR 0004).
- **No fake features.** The 8-tool function-calling path (78%) still
  does not ship; the bank-SMS autopilot still has no call site; fall
  detection is still a synthetic-only prototype; the APK is still not
  verified on a real phone. None of these are presented as done anywhere
  in this document.
- **Known limits carry over.** Hotword false-triggers on "peter pan";
  Bhojpuri has no native TTS voice; the voice check is experimental and
  the PIN remains the real protection; the malware scan is a basic
  static check, not a full antivirus; old git history (up to v3.8.0)
  still contains personal values from before sanitisation.
