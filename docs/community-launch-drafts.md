# PETER 5.0 — Community Launch Drafts (Phase 5)

> **DRAFT — not posted. Posting needs the user's account + go-ahead.**
>
> Every draft in this file is unposted text only. Nothing here has been
> published, no account has been created, and no message has been sent.
> Each draft lists its own unblock condition. Do not post, submit, or send
> any of these without the user's explicit go-ahead for that specific item.
>
> **Numbers used here are the verified PETER 5.0.0 numbers only**
> (Section 11 close, 2 December 2026, `PETER_50_TEST_REPORT.md`):
>
> - Full test suite: **4,214 passed, 2 failed, 14 skipped**. The 2 failures
>   are the same pre-existing Vosk environment failures
>   (`tests/test_offline.py`); they pass in CI.
> - **77 Agent Tools** (`peter/tools/registry.py`); **34 function-calling
>   tools** (`evals/reports/tools-2026-12-02.json`).
> - Benchmark, original set: **205/205 (100%)**. Expanded set: **1,029
>   prompts**; tuning subset **694/853 (81.4%)**; held-out **176 prompts
>   NOT run** (reserved for final evaluation — never quoted as a result).
> - **mypy 0 errors / 267 files; ruff clean; CI green.**
> - Internal injection eval **25/25** — this is NOT AgentDojo and is never
>   presented as such.
> - Soak: only a **10-minute smoke pass** (600 s, 10 turns, 0 failed,
>   0 crashes, peak RSS 36.09 MiB). The 24–72 h run has NOT been done.
>
> **Never claimed anywhere in this file:** a crash-free rate (unmeasured),
> beta users (0 recruited), a real-device APK test (never run on a real
> phone), a signed APK, a Windows installer build, an AgentDojo score (the
> run was vacuous — the 1.5B model never emits the harness tool-call
> format, utility 0/3 baseline, defence counters all 0), GAIA / WebArena /
> OSWorld / AndroidWorld scores (all blocked), or genuine Bhojpuri TTS
> (not available — Hindi-voice fallback, labelled; v41 item 95 MISSING).
> Where a draft touches one of these, it says so honestly or omits it.

---

## 5.1 — YouTube demonstration video script outline

**Status:** BLOCKED. Unblock: the user records it (or approves a recording)
and posts it from his channel/account.

Builds on the existing unrecorded script `docs/demo-video-script.md`
(60–90 s, screen recording of a real session, no staged phone footage —
the APK has not been verified on a real phone). This outline is the
5.0.0 refresh of that script; it does not replace it.

1. **Hook (0–10 s):** a real Hindi voice command in `--text` mode on the
   laptop terminal; Peter answers and acts (e.g. sets a timer, checks the
   weather). On-screen caption: "Runs on your own laptop. No cloud account."
2. **What it is (10–30 s):** open-source voice assistant, 77 Agent Tools,
   34 function-calling tools, works offline with a local 1.5B model
   (Qwen2.5-1.5B). Show the tool list scrolling, not a claim.
3. **Hindi / Hinglish (30–50 s):** one Hindi command, one Hinglish command.
   Caption the measured recognition: Hindi WER 0.067, Hinglish WER 0.094
   (measured, `PETER_50_TEST_REPORT.md`). Bhojpuri: show the honest label —
   Bhojpuri is understood via a Hindi-model fallback (WER 0.391) and spoken
   back in a labelled Hindi voice; there is no genuine Bhojpuri TTS voice
   yet. Do not film it as if there were one.
4. **Privacy (50–65 s):** local database, encrypted exports, PIN gate,
   link safety check (SAFE / SHAK / KHATRA) without opening the link.
5. **Close (65–75 s):** GitHub repo link on screen,
   `therazput1-web/peter-voice-assistant`, version 5.0.0. No subscriber,
   download, or user counts — none exist yet.

**Do not film:** phone footage (APK unverified on a real phone), a
"crash-free" claim, or any benchmark number other than 205/205 (original
set) and 694/853 (expanded tuning set, 81.4%).

---

## 5.2 — Hindi Instagram Reels outline

**Status:** BLOCKED. Unblock: the user records and posts from his
Instagram account.

Format per the user's standing preference: vertical 9:16, 16–20 s per part,
no music added (he adds his own audio). Three parts, each one real screen
recording — no staged phone footage.

- **Part 1 (16–20 s):** "Apne laptop par apna voice assistant." One Hindi
  voice command → Peter sets a timer. Caption: "Offline. Apna data apne
  paas." No numbers on screen except "77 tools" if shown from the real
  tool list.
- **Part 2 (16–20 s):** Hinglish command → Peter answers a question and
  saves a note. Caption: "Hindi + Hinglish samajhta hai."
- **Part 3 (16–20 s):** Link safety check demo: a suspicious link pasted,
  Peter rates it SHAK/KHATRA without opening it. Caption: "Link khole
  bina check karta hai."

**Do not claim:** Bhojpuri voice (fallback only, labelled), any user count,
any "best" or "fastest" superlative, or a crash-free rate.

---

## 5.3 — Technical blog post outline

**Status:** BLOCKED. Unblock: the user approves publishing under his name
(and picks the platform — Dev.to / Hashnode / personal blog).

Title (working): "Building PETER 5.0: an offline, Hindi-first voice
assistant on a 1.5B model"

1. **Why offline, why Hindi-first.** The problem: cloud assistants need
   accounts, connectivity, and send voice to a server. Peter runs a local
   Qwen2.5-1.5B model; data stays on the device.
2. **Architecture.** 77 Agent Tools behind a registry router; 34
   function-calling tools with a validator (44/44); multi-step autonomy
   (40/40 on the internal multi-step set); encrypted memory exports;
   PIN-gated sensitive actions.
3. **Measured results — and only these.** Test suite 4,214 passed / 2
   known environment failures / 14 skipped; mypy 0 errors on 267 files;
   ruff clean; CI green. Benchmark: 205/205 (100%) on the original set,
   694/853 (81.4%) on the harder expanded tuning set of 1,029 prompts;
   the 176-prompt held-out set is reserved and has not been run.
   Multilingual recognition (measured WER): Hindi 0.067, Hinglish 0.094,
   Marathi 0.042, Bengali 0.097, Tamil 0.222, Bhojpuri 0.391 (Hindi-model
   fallback).
4. **What we did NOT measure — stated plainly.** No 24–72 h soak yet (only
   a 10-minute smoke pass); no crash-free rate (no opted-in real sessions);
   no real-device APK test; AgentDojo ran but the score is vacuous (the
   1.5B model never emits the harness tool-call format — utility 0/3
   baseline, defence counters all 0); GAIA/WebArena/OSWorld/AndroidWorld
   blocked on environment (no HF token, no Docker/KVM host, no emulator).
5. **Security, honestly.** Self-assessment only — no independent audit
   yet. Open gaps listed: live-DB encryption at rest (needs a key
   decision), no PIN brute-force protection yet, no key backup/export by
   design. The full list is in `PETER_50_SECURITY_REPORT.md` (G1–G19).
6. **What's next.** Link to `PETER_60_ROADMAP.md` (held-out evaluation,
   soak, beta users, PIN brute-force protection, real AgentDojo score).

### 5.4 — The Bhojpuri on-device AI story (inside the 5.3 post)

**Status:** BLOCKED — and the story itself is incomplete. Depends on
v41 item 95 (genuine Bhojpuri TTS), which is MISSING: no Piper `bho`
voice exists, `facebook/mms-tts-bho` returns HTTP 401, and the remaining
leads are unverified (never downloaded or listening-tested). What exists
today is Bhojpuri words spoken through a Hindi Piper voice, labelled
`fallback-hindi-voice` with disclosure, plus Bhojpuri STT via a
Hindi-model fallback (WER 0.391).

The blog section must therefore be written as "what we tried, what is
still missing" — not as a success story. It may be published only after
either (a) a genuine Bhojpuri voice path is verified by a fluent-speaker
listening test, or (b) the user approves publishing the honest
"still missing" version. Do not write it as if Bhojpuri TTS exists.

---

## 5.5 — Hacker News post draft

**Status:** BLOCKED. Unblock: the user posts from his Hacker News account.

Title: **Show HN: PETER 5.0 – offline, Hindi-first voice assistant (77 tools, local 1.5B model)**

> PETER is an open-source voice assistant that runs entirely on your own
> machine — no cloud account, no voice sent to a server. Version 5.0.0.
>
> - 77 Agent Tools behind a registry router, plus 34 function-calling
>   tools (Qwen2.5-1.5B, local).
> - Hindi-first: measured WER Hindi 0.067, Hinglish 0.094. Bhojpuri is
>   understood via a Hindi-model fallback (WER 0.391); Bhojpuri TTS does
>   not exist yet — it currently speaks Bhojpuri words in a labelled Hindi
>   voice, and we say so in the docs.
> - Local SQLite store, encrypted exports, PIN-gated sensitive actions,
>   link safety check that never opens the link.
> - Measured, not claimed: 4,214 tests passed (2 known Vosk environment
>   failures, pass in CI), mypy 0 errors / 267 files, ruff clean, CI
>   green. Benchmark 205/205 on the original prompt set; 694/853 (81.4%)
>   on the harder 1,029-prompt expanded tuning set (176 held-out prompts
>   reserved, not run).
> - Honest gaps, in the repo: no independent security audit yet; live DB
>   not encrypted at rest; no 24–72 h soak yet; no real-device APK test.
>
> Repo: https://github.com/therazput1-web/peter-voice-assistant
> Happy to answer questions about the offline eval setup — the benchmark
> prompts, scoring code, and reports are all in the repo.

---

## 5.6 — r/LocalLLaMA draft

**Status:** BLOCKED. Unblock: the user posts from his Reddit account.

Title: **PETER 5.0: offline voice assistant on Qwen2.5-1.5B — 77 tools, Hindi-first, fully local**

> Built an open-source voice assistant that runs Qwen2.5-1.5B locally
> (llama.cpp) with 77 Agent Tools and 34 function-calling tools. No cloud
> calls for the core loop; timers, reminders, notes, expenses, quizzes,
> and a local knowledge store all work offline.
>
> Numbers, all measured in-repo: 4,214 tests passed (2 known Vosk env
> failures), mypy 0 errors / 267 files, benchmark 205/205 on the original
> 205-prompt set and 694/853 (81.4%) on the expanded 1,029-prompt tuning
> set (176 held-out, not run). Function-calling validator 44/44.
>
> Honest limits: the 1.5B model is too small to emit AgentDojo's
> tool-call format, so our AgentDojo run scored utility 0/3 — vacuous,
> not a result. Bhojpuri TTS doesn't exist yet (labelled Hindi-voice
> fallback). No real-phone APK test yet. Happy to take criticism on the
> eval setup — prompts and scoring code are in the repo.
>
> https://github.com/therazput1-web/peter-voice-assistant

---

## 5.7 — r/Android draft

**Status:** BLOCKED. Unblock: the user posts from his Reddit account.

Title: **PETER 5.0: open-source offline voice assistant for Android (Termux) — Hindi-first**

> PETER is an open-source voice assistant with an Android build via
> Termux: voice commands, timers, reminders, notes, expenses, study mode,
> quizzes, and a link safety check — all running on-device with a local
> 1.5B model, no cloud account required.
>
> What is real and measured: 77 Agent Tools, 34 function-calling tools,
> 4,214 tests passed, mypy 0 errors / 267 files, benchmark 205/205 on the
> original set and 694/853 (81.4%) on the expanded tuning set.
>
> What is NOT done yet, stated plainly: the APK has never been tested on
> a real phone (no Gradle build in our environment, no signed APK), so
> treat the Android side as a Termux build you run yourself, not a
> finished app. No crash-free rate measured. Bhojpuri TTS is a labelled
> Hindi-voice fallback, not a real Bhojpuri voice.
>
> Repo: https://github.com/therazput1-web/peter-voice-assistant
> Looking for real-device testers — the beta process is in
> `docs/beta-process.md`.

---

## 5.8 — Indian developer communities post draft

**Status:** BLOCKED. Unblock: the user posts from his own accounts
(Dev.to / Hashnode / LinkedIn / relevant Discord, Telegram, or WhatsApp
developer groups).

> 🇮🇳 Built in India, for Indian users first: PETER 5.0 — an open-source,
> offline voice assistant that understands Hindi and Hinglish (measured
> WER 0.067 / 0.094), with Marathi, Bengali, and Tamil support measured
> too. Runs on your own laptop or phone (Termux) with a local 1.5B model —
> no cloud account, no data leaving your device.
>
> 77 Agent Tools. 34 function-calling tools. 4,214 tests passing. Full
> benchmark prompts and scoring code in the repo — nothing hidden.
>
> Honest about what's missing: genuine Bhojpuri voice output doesn't
> exist yet (we use a labelled Hindi-voice fallback); the Android APK has
> never been tested on a real phone; no independent security audit yet.
> If you speak Bhojpuri and can help test a voice, or you can run the
> Termux build on a real phone, we'd genuinely like your help.
>
> https://github.com/therazput1-web/peter-voice-assistant

---

## 5.9 — Product Hunt launch outline

**Status:** BLOCKED. Unblock: the user creates the Product Hunt launch
from his account and approves the final copy.

- **Name:** PETER — Offline, Hindi-first voice assistant
- **Tagline:** "Your own voice assistant. On your device. In your language."
- **Description (draft):** PETER is an open-source voice assistant that
  runs entirely on your device with a local 1.5B model. 77 Agent Tools,
  34 function-calling tools, Hindi/Hinglish voice, encrypted local memory,
  and a link safety check that never opens the link. No cloud account.
- **First comment (draft, from the maker):** "Built this because cloud
  assistants need accounts and connectivity, and they don't speak Hindi
  well. Measured numbers only: 4,214 tests passing, benchmark 205/205 on
  the original set, 694/853 on the expanded tuning set. What's not done:
  no real-phone APK test yet, no independent audit, Bhojpuri voice output
  is a labelled fallback. Ask me anything about the eval setup."
- **Media needed before launch (all BLOCKED until recorded):** real
  screen-recording demo (see 5.1 outline), screenshots from a real device
  (none exist yet — zero screenshots in the repo). Do NOT use mockups or
  staged phone images.
- **Launch-day checklist:** repo README final, release notes with
  checksums (none exist — no release artifacts yet), demo video recorded.

---

## 5.10 — X post draft

**Status:** BLOCKED. Unblock: the user posts from his X account.

> PETER 5.0 is out — an open-source voice assistant that runs fully
> offline on your own device, in Hindi and Hinglish. 🗣️
>
> 77 Agent Tools · 34 function-calling tools · local 1.5B model ·
> 4,214 tests passing · benchmark 205/205
>
> No cloud account. No data leaves your device.
> Honest gaps: no real-phone APK test yet, no independent audit —
> both listed in the repo.
>
> github.com/therazput1-web/peter-voice-assistant

(Alternative shorter version, if the above is too long: drop the
"Honest gaps" line to a follow-up reply — do not drop it entirely.)

---

## 5.11 — Media-outreach email template (Indian technology media)

**Status:** BLOCKED. Unblock: the user approves the outlet list and sends
from his email. Do not send to any outlet without his approval of both
the outlet and the final text.

Subject: Open-source, offline Hindi-first voice assistant — PETER 5.0

> Hello [Name / Editorial team],
>
> I'm [user's name], a BCA (Cyber Security) student at Noida
> International University. I've built PETER, an open-source voice
> assistant that runs entirely on the user's own device — no cloud
> account, no voice sent to a server — with Hindi and Hinglish voice
> support.
>
> Measured facts, all verifiable in the public repo:
> - 77 Agent Tools; 34 function-calling tools on a local Qwen2.5-1.5B model
> - 4,214 tests passing (2 known environment failures, documented)
> - Benchmark: 205/205 on the original prompt set; 694/853 (81.4%) on the
>   harder 1,029-prompt expanded tuning set
> - Hindi speech-recognition WER 0.067, Hinglish 0.094 (measured)
>
> I'm equally open about what's not done: no independent security audit
> yet, the Android APK has never been tested on a real phone, and
> genuine Bhojpuri voice output doesn't exist yet (we use a labelled
> Hindi-voice fallback). Everything is listed in the repo's security
> report and roadmap.
>
> Repo: https://github.com/therazput1-web/peter-voice-assistant
> I'd be glad to do a demo or an interview, in Hindi or English.
>
> Thank you,
> [user's name]

---

## 5.12 — YouTuber-outreach template

**Status:** BLOCKED. Unblock: the user approves the creator list and sends
from his account. Do not contact any creator without his approval.

Subject: Demo / collaboration — open-source offline Hindi voice assistant (PETER 5.0)

> Hi [Creator name],
>
> I'm [user's name], a BCA Cyber Security student. I built PETER, an
> open-source voice assistant that runs fully offline on your own device
> and understands Hindi/Hinglish voice commands — timers, reminders,
> notes, expenses, quizzes, and more, with 77 Agent Tools.
>
> I'd love it if you tried it and gave your honest opinion on camera —
> including what's broken. For full honesty: the Android APK hasn't been
> tested on a real phone yet, there's no independent security audit, and
> Bhojpuri voice output is currently a labelled Hindi-voice fallback
> (no real Bhojpuri TTS voice exists yet). All of that is documented in
> the repo.
>
> Repo: https://github.com/therazput1-web/peter-voice-assistant
> Happy to walk you through setup on a call, in Hindi or English.
>
> Thanks,
> [user's name]

---

## 5.13 — Hugging Face demo space

**Status:** BLOCKED. No draft prepared — there is nothing honest to draft
until the account exists. Unblock: the user's Hugging Face account +
consent, plus a decision on what the Space actually runs (a model demo
needs a hosted model; Peter's on-device model is local by design, so the
Space's scope — dataset browser, benchmark explorer, or hosted demo —
must be decided first). See also roadmap 4.5 (Hugging Face publication),
which has the same blocker.

## 5.16 — Credit contributors

**Status:** BLOCKED. Nothing to draft: there are no external contributors
yet (0). Unblock: the first real external contribution lands; credit is
then added to README/CONTRIBUTORS with that person's name and consent.
Never invent contributor names.

---

## 5.17 — Hackathon plan note

**Status:** BLOCKED. Unblock: the user picks an event, registers, and
attends — participation is his action; no entry has been made.

- **What to enter with:** PETER 5.0 itself — a working, tested, public
  repo (4,214 tests passing, benchmark 205/205 original set). The demo
  is the real laptop `--text` mode session from the 5.1 script outline.
- **Pitch angle:** offline, Hindi-first, privacy-first voice AI — no cloud
  account, no data leaving the device. Measured numbers only (see the
  header of this file).
- **What NOT to pitch:** a real-phone APK (untested), Bhojpuri TTS
  (doesn't exist), a crash-free rate (unmeasured), or any user count (0
  beta users).
- **Prep needed before any event:** demo video recorded (5.1), screenshots
  from a real device (none exist), one-page README summary, and the
  held-out 176-prompt evaluation run (roadmap item (c) in
  `PETER_60_ROADMAP.md`) so the pitch can quote a final, untuned number.
- **Suggested event types (user picks):** college hackathons at NIU or
  nearby Delhi-NCR colleges; national student hackathons with an AI /
  open-source track. No specific event is named here because dates and
  eligibility must be checked at registration time — do not promise any
  event.

---

## 5.18 — Technical talk outline

**Status:** BLOCKED. Unblock: the user accepts an invitation (college
tech talk, meetup, or conference) and delivers it. No talk has been
scheduled.

Title (working): "Offline voice AI that speaks Hindi: building PETER 5.0
on a 1.5B model"

1. **The problem (5 min):** cloud assistants need accounts, connectivity,
   and send your voice to a server; they also under-serve Hindi/Hinglish
   speakers.
2. **The architecture (10 min):** local Qwen2.5-1.5B via llama.cpp; 77
   Agent Tools behind a registry router; 34 function-calling tools with a
   validator (44/44); multi-step autonomy; encrypted memory exports;
   PIN-gated sensitive actions. Live demo: real laptop session, one Hindi
   command, one Hinglish command.
3. **How we measure, honestly (10 min):** the benchmark setup — 205
   original prompts (205/205), expanded to 1,029 with a reserved 176
   held-out set that is never tuned on; test suite 4,214 passing; mypy 0
   errors / 267 files. Then the failures: AgentDojo ran and scored
   utility 0/3 because the 1.5B model never emits the harness tool-call
   format — a vacuous score, presented as a lesson in small-model limits,
   not hidden. GAIA/WebArena/OSWorld/AndroidWorld blocked on environment.
4. **Multilingual reality check (5 min):** measured WER per language;
   Bhojpuri TTS missing — what we tried (MMS-TTS 401, no Piper voice),
   what the fallback is, and why we label it instead of faking it.
5. **Security, honestly (5 min):** self-assessment only, no independent
   audit; open gaps G1–G8 from `PETER_50_SECURITY_REPORT.md`.
6. **Q&A (10 min).** Offer the repo link, not a download count.

**Demo rules for the talk:** only a real, live laptop session; no staged
phone footage (APK unverified on a real phone); no slide may show a
number that is not in the header of this file or in
`PETER_50_TEST_REPORT.md`.
