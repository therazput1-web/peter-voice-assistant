# PETER 4.0 — Roadmap & Repository Inventory

> **Version:** 4.0.0 — Phases 0–8 COMPLETE (1 Dec 2026) · **Milestone:** M10 (final)
> **Scope of this document:** read-only examination of the actual repository plus one recorded
> test-suite baseline (M2, 30 Nov 2026), extended by the per-phase build reports through Phase 8.
> Every claim below cites the file + line it was read from, or the test run in §1.3 / the phase
> notes. Nothing here is a capability that was not read or run. Sample users in examples are
> fictional ("Alex") — no personal data is used.
>
> **Tracker:** `docs/v40-tracker.md` (the authoritative scope: 3 parts, ~153 items + 25 audit
> additions G1–G25). This roadmap is the M2 inventory that Phase 1 builds on. Phase order is the
> Section 18 order (Phase 1 Foundation → Phase 8 Production Readiness).
>
> **Final state (1 Dec 2026):** full suite **1,763 passed + 9 skipped, 0 failed**; 77 tools;
> store schema v4; benchmark 24/24 (task success 1.0). What shipped, what is blocked-on-user
> and what needs a real device is in §8 below. The remote head is still `ae63c652` (Phase 3) —
> Phases 4–8 are implemented and tested locally but NOT yet pushed (push attempts for Phases
> 4, 5, 6 and 7 all timed out on their approval cards; the Phase 8 attempt is in the M10
> tracker line).

## 1. Method & baseline

### 1.1 What was examined

| Area | Evidence |
|---|---|
| Python package `peter/` | 49 files, **15,180 lines** (`wc -l`) |
| Termux entry `android/peter_android.py` | **11,685 lines, 515,929 bytes** — larger than the whole `peter/` package |
| Kotlin APK `android-app/app/src/main/java/com/peter/voiceassistant/` | 24 files, **3,165 lines** |
| Entry points | `main.py` (225 lines), `peter.py` (6 lines) |
| Tests `tests/` | 32 files, **12,799 lines** (17 versioned `test_v3*.py` files + 3 `test_android*.py` + 12 topical files) |
| Quiz banks `quiz/` | 18 files × 50 questions = **900 questions** (verified by loading the JSON) |
| Scripts `scripts/` | 7 files, 1,703 lines (`apk_smoke.py`, `bench_llm.py`, `eval_hotword.py`, `eval_llm.py`, `probe_json.py`, `train_hotword.py`, `run_kotlin_tests.sh`) |
| Docs `docs/` | 6 files, 3,927 lines (`v36-study.md` 973, `v38-new-features.md` 698, `v40-tracker.md` 366, `hotword-retrain-checklist.md`, `peter-files-guide.md`, `phone-test-v1.md`) |
| README / CHANGELOG | `README.md` 537 lines (46,451 bytes), `CHANGELOG.md` 788 lines (60,960 bytes) |
| Repo total | 219 files (excluding `.git`, caches, `__pycache__`, and `android-app/app/build/`); ~17 MB excluding the APK build dir |

### 1.2 Environment of this examination

- Python **3.12.3**, Linux VM. The system Python had **no pytest**; a throwaway venv was created at
  `/tmp/peter-venv` (pytest 8.3.4 + numpy + requests + psutil, then pypdf for one verification).
  Nothing was installed into the repo and no repo file was changed.
- `java` / `gradle` are **not** on PATH in this VM, but `~/Android/jdk17` and `~/Android/kotlin`
  exist, which is why the Kotlin JVM tests could run (see §1.3). Gradle itself cannot build here.

### 1.3 Test baseline (recorded 30 Nov 2026, Python 3.12.3)

**Python suite — full run, once** (`python -m pytest tests/ -q -p no:cacheprovider`):

| Run | Passed | Failed | Skipped | Collected |
|---|---|---|---|---|
| Run 1 (venv: pytest + numpy + requests + psutil) | 887 | 3 | 6 | 896 in 84.66 s |
| Run 2 (same venv, with `-rs`, to list skips) | 888 | 2 | 6 | 896 in 64.68 s |

- **The 3 failures in run 1:** (a) `tests/test_android.py::test_speed_and_cricket_live_android`
  — live network speed test; it **passed on run 2**, i.e. it is flaky/network-dependent, not a code
  regression. (b) `tests/test_v36a.py::test_second_brain_text_pdf_indexed` and
  `test_second_brain_scanned_pdf_reported_honestly` — both fail only because **pypdf was not
  installed** in the venv (`peter/secondbrain.py:113` imports it optionally; without it PDFs are
  skipped by design). Verified: after installing pypdf in the throwaway venv, **both pass**
  (`2 passed in 0.54s`). They are an environment gap, not broken code.
- **The 6 skips** (all "could not import" optional deps absent from the venv): `webrtcvad` ×3
  (`tests/test_android.py:1110`, `tests/test_vad.py:64,71`), `openwakeword` ×2
  (`tests/test_android_v33.py:527`, `tests/test_v33.py:390`), `PIL` ×1 (`tests/test_v34.py:407`).
- **Effective baseline with the documented optional dependencies installed:** 890 passed,
  6 skipped, 0 failed (excluding the flaky live-network speed test). Total collected: **896**.
- **Why this differs from the CHANGELOG's "893 passed + 3 skipped" (v3.8.1):** the pass/skip
  split depends entirely on which optional packages the running environment has installed
  (webrtcvad / PIL / pypdf / openwakeword). The collected total (896) matches; there is no
  evidence of a regression. The suite is **not** runnable from a bare checkout: `requirements-dev.txt`
  only adds pytest + ruff, so `numpy` (needed by `peter/hotword.py:38`, imported by
  `tests/test_v33.py:41`) and `pypdf` (needed by 2 tests) are missing and collection fails or
  tests fail until they are installed.
- **Stale cache note:** `.pytest_cache/v/cache/lastfailed` lists 9 failures from an older run
  (including `test_version_is_3_4_0` / `test_version_is_3_6_0` and `test_llm_ask_tool_call`);
  none of them reproduce in the runs above. The cache is stale, not evidence of current breakage.

**Kotlin JVM suite** (`bash scripts/run_kotlin_tests.sh`, exit 0, ~26 s):

| Suite | Passed | Failed |
|---|---|---|
| `SmsExpenseParserTest` | 163 | 0 |
| `WakeWordFramerTest` | 19 | 0 |
| `RoutinePatternTest` | 18 | 0 |
| **Total** | **200** | **0** |

These test only the pure-Kotlin classes (no Android framework, no phone, no Gradle).

## 2. Architecture inventory

### 2.1 The three runtimes (and the fact that they barely share code)

```
Laptop (Windows, main.py)                Termux (Android, peter_android.py)        APK (Kotlin, android-app/)
─────────────────────────                ──────────────────────────────────        ─────────────────────────
main.py --text/--wake-word/…              python peter_android.py [--dashboard]     MainActivity (tap-to-talk)
  └─ peter/assistant.py (1,104 lines)       └─ ONE 11,685-line file: own            + PeterListeningService
       ├─ router: skills.find_handler()        router, strings, dashboard,           (foreground mic service)
       │   first keyword match (no            sync, PIN, UPI, SMS parsing           + OnnxWakeWordDetector
       │   confidence score)                   — imports NOTHING from peter/         + MlKitOcr (reflection)
       ├─ peter/skills.py (2,473)              (verified: no `from peter` import)    + SmsReceiver/Review
       ├─ peter/extras.py (1,482)           108 @command handlers                   + Alarm/Boot/Battery
       ├─ peter/strings.py (1,220)          109 function names shared with          receivers, NudgeScheduler
       │   3-language string tables             skills.py (of 132) — see §4
       ├─ peter/llm.py (557) local LLM      Dashboard: own http.server copy
       ├─ peter/function_calling.py (539)   on 127.0.0.1:8765 + token
       ├─ peter/secondbrain.py (444)            │
       ├─ peter/grounding.py (323)              │  HTTP POST /command (token)
       ├─ peter/dashboard.py (324)              ▼
       └─ 30+ small modules (§2.2)        ┌──────────────────────────────┐
                                          │  APK ──127.0.0.1:8765──►    │
                                          │  Termux dashboard server    │
                                          └──────────────────────────────┘
```

**Data flow, as actually implemented:**

1. **Laptop:** mic (SpeechRecognition / Vosk offline / webrtcvad) or `--text` → `Assistant._handle_inner`
   (`peter/assistant.py:656`) → Roman-Hindi/Bhojpuri translation → taught-memory lookup → arithmetic
   branch → `skills.find_handler(query)` (first keyword match, `peter/skills.py:157-163`) → handler,
   or fallback: DuckDuckGo instant answer (`_ask_web`) → on-device LLM (`LocalLLM`, Qwen2.5-1.5B) →
   Gemini only when `--gemini` opted in. Replies in hi/en/bho via `peter/strings.py`.
2. **Termux:** same pipeline re-implemented inside `android/peter_android.py` (own `find_handler`,
   own string tables at lines ~300–1400, own dashboard server at line 6120, own `safe_calculate`
   at line 1908). It is a fork, not a shared core.
3. **APK:** thin client. Talks to the Termux dashboard on `http://127.0.0.1:8765` with the
   per-install dashboard token (printed once on first dashboard start, stored 0600 at
   `~/.peter/dashboard_token`). On-device wake word runs in the APK via ONNX Runtime
   (`OnnxWakeWordDetector.kt`, models in `app/src/main/assets/`). SMS received by `SmsReceiver.kt`
   → `SmsExpenseParser.kt` → pending expense in `PendingExpenseStore` → review screen
   (`SmsReviewActivity.kt`). OCR via ML Kit **only through reflection** (`MlKitOcr.kt:19-29`) so the
   manual build pipeline still works without it — and then OCR reports `Unavailable`.
4. **Sync laptop ↔ phone:** manual only. `python main.py sync export|import` (`main.py:125-173`)
   writes/reads a plaintext JSON file (`peter/sync.py:214-243`); the user moves the file by hand
   (USB/cable). No network sync, no encryption, no real-time sync. Import validates the `app` tag
   and entry shapes (`peter/sync.py:142-151`) but there is no signature.

### 2.2 Module inventory — `peter/` (laptop)

| Module | Lines | Responsibility | Notes |
|---|---|---|---|
| `skills.py` | 2,473 | 124 registered voice commands (`len(COMMANDS)` at runtime); keyword router | Largest laptop module; see §4 |
| `extras.py` | 1,482 | 25 small offline commands (19 `EXTRA_COMMANDS` + 6 priority) | Own registry; priority entries inserted at front of `skills.COMMANDS` |
| `strings.py` | 1,220 | Reply strings, 3 languages (hi/en/bho) | 3 hardcoded name mentions (§3) |
| `assistant.py` | 1,104 | `Assistant`: listen/speak, routing, confirmation, LLM+web fallback, dashboard, scheduler thread | One-turn pending tool call (§3) |
| `features.py` | 1,016 | Pure helpers: timer, news, currency, dictionary, units, quotes, greetings | Stdlib-only by design |
| `llm.py` | 557 | Local LLM (Qwen2.5-1.5B-Instruct Q4_K_M via llama-cpp-python), lazy load | Fallback 0.5B (~380 MB); model never in repo |
| `function_calling.py` | 539 | Allowlisted tool calls; 8 tools in `TOOLS`, 6 shipped in `MULTI_TOOL_TOOLS` | 8-tool config at 78%, not shipped (§3) |
| `speech.py` | 496 | Mic listening, STT (SpeechRecognition/Vosk), TTS (pyttsx3/Piper/gTTS) | — |
| `secondbrain.py` | 444 | SQLite FTS5 (BM25) index over `~/peter-files/`; pypdf optional | Keyword search only — no embeddings |
| `hotword.py` | 326 | OpenWakeWord "Hey Peter" detector, training helpers | False triggers on "peter pan" (known) |
| `grounding.py` | 323 | "Never invent personal facts" prompt + trap refusal | Hardcodes a personal identity (§3) |
| `dashboard.py` | 324 | Localhost dashboard (127.0.0.1), token auth, rate limit, POST /command | Token `None` ⇒ open endpoint (tests only) |
| `sync.py` | 306 | Manual sync-file export/import/merge | Plaintext JSON, `app`-tag check only |
| `voiceprint.py` | 248 | Speaker verification (ECAPA-style embedding), EXPERIMENTAL | Docstring: "EXPERIMENTAL" (line 1) |
| `train.py` | 213 | Train/PNR status (RailwayAPI key; confirmtkt API 404) | Needs `train_key.txt` |
| `routine.py` | 199 | Routine learning (pattern extraction) | APK mirror: `RoutinePattern.kt` |
| `knowledge.py` | 197 | Profile/knowledge loading (profile → repo-local → example) | P0.3 loader, done in 3.8.1 |
| `sms_expenses.py` | 196 | Bank/UPI SMS → pending expense (debits only, OTPs rejected) | Review-before-apply |
| `deadlines.py` | 186 | Deadlines + exam countdown | — |
| `gmail.py` | 179 | Gmail via IMAP + app password (unread count, latest) | Plaintext creds file, gitignored |
| `quiz.py` | 178 | Quiz engine over 18 banks × 50 questions | — |
| `vad.py` | 175 | Real voice-activity detection (webrtcvad) for continuous listening | — |
| `llm_eval.py` | 174 | 60-prompt eval harness (41 fact / 6 open / 13 trap) | No `evals/` folder |
| `telegram_bot.py` | 168 | Telegram polling bot, text only | Token from env/file; voice notes unsupported |
| `latency.py` | 158 | Per-stage timing, `--benchmark` harness | — |
| `config.py` | 132 | Config load (profile → local → example) + env overrides | Defaults still hardcode a name/city (§3) |
| `privacy.py` | 128 | Log scrubbing (passwords/PINs/OTPs/secrets) | Good; see §3 |
| `expenses.py` | 128 | Expense store | JSON file |
| `conversation.py` | 127 | Multi-turn context ("usko", "wahi wala", repeat) | Keyword-based, not LLM |
| `offline.py` | 126 | Vosk offline recogniser | Needs model download |
| `sms_autopilot.py` | 123 | Bank-SMS autopilot — **code path only, no call site** | Opt-in file, OFF by default (§3) |
| `contacts.py` | 115 | Contacts store | — |
| `study.py` | 120 | Study mode / Pomodoro | — |
| `piper_tts.py` | 109 | Piper Hindi TTS | Needs ~63 MB voice + espeak-ng |
| `habits.py` | 106 | Habit tracker | — |
| `hud.py` | 97 | Tkinter HUD dashboard window | Windows only |
| `ocr.py` | 95 | Photo OCR (Tesseract, laptop) | Needs tesseract binary |
| `gemini.py` | 93 | Optional Gemini fallback (opt-in, own key) | — |
| `youtube_stats.py` | 94 | YouTube channel stats (API key) | — |
| `alarms.py` | 92 | Alarms | In-memory scheduler thread |
| `nudges.py` | 92 | Proactive nudges | — |
| `suggest.py` | 77 | "Did you mean?" suggestions (difflib) | — |
| `voice_text.py` | 65 | Voice↔text helpers | — |
| `diary.py` | 53 | Daily diary | — |
| `sos.py` | 82 | Emergency contact + SOS message builder | Real SMS only via Termux on phone |
| `fall_detect.py` | 181 | Fall-detection **prototype on synthetic samples only** | Docstring lines 4–5: no real sensor in VM |
| `logging_config.py` | 20 | Rotating log (1 MB × 3) | — |
| `utils.py` | 40 | `safe_calculate` (guarded `eval`), `extract_topic` | Duplicated in android file |
| `__init__.py` | 4 | `__version__ = "3.8.1"`, `__author__ = "Alex Sharma"` | Author hardcoding (§3) |

### 2.3 Module inventory — Termux (`android/`)

| File | Size / lines | Responsibility |
|---|---|---|
| `peter_android.py` | 515,929 bytes / 11,685 lines | Whole phone assistant: 108 `@command` handlers, own router, own 3-language strings, own dashboard server (port 8765), own sync, PIN (SHA-256), UPI payee flow, SMS parsing, battery/wallpaper/Termux APIs |
| `requirements.txt` | — | Phone deps (incl. `audioop-lts` / `standard-aifc` for Python ≥ 3.13) |
| `boot/peter-boot.sh` | — | Termux:Boot autostart |
| `scripts/record_hotword_samples.sh` | — | Hotword sample recording |
| `shortcuts/` | — | Home-screen shortcuts + icons (base64) |

### 2.4 Module inventory — APK (`android-app/`, Kotlin, 24 files, 3,165 lines)

| File | Lines | Responsibility |
|---|---|---|
| `MainActivity.kt` | 640 | Chat UI, tap-to-talk, token field, status, dashboard client |
| `PeterListeningService.kt` | 196 | Foreground mic service |
| `VisionActivity.kt` | 202 | Photo OCR screen |
| `MlKitOcr.kt` | 202 | ML Kit OCR **via reflection**; `Unavailable` fallback |
| `PeterNotifications.kt` | 187 | Notification channels (4) |
| `SmsExpenseParser.kt` | 179 | Bank-SMS → pending expense (mirrors `peter/sms_expenses.py`) |
| `OnnxWakeWordDetector.kt` | 172 | On-device "Hey Peter" (ONNX Runtime) |
| `WakeWordFramer.kt` | 154 | Audio framing for wake word |
| `SmsReviewActivity.kt` | 151 | Pending-expense review screen |
| `RoutinePattern.kt` | 152 | Nudge pattern parsing (mirrors `peter/routine.py`) |
| `AlarmScheduler.kt` / `AlarmStore.kt` | 141 / 108 | Alarms |
| `NudgeScheduler.kt` / `NudgeStore.kt` | 110 / 75 | Routine nudges |
| `PeterClient.kt` | 82 | HTTP client to Termux dashboard |
| `PendingExpenseStore.kt` | 91 | Pending-expense store |
| `SmsReceiver.kt` | 53 | SMS broadcast receiver |
| `BatteryReceiver.kt` | 54 | Battery alerts |
| `AlarmReceiver.kt` / `BootReceiver.kt` | 48 / 20 | Alarm firing, boot restart |
| `NudgeSync.kt` | 43 | Nudge sync with Termux side |
| `ChatAdapter.kt` / `WakeWordSettings.kt` / `WakeWordFramer.kt` | 44 / 61 / 154 | UI adapter, wake-word settings, framing |

Build: AGP 8.5.0, Kotlin 1.9.24, compileSdk 34, minSdk 26, targetSdk 34 (`android-app/app/build.gradle.kts`).
Deps: `onnxruntime-android:1.20.0`, `com.google.mlkit:text-recognition:16.0.1`,
`text-recognition-devanagari:16.0.1`. No other third-party libraries. Manual pipeline:
`android-app/tools/build-manual.sh` (dexes the ONNX AAR by hand; cannot merge ML Kit, so the
manual APK has no OCR — asserted by `scripts/apk_smoke.py`). APK is gitignored; zero GitHub Releases.

### 2.5 Dependencies (pinned, as shipped)

**Runtime (laptop, `pyproject.toml` + `requirements.txt`):**
SpeechRecognition 3.10.4, pyttsx3 2.90, wikipedia 1.4.0, pyjokes 0.6.0, pyautogui 0.9.54,
requests 2.31.0, psutil 5.9.8, webrtcvad 2.0.10, screen-brightness-control 0.24.0, pygetwindow 0.0.9.
`requires-python = ">=3.10"`. **Optional (commented out in requirements):** vosk, llama-cpp-python,
pypdf, gTTS, openwakeword, onnxruntime, piper-tts, numpy, audioop-lts + standard-aifc (Python ≥ 3.13).
**Dev:** pytest 8.3.4, ruff 0.6.9 (`requirements-dev.txt`). Ruff is configured (`pyproject.toml`,
line-length 100) but nothing runs it — no CI.

**Stale-dependency note:** all pinned versions are 2023–2024-era. SpeechRecognition 3.10.4 imports
`audioop`/`aifc`, removed in Python 3.13 — on Python 3.13+ (Termux ships 3.14) it only works via
the `audioop-lts`/`standard-aifc` backports (`android/requirements.txt`). `webrtcvad` 2.0.10 is
unmaintained. No Dependabot / Renovate / vulnerability scanning exists (no CI at all).

### 2.6 State files (the 20+ JSON files Phase 1 must consolidate)

Local-only, gitignored, one file per concern, no schema versioning, no migrations:
`memory.json`, `history.json`, `schedules.json`, `expenses.json`, `deadlines.json`, `contacts.json`,
`study.json`, `habits.json`, `alarms.json`, `timetable.json`, `payees.json`, `routine_patterns.json`,
`routine_learning.json`, `sms_autopilot.json`, `my_train.json`, `emergency_contact.json`,
`voiceprint.json`, `secondbrain.db` (SQLite FTS5 — the only database), `peter-sync.json`,
`dashboard_token`, plus credential files `telegram_token.txt`, `train_key.txt`, `youtube_key.txt`,
`gemini_key.txt`, `gmail_creds.json`. Shipped templates (placeholders only, verified 3.8.1):
`knowledge.json`, `config.json`, `knowledge.example.json`, `config.example.json`,
`contacts.example.json`, `my_train.example.json`, `timetable.example.json`.

## 3. Feature inventory

Status: **Completed** = implemented and tested in this repo · **Incomplete** = partial, or shipped
below the bar · **Missing** = in the tracker but absent from the repo · **Broken** = code present
but failing, outdated, or contradicting the docs. "Evidence" is a file:line or a measured result.

### 3.1 Completed

| Feature | Evidence |
|---|---|
| 124 laptop voice commands | `peter/skills.py:142-163` registry; `len(COMMANDS)==124` at runtime; CHANGELOG 3.8.0 |
| 25 extra offline commands | `peter/extras.py` (19 `EXTRA_COMMANDS` + 6 priority); `tests/test_v38d.py` |
| 108 Termux/phone commands | `android/peter_android.py`, 108 `@command` decorators |
| 3-language replies (Hindi/English/Bhojpuri) | `peter/strings.py` (1,220 lines); android file lines ~300–1400 |
| Wake word "Hey Peter" (OpenWakeWord, shipped model) | `peter/hotword.py`; `models/hey-peter.onnx` (+ `.b64`); APK `OnnxWakeWordDetector.kt` |
| VAD + offline STT + multi-engine TTS | `peter/vad.py`, `peter/offline.py` (Vosk), `peter/piper_tts.py`, `peter/speech.py` |
| Local LLM brain (Qwen2.5-1.5B, llama.cpp) | `peter/llm.py:31-50`; lazy load; 0.5B fallback; `scripts/bench_llm.py` |
| Gemini opt-in fallback | `peter/gemini.py`; `main.py --gemini` |
| Grounding / anti-hallucination (traps refused) | `peter/grounding.py`; 60-prompt harness `tests/data/llm_eval_prompts.json` (41 fact / 6 open / 13 trap); README reports 43/60, 0 invented personal facts |
| 6-tool multi-tool function calling, 18/18 value-exact (100%) | `peter/function_calling.py:229-236` (`MULTI_TOOL_TOOLS`); README line 77; `tests/test_v37a.py:479-504` |
| Second brain: FTS5 text search over own files | `peter/secondbrain.py` (SQLite FTS5, BM25); PDFs via optional pypdf (`:113`) |
| Quiz: 18 banks × 50 questions | `quiz/*.json` (900 verified); `peter/quiz.py` |
| Expenses / deadlines / habits / diary / study / exam countdown | `peter/expenses.py`, `deadlines.py`, `habits.py`, `diary.py`, `study.py` |
| Alarms / timers / reminders / schedules | `peter/alarms.py`; `assistant.py:530-581` scheduler thread |
| SMS expense parsing → pending review (debits only, OTPs rejected) | `peter/sms_expenses.py`; APK `SmsExpenseParser.kt` (163 JVM tests pass) + `SmsReviewActivity.kt` |
| SOS contact + message builder | `peter/sos.py:74` |
| Routine nudges (APK v3, pattern-based) | `android-app/.../RoutinePattern.kt` (18 JVM tests pass); `peter/routine.py` |
| Battery announcements + low-battery alerts | `peter_android.py` battery handlers; `BatteryReceiver.kt` |
| Dashboard: localhost-only, token auth, rate limit | `peter/dashboard.py:190-316`; token 0600 (`:63-88`), constant-time compare (`:91`), 429 limiting |
| Telegram text bot (polling) | `peter/telegram_bot.py`; voice notes explicitly unsupported |
| Gmail unread count + latest mail (IMAP app password) | `peter/gmail.py:35-136` |
| Train/PNR via RailwayAPI key | `peter/train.py:38-42` |
| YouTube channel stats | `peter/youtube_stats.py` |
| Manual sync export/import (file moved by hand) | `main.py:125-173`; `peter/sync.py` |
| Latency instrumentation + `--benchmark` | `peter/latency.py`; `main.py --benchmark` |
| Log scrubbing (passwords/PINs/OTPs/secrets) | `peter/privacy.py:43-124` |
| Per-user profile loader (P0.3) | `peter/config.py`, `peter/knowledge.py` — profile → repo-local → example |
| Privacy sanitisation of shipped data files (Phase 0) | v3.8.1, commit `9a724115`; `knowledge.json`/`config.json` are placeholder templates (verified) |
| APK manual build pipeline + smoke suite | `android-app/tools/build-manual.sh`; `scripts/apk_smoke.py` (package, permissions, signature, zipalign, ONNX bundled, ML Kit absent by design) |
| "Did you mean?" + 3-step error recovery | `peter/suggest.py`; `assistant.py:641-654, 754-770` |
| Multi-turn follow-ups ("aur batao", repeat, "usko") | `peter/conversation.py`; `assistant.py:688-716` |
| UPI: prefilled `upi://` link only; PIN never handled | `android/peter_android.py:343-347` (strings); handler opens the UPI app, Peter never sends money |

### 3.2 Incomplete (partial — do not present as finished)

| Feature | What is missing / below the bar | Evidence |
|---|---|---|
| 8-tool function calling | 21/27 (78%) on the 8-tool configs; **does not ship**; `remember`/`add_reminder` refused in multi-tool prompt because the model gets free-text args wrong | `peter/function_calling.py:63-67`; README line 77; CHANGELOG 3.8.0 "Not shipped" |
| Bank-SMS autopilot | Pure code path only (`peter/sms_autopilot.py:1`); **no call site anywhere** — verified by grep: zero references outside its own file; phone wiring pending | `peter/sms_autopilot.py`; `docs/v38-new-features.md` §4; CHANGELOG 3.8.0 |
| ML Kit OCR (APK) | Works only in a Gradle build; manual-pipeline APK reports `Unavailable` (reflection fallback); never verified on a real phone | `MlKitOcr.kt:19-29,71-72`; `apk_smoke.py` docstring |
| Bhojpuri TTS | Hindi-voice workaround only (Roman Bhojpuri spoken via Hindi voice); no native Bhojpuri voice path | Tracker 2E.30 / XQ.5; `peter/strings.py` Bhojpuri table is text, not voice |
| Wake-word accuracy | Trained on TTS audio; false-triggers on "peter pan"; retrain needs the user's voice recordings | `docs/hotword-retrain-checklist.md`; `peter/voiceprint.py:44` |
| Voiceprint / speaker verification | EXPERIMENTAL; embedding backend injectable; threshold is a community operating point; explicitly **not** the real protection (PIN is) | `peter/voiceprint.py:1,44` |
| Real-time / cross-device sync | Manual file export/import only; plaintext; no encryption, no live sync | `peter/sync.py`; `main.py:125-173` |
| Long-term memory | FTS5 keyword search only; no embeddings, no vector search, no TTL/conflict/supersede schema, no duplicate detection | `peter/secondbrain.py`; tracker 2B.13–2B.14 |
| Evals | 60 prompts only (`tests/data/llm_eval_prompts.json`); no `evals/` folder, no 200-prompt set, no grounding traps beyond the 13, no latency/battery in evals, no committed eval reports | `ls: evals: No such file`; `peter/llm_eval.py` |
| Fall detection | Prototype on **synthetic** accelerometer samples only; no real sensor, no real SOS trigger path | `peter/fall_detect.py:4-5,63-64`; `docs/v38-new-features.md` §5 |
| Train live status | confirmtkt public API returns 404; RailwayAPI path needs a key the user must supply | `peter/train.py:8,38-42` |
| Multi-user product | No setup wizard, no per-user profiles beyond the file loader; defaults still hardcode a name + city | `peter/config.py:24-30` (`user_name: "Alex"`, `default_city: "Example City"`); no wizard code anywhere |
| PIN | Android-only, unsalted SHA-256; no laptop PIN; no Argon2, no lockout, no session timeout | `android/peter_android.py:2269-2281`; §4 S-01 |
| Confirmations | One-turn pending tool call, plain "yes"/"no" word match; **no nonce**, no replay protection | `assistant.py:65,667-676` |
| Dashboard | No TLS (localhost-only mitigates), no token rotation, no ephemeral tokens | `peter/dashboard.py:303-316` |
| Scheduler | In-memory thread (`assistant.py:530-581`); does not survive restarts | No persistence of fired state |
| Idempotency | None — a retried expense/reminder can duplicate | Grep: no idempotency keys anywhere |
| Audit log / privacy dashboard / backup | Absent (log rotation only, `peter/logging_config.py:13`) | — |
| Prompt-injection defence | Absent — SMS/email/web/document content is not marked untrusted anywhere | Grep: no injection handling in `peter/llm.py`, `peter/grounding.py` |
| CI / packaging / distribution | No `.github/`; no pipx entry point packaging; no installer; no Docker; no signed releases; APK gitignored | `ls: .github: No such file`; `pyproject.toml` has only `peter = "main:main"` |
| Docs shape | README 537 lines (target ~150), CHANGELOG 788 lines at repo root (target: `docs/`); no `docs/architecture.md`, no `docs/adr/` | Tracker 2G.36–2G.37 |

### 3.3 Missing (in the tracker, absent from the repo)

Agent loop / planner-executor-verifier (1B.1, 2C.15, 3A.2); 30+ tools (1B.2); vector memory
(1B.3, 3A.3); cloud-model routing with opt-in (1B.4, 3A.1, G3); context understanding beyond
keyword follow-ups (1B.5); real Hinglish/code-mixing (1B.6); streaming STT/TTS + barge-in +
sub-300 ms first audio (1C.3–1C.4, 2E.26–2E.28); on-device Whisper/IndicWhisper multilingual
(1C.2); Accessibility Service app control (1D.1); screen understanding from screenshots (1D.2,
3B.7); Calendar/Contacts/Email/Drive integrations (1D.3); battery optimisation measurement
(1D.5); audit log + undo (1E.1); prompt-injection defence (1E.2); voice-print-gated UPI/SMS/calls
(1E.3); privacy dashboard (1E.5); public benchmark + assistant comparison + beta programme +
failure tracker (1F.1–1F.4); plugin/skill system + marketplace (1G.1, 3H.58); smart-home /
wearable / car (1G.2 — explicitly out of scope N5, groundwork only); desktop control, browser
automation, file intelligence, coding agent, task-automation builder, self-verification (3B.6–
3B.12); multi-agent system — 10 specialised agents (3A.4, AD.1); advanced reasoning engine
(3A.5); cross-device sync/control/clipboard/notifications/camera-as-vision/device-health/offline
LAN/secure pairing (3D.21–3D.28); proactive planner, reminder engine, routine learning beyond
patterns, context awareness, predictive suggestions, knowledge assistant, goal tracking
(3E.29–3E.35); zero-trust permissions, encrypted memory/secrets, malware analysis (honest static
scope), dangerous-command approval, backup/recovery, redaction, plugin sandboxing, emergency stop
(3F.36–3F.45); developer/cybersecurity agents (3G.46–3G.55, several blocked B9); professional
dashboards, agent activity panel, model selector, memory dashboard, analytics (3H.56–3H.65);
Windows/Android compatibility testing, regression testing, crash recovery, network-failure
handling, rate-limit management, quality evals, success-rate tracking (3I.66–3I.75); structured
logging (AD.8); config validation (AD.9); offline + performance tests (AD.10–AD.11); memory
import/export (AD.3); plugin manifest/isolation/versioning + testing framework + dev docs
(AD.4–AD.5); code of conduct / security policy / PR templates (AD.6 — CONTRIBUTING.md exists);
Docker image (AD.13 / 2F.35); signed APK releases + auto-update (AD.14 / 2F.32, 2F.34).

### 3.4 Broken / failing / contradicting docs

| Item | Status | Evidence |
|---|---|---|
| `test_speed_and_cricket_live_android` | Flaky — live network test; failed run 1, passed run 2 | `tests/test_android.py:682-688`; `peter_android.py:8939-8961` (Cloudflare speed URL + `ping 8.8.8.8`) |
| Second-brain PDF tests | Fail when optional `pypdf` is absent (env gap, not code); pass with it installed | `tests/test_v36a.py:853,864`; verified §1.3 |
| Confirmtkt train API | 404 — live train lookup via that path is dead | `peter/train.py:8` |
| Stale `.pytest_cache/v/cache/lastfailed` | Lists 9 failures from an older run; none reproduce now | Cache file; §1.3 |
| README/CHANGELOG test counts | "893 passed + 3 skipped" is environment-dependent (see §1.3); not reproducible from a bare checkout | `CHANGELOG.md` 3.8.1 entry |
| `docs/phone-test-v1.md` | Written for APK v1, patched with v3 notes; the checklist has **never been executed** — APK never verified on a real phone | Doc header; tracker B5 / 1D.4 |
| Gradle build | Blocked in this VM (no Android SDK/Gradle on PATH); only the manual pipeline runs here | §1.2; CHANGELOG 3.8.0 "Not shipped" |
| 7B phone model | Not viable on 6 GB RAM — documented, do not attempt | Tracker N2 |
| `peter_android.py` vs `peter/` drift | Two implementations of the same features can (and do) disagree; e.g. PIN exists only in the Android file, `safe_calculate` is duplicated, string tables are duplicated | §4 T-01–T-03 |

## 4. Security findings + technical debt (audit item G1)

### 4.1 Security findings

| ID | Finding | Evidence | Severity / note |
|---|---|---|---|
| S-01 | **PIN stored as unsalted SHA-256.** A 4–6 digit PIN has ~10⁴–10⁶ possibilities; an unsalted fast hash is offline-brute-forceable in seconds if the config leaks. No Argon2, no salt. | `android/peter_android.py:2269-2281` (`pin_sha256`, `config.get("pin_sha256")`) | High — fix in Phase 1 (tracker 2D.20) |
| S-02 | No PIN on the laptop path at all; voiceprint is EXPERIMENTAL and is **not** required for UPI/SMS/calls. Voice alone must never authorise financial/sensitive actions (G12) — currently only the UPI design (app opens, PIN entered in the bank app) enforces this. | `peter/voiceprint.py:1`; `assistant.py:415` (`check_speaker`); `skills.py:1625,1658` (gates contact-number readout + expense delete only) | Medium |
| S-03 | Dashboard POST /command is **open when `token` is `None`** (`dashboard.py:206-207`); the real Assistant always passes a token, but the unauthenticated code path exists and is reachable by any local process if a caller forgets the token. Same pattern duplicated in the Android file. | `peter/dashboard.py:190-260`; `android/peter_android.py:6288-6360` | Medium — fail closed in Phase 1 |
| S-04 | Dashboard has no TLS and no token rotation/expiry. Localhost-only binding mitigates network exposure, but any local process or another user on a shared machine can reach it with the token. | `peter/dashboard.py:303-316` | Low–Medium (tracker 2D.22) |
| S-05 | Sync file is plaintext JSON; integrity is only an `app`-tag string check. Anyone who obtains the file reads memory, expenses, deadlines, habits, alarms. | `peter/sync.py:62-72,142-151` | Medium (tracker 3F.37 / S5.13) |
| S-06 | Credentials at rest are plaintext local files (Gmail app password, Telegram token, train/YouTube/Gemini keys, dashboard token). Files are 0600 and gitignored — the mitigation is file permissions only; there is no encrypted secret store. | `peter/gmail.py:30-57`; `peter/telegram_bot.py:31-43`; `peter/dashboard.py:54` | Medium (tracker G11 / S5.13) |
| S-07 | **No confirmation replay protection.** A pending tool call is confirmed by the literal words "yes"/"confirm" within one turn, with no nonce and no binding to the original request. | `assistant.py:65,667-676` | Medium (tracker 2D.21 / XQ.3) |
| S-08 | No prompt-injection defence. Content from SMS, email, web pages and documents is fed to the LLM/grounding path with no untrusted-content marking; hidden instructions in a message could be acted on. | `peter/llm.py`; `peter/grounding.py`; `peter/gmail.py` | Medium (tracker 1E.2 / G13 / S5.2) |
| S-09 | `history.json` records (almost) every spoken command in plaintext, locally. Password checks are excluded (`assistant.py:683-686`), but anything else the user says — names, amounts, places — is persisted. | `assistant.py:683-686`; `peter/features.py` (`append_history`) | Low — local-only, gitignored; disclose in privacy docs |
| S-10 | SOS sends a real SMS and is **not PIN-gated by design** (documented). Acceptable only because it is explicit and user-triggered; must stay that way and be disclosed. | `peter/sos.py`; tracker note in MEMORY (not in repo) | Low — design choice, keep disclosed |
| S-11 | `os.system()` used for lock/shutdown with fixed strings (`skills.py:1209,1271`). Fixed strings make injection impossible today, but the call is still the wrong primitive and the tracker requires `subprocess`. | `peter/skills.py:1209,1271` | Low (tracker 2A.3) |
| S-12 | `eval()` on arithmetic in two places. Guarded (regex allowlist `^[\d\s\+\-\*\/\(\)\.\%]+$`, 100-char cap, `**` rejected, `__builtins__` removed — `peter/utils.py:8-30`), so the practical risk is low; the problem is the **duplication** and the pattern itself. | `peter/utils.py:30`; `android/peter_android.py:1908` | Low — replace with a parser in Phase 1 |
| S-13 | 154× `except Exception` (59 in `android/peter_android.py` alone, 22 in `skills.py`, 21 in `speech.py`). Broad catches hide failures — e.g. the dashboard swallows handler exceptions (`dashboard.py`, 500 without detail, which is correct for the client but the handler already logs) and the assistant's handler catch (`assistant.py:772-776`) turns every bug into "went wrong". No per-tool error contract exists. | Grep counts §1; `assistant.py:772-776` | Medium (tracker 2A.4) |
| S-14 | No audit log of consequential actions (no who/what/when record, no undo). The existing log is free-form text with rotation. | `peter/logging_config.py:13`; tracker 1E.1 / S5.1 | Medium |
| S-15 | Pinned dependencies are 2023–2024-era with no vulnerability scanning and no CI to run it. | §2.5; no `.github/` | Low–Medium (tracker 2G.42) |
| S-16 | Local-only `my_info_private.json` in this working copy still contains personal data (it is gitignored and was never pushed — verified absent from the repo manifests). It must never be copied into the repo or a sync file; Phase 1 should move such data under `~/.peter/profile/` and document the rule. | File present locally, gitignored (`.gitignore`); no values quoted here | Medium — process, not code |
| S-17 | APK requests sensitive permissions (RECEIVE_SMS, CAMERA, RECORD_AUDIO, FOREGROUND_SERVICE_MICROPHONE). Each is justified by a feature, but there is no runtime permission audit and no user-facing permission rationale in the app beyond the feature itself. | `android-app/app/src/main/AndroidManifest.xml`; `scripts/apk_smoke.py` (9-permission set asserted) | Low — keep permission-gated (rule 12) |

**What is already good (do not regress):** dashboard binds 127.0.0.1 only with a 0600 per-install
token, constant-time comparison and per-second rate limiting (`peter/dashboard.py:49-91,190-260`);
log scrubbing redacts PINs/passwords/OTPs/secrets (`peter/privacy.py`); UPI never touches the PIN
(`android/peter_android.py:347`); SMS autopilot refuses credits and OTPs by construction
(`peter/sms_autopilot.py`); sync import validates shape (`peter/sync.py:142-151`); `safe_calculate`
rejects `**` (DoS via giant ints) and normalises overflow/div-zero to ValueError
(`peter/utils.py:14-30`); no `shell=True` anywhere; no bare `except:` anywhere (verified: 0).

### 4.2 Technical debt

| ID | Debt | Evidence |
|---|---|---|
| T-01 | **The fork:** `android/peter_android.py` (11,685 lines) re-implements the laptop assistant instead of sharing it. 109 of `skills.py`'s 132 function names also exist in the Android file; 78 of `extras.py`'s 79 do. The Android file imports nothing from `peter/`. Every fix lands twice or drifts. | AST comparison §2.1; `android/peter_android.py:51-60` imports |
| T-02 | Duplicated dashboard server: `peter/dashboard.py` vs `android/peter_android.py:6120-6400` (same token logic, same rate limit, same 500-swallowing). | Both files |
| T-03 | Duplicated strings (3 languages × 2 codebases), duplicated `safe_calculate`/`eval`, duplicated grounding/knowledge loading, duplicated SMS parsing (`peter/sms_expenses.py` vs `SmsExpenseParser.kt` — three implementations), duplicated routine patterns (`peter/routine.py` vs `RoutinePattern.kt`). | §2.2–2.4 |
| T-04 | 20+ JSON state files, no schema versions, no migrations, no transactions. | §2.6 |
| T-05 | Keyword first-match router with no confidence score, no clarification on ambiguity, no per-tool permissions. Order of `COMMANDS` decides everything; a new keyword can shadow an old one silently. | `peter/skills.py:157-163`; `assistant.py:747` |
| T-06 | Test layout: 17 versioned `test_v3*.py` files + 3 Android files, flat in `tests/`; no `tests/tools/`, `tests/llm/`, `tests/memory/` grouping. 12,799 lines of tests, mostly happy-path. | `tests/` listing |
| T-07 | No CI, no `evals/` folder, no coverage gate, no eval gate. Ruff configured but never run automatically. | No `.github/`; §2.5 |
| T-08 | README 537 lines (target ~150); CHANGELOG 788 lines at repo root (target `docs/`); no `docs/architecture.md`, no ADRs. | Tracker 2G.36–2G.37 |
| T-09 | `pyproject.toml`: author still hardcodes a personal name; no pipx/entry-point packaging, no `[project.urls]`, no classifiers; `requires-python >=3.10` but Python 3.13+ needs backports that are only documented in `android/requirements.txt`. | `pyproject.toml`; `peter/__init__.py:4` |
| T-10 | Test suite needs packages that `requirements-dev.txt` does not declare (numpy, pypdf for full pass; webrtcvad/PIL/openwakeword to avoid skips). A bare checkout cannot run the suite green. | §1.3 |
| T-11 | Build artifacts live in the working copy (`android-app/app/build/` — compiled classes, `aligned.apk`, `base.apk`, ONNX AAR, debug keystore). Gitignored, but they bloat the working copy and the debug keystore must never be mistaken for a release key. | `android-app/app/build/manual/` listing |
| T-12 | No structured logging (free-form `log.info`/`log.exception` + prints); no config validation on load. | Tracker AD.8, AD.9 |
| T-13 | Hardcoded personal traces remain in code/docs/tests (see §4.3) — the Phase 0 caveat. These are not secrets (no keys/PNRs), but they violate design rules D1–D6 and must be removed in Phase 1. | §4.3 |

### 4.3 Remaining hardcoded personal traces (Phase 1 scope, tracker P0.7)

Counted in source only (excluding `docs/v40-tracker.md` and `CHANGELOG.md` history entries):
**99 occurrences of the name across `peter/*.py` + `android/peter_android.py` + `main.py`.**

| Location | Traces |
|---|---|
| `peter/config.py:24-30` | `DEFAULTS`: `user_name`, `default_city: "Example City"` — the live defaults |
| `peter/__init__.py:4` | `__author__ = "Alex Sharma"`; `pyproject.toml` `authors` same |
| `peter/grounding.py:44-48` | System prompt: "helpful personal voice assistant for Alex, a BCA …"; `answer_about_user` function name; `strings.py:57,438,819` "dont_know_about_user" keys in all 3 languages |
| `peter/llm.py` (15), `peter/secondbrain.py` (4, incl. "Alex's own files" docstring), `peter/knowledge.py` (4), `peter/routine.py` (5), `peter/assistant.py` (7) | Function names (`about_user`), docstrings, comments, prompt text |
| `android/peter_android.py` (19) | `about_user`, `@alex_bot` references, docstrings |
| `README.md:89,123,181,217` | "about Alex" eval traps, "@alex_bot — NOT your existing bot", "Weather in Example Town", "Directions to Example Town" examples |
| `tests/` | `test_skills.py:62` **asserts** `cfg.user_name == "Alex"` (test encodes the hardcoded default — must change with the code); eval trap prompts `tests/data/llm_eval_prompts.json` ids 47–48, 51–60 use the name as the trap subject; `test_v33.py:347`, `test_v34.py:212,453-455`, `test_sync.py:33,45`, `test_android.py:28,164-175,204-206,510,624`, `test_v38h.py:548`, `test_features.py:353,539` |
| `.gitignore`, `peter/dashboard.py:67`, `peter/telegram_bot.py:11`, `peter/train.py:18`, `peter/privacy.py` comments | Comments referencing the owner ("his real PNR", "Alex's routine", "so Alex can paste it") |

None of these are secrets. The data files are clean (3.8.1 verified). The fix is Phase 1 work
(1A.3 / F1.4): generic defaults + first-run setup wizard + per-user profiles (D1–D6), with the
sample user "Alex" in tests/docs.

## 5. Prioritised implementation checklist (Section 18 phase order)

Legend: tracker row → canonical build ref. `[ ]` pending · `[B]` blocked on user/third party (need
stated in the tracker) · `[!]` out of scope by instruction. Every row below already exists in
`docs/v40-tracker.md`; nothing here adds scope, and nothing in the tracker is dropped. Where the
same work appears in more than one part it is built **once** and marked done against every part.

### Phase 1 — Foundation (M3; ships in 4.0.0 with Phase 2)

| # | Tracker row → build | Work |
|---|---|---|
| 1.1 | 1A.3 → F1.4; D1–D6; P0.7 remainder | Remove all hardcoded personal traces (§4.3); generic defaults; first-run setup wizard; per-user local profiles; sample user "Alex" everywhere |
| 1.2 | 1A.1 → F1.1 | Split `android/peter_android.py` (11,685 lines) into small modules |
| 1.3 | 1A.2 → F1.2; 2A.5 → F1.3 | One shared core engine for laptop / Termux / APK; Kotlin app only, Termux script → `legacy/` |
| 1.4 | 2A.1 → F1.9; XQ.1 → F1.9 | Replace `skills.py` (2,473 lines) + keyword-order router with declarative tool schemas + confidence-based router |
| 1.5 | 2A.2 → F1.8; G2; G15 | 20+ JSON state files → one `peter.db` (SQLite, WAL, migrations that **preserve existing data**, proper transactions) |
| 1.6 | 2B.12 → F1.10 | `peter/tools/`: one tool = one file + schema + tests + declared permissions |
| 1.7 | 2B.13 → F1.18; G6; G7; AD.3 | Memory schema: source, confidence, TTL, supersede/conflict resolution, retrieval top-k, duplicate detection, import/export; categories per G6 |
| 1.8 | 2B.14 → F1.19 | Embedding + FTS hybrid retrieval (generalise the second brain) |
| 1.9 | 2B.10 → F1.16; XQ.2 → F1.16 | GBNF grammar auto-generated from tool schemas (unblocks the 8-tool config) |
| 1.10 | 2B.11 → F1.17 | Provider adapters: retry, backoff, circuit breaker, secondary provider, health status |
| 1.11 | 2B.8 → F1.14; AD.12; G17 | `evals/` folder: 200 prompts, value-exact scoring, grounding traps, latency, battery-consumption measurement; reports committed |
| 1.12 | 2B.9 → F1.15; G21 | Per-turn trace log (query → route → confidence → args → grounding → latency, replayable); follow-up questions + progress reporting + execution history |
| 1.13 | 2B.7 → F1.7; 1A.5 → F1.7 | GitHub Actions CI: ruff + pytest + coverage gate + eval gate **[B]** App cannot push `.github/workflows/` — file prepared locally, needs browser route or user |
| 1.14 | 2A.6 → F1.13 | 17 `test_v3*.py` files → `tests/tools/`, `tests/llm/`, `tests/memory/` (+ Android tests grouped) |
| 1.15 | 2A.3 → F1.11 | `os.system` shutdown/lock → `subprocess` with proper args (S-11) |
| 1.16 | 2A.4 → F1.12 | Broad `except Exception` (154×) → typed exceptions, per-tool error contract (S-13) |
| 1.17 | AD.8 → LOG | Structured logging: one format everywhere, no ad-hoc prints |
| 1.18 | AD.9 → CFG | Configuration validation on load, clear errors |
| 1.19 | AD.10 → TEST-OFF; AD.11 → TEST-PERF | Offline tests (suite runs with no network); performance tests (latency/throughput budgets enforced in CI) |
| 1.20 | 1A.4 → F1.5 + F1.6; 2F.31 → F1.5; 2F.33 → F1.6; 3I.75 → F1.6 | `pyproject.toml` fixes + `pipx install peter-assistant` + one-click installer (Inno Setup / MSI with PyAudio wheel) |
| 1.21 | 2G.41 → F1.21 | Version support matrix in one place ("3.11–3.12 supported, 3.13+ with patch") |
| 1.22 | 2G.42 → F1.22 | Dependency updates (SpeechRecognition, pyjokes, wikipedia, pyttsx3) or replacements (S-15) |
| 1.23 | 2G.36 → E7.6; 2G.37 → E7.7 | README to ~150 lines; changelog into `docs/`; `docs/architecture.md` + `docs/adr/` (why SQLite, why local model, why GBNF) |
| 1.24 | 1E.1 → S5.1; 3F.41 → S5.1 | Audit log for every consequential action + undo where possible (S-14) |
| 1.25 | 2D.20 → S5.4 | PIN hashed with Argon2 (never plaintext/SHA-256), unlock session timeout (S-01) |
| 1.26 | 2D.21 → S5.5; XQ.3 → S5.5 | Confirmation replay-proof: nonce + 1-turn window (S-07) |
| 1.27 | 2D.22 → S5.6; XQ.4 → S5.6 | Dashboard: ephemeral tokens + `--token-rotate`, optional TLS for LAN; fail closed when token is absent (S-03, S-04) |
| 1.28 | 2D.23 → S5.7 | Durable scheduler surviving restarts |
| 1.29 | 2D.24 → S5.8 | Idempotency keys (no duplicate expense/reminder on retry) |
| 1.30 | 2D.25 → S5.9 | Graceful degradation matrix (model missing, net down, mic busy) |
| 1.31 | 1E.2 → S5.2; 3F.38 → S5.2; G13 | Prompt-injection defence: instructions in SMS/email/websites/documents are untrusted (S-08) |
| 1.32 | 1E.5 → S5.10 | Privacy dashboard |
| 1.33 | G1 → M2 | This inventory (done — this document) |
| 1.34 | 2G.39 → P0.1; 2G.40 → P0.2; 1A.6 → P0.2 | Confirm `knowledge.example.json` / `config.example.json` fully generic and synced with README's settings (done in 3.8.1; re-verify after 1.1) |
| 1.35 | G11 → S5.13; 3F.37 → S5.13 | Secure API-key storage / encrypted personal memory and secrets (S-05, S-06) |

### Phase 2 — AI Brain (M4; 4.0.0 ships here)

| # | Tracker row → build | Work |
|---|---|---|
| 2.1 | 1B.1 → A2.1; 2C.15 → A2.1; 3A.2 → A2.1; G4; G5 | Real agent loop: plan → act → observe → retry; planner → executor → verifier, max 5 steps, step budget + trace, **timeouts + resource limits**, task cancellation |
| 2.2 | 1B.2 → A2.2 | Function calling 6 → 30+ tools, bigger model; ship only ≥ 90% value-exact (the 8-tool config at 78% is the first candidate once F1.16 lands) |
| 2.3 | 2C.16 → A2.4 | Read-only vs write tool permissions; write needs confirmation, read does not |
| 2.4 | 2C.17 → A2.3 | Verifier: tool call actually changed state; retry/clarify on failure |
| 2.5 | 2C.18 → A2.5 | Clarification flow on low router confidence (ask before guessing) |
| 2.6 | 2C.19 → A2.6 | Sandbox: fs/net/shell permissions per tool; reads outside `~/peter-files/` blocked |
| 2.7 | 1B.3 → A2.7; 3A.3 → A2.7 | Vector-search long-term memory (preferences, conversations, projects, decisions) |
| 2.8 | 1B.4 → A2.8; 3A.1 → A2.13; G3 | Universal AI Brain: auto-select Gemini / local LLM / future models; cloud-first **and** local-first config modes; cloud **only** with explicit opt-in + own key **[B]** |
| 2.9 | 1B.5 → A2.9; 3C.17 → A2.9 | Context understanding ("usko call karo", "wahi wala kharcha delete karo") |
| 2.10 | 1B.6 → A2.10; 3C.16 → A2.10 | Real Hinglish / code-mixing understanding |
| 2.11 | 3A.4 → A2.11; AD.1 → A2.11 | Multi-agent system: 10 specialised agents (Personal Assistant, Research, Coding, Cybersecurity, Browser, File Management, Productivity, Android Control, System Administration, Planning) sharing controlled memory through defined interfaces |
| 2.12 | 3A.5 → A2.12 | Advanced reasoning engine (subtasks, evaluate, revise plan) |

### Phase 3 — Computer Automation (M5)

| # | Tracker row → build | Work |
|---|---|---|
| 3.1 | 3B.6 → A2.14; G20 | Full desktop control (apps, windows, keyboard, mouse); application settings control |
| 3.2 | 3B.7 → P4.2 | Visual computer understanding (screen → UI elements; desktop + phone) |
| 3.3 | 3B.8 → A2.15 | Browser automation (navigate, fill forms, research) |
| 3.4 | 3B.9 → A2.16 | File intelligence (read, organise, summarise, generate docs) |
| 3.5 | 3B.10 → A2.17; AD.2 → A2.17 | Coding agent (VS Code: create, write, debug, test, explain) + HTML/CSS, PDF generation, system monitoring, clipboard, volume/brightness, terminal/dev-env management |
| 3.6 | 3B.11 → A2.18 | Task automation builder (reusable workflow from one demonstration) |
| 3.7 | 3B.12 → A2.19 | Self-verification (verify every important task) |
| 3.8 | 3G.46–3G.55 → X8–X17 | Developer & cybersecurity agents: coding support, auto-debugging + test generation, GitHub analysis, PR review, Docker management, authorised Nmap diagnostics **[B]** per-use go-ahead, defensive vuln assessment (authorised only), log analysis, secure-dev recommendations, dev-env management |

### Phase 4 — Voice Intelligence (M6)

| # | Tracker row → build | Work |
|---|---|---|
| 4.1 | 1C.1 → V3.1 | Wake-word false-trigger fix (negative-sample retrain, "peter pan") **[B]** retrain needs the user's voice recordings; harness + checklist built now |
| 4.2 | 1C.2 → V3.2 | On-device Whisper / IndicWhisper: Hindi, Bhojpuri, Marathi, Tamil, Bengali |
| 4.3 | 1C.3 → V3.3 + V3.4; 2E.26 → V3.3; 3C.20 → V3.3 + V3.4; 2E.28 → V3.4 | Streaming STT + natural TTS, response starts within 1 s; sub-300 ms first-audio target + per-stage latency budgets |
| 4.4 | 1C.4 → V3.5; 2E.27 → V3.5; 3C.15 → V3.5 | Barge-in (interruption handling) |
| 4.5 | 1C.5 → V3.8; 3C.19 → V3.8 | Noise accuracy (traffic, crowds) + background noise cancellation |
| 4.6 | 2E.29 → V3.6 | Local VAD endpointing tuning (no cutoff on pauses) |
| 4.7 | 2E.30 → V3.7; XQ.5 → V3.7 | Real Bhojpuri TTS path (not Roman-via-Hindi hack) **[B]** if no on-device Bhojpuri voice exists, say so + ship best honest fallback |
| 4.8 | 3C.13 → V3.9; 3C.14 → V3.9 | Natural real-time conversation; optional no-wake-word continuation mode |
| 4.9 | 3C.18 → V3.10 | Speaker recognition + secure voice authentication (voice alone never authorises financial/sensitive actions — G12) |

### Phase 5 — Android Ecosystem (M7)

| # | Tracker row → build | Work |
|---|---|---|
| 5.1 | 1D.1 → P4.1 | Accessibility Service app control (WhatsApp, Maps, YouTube) **[B]** live use needs the user's phone + explicit grants |
| 5.2 | 1D.2 → P4.2 | Screen understanding from screenshots (phone side of 3B.7) |
| 5.3 | 1D.3 → P4.3–P4.6 | Calendar / contacts / email / Drive integration **[B]** each behind opt-in + credentials |
| 5.4 | 1D.4 → P4.7; 3I.67 → P4.7 | Real testing on many phones (APK verified on **no** real phone yet) **[B]** user's phones; checklists only, never claim verification |
| 5.5 | 1D.5 → P4.8 | Battery optimisation + background reliability |
| 5.6 | 3D.21–3D.28 → P4.9–P4.16 | Real-time encrypted laptop-phone sync; phone↔laptop control (both directions); universal clipboard sync; cross-device notifications; phone camera as laptop remote vision; device health monitoring; offline local-network communication; secure remote access, authenticated pairing, revocable sessions |
| 5.7 | (wiring) | Bank-SMS autopilot call site (from §3.2) — wire `peter/sms_autopilot.py` into the phone flow with the existing opt-in + hard rules intact |

### Phase 6 — Proactive Intelligence (M8)

| # | Tracker row → build | Work |
|---|---|---|
| 6.1 | 3E.29 → X1; G9 | Daily AI planner; study planning |
| 6.2 | 3E.30 → X2; G8 | Smart reminder engine; calendar awareness |
| 6.3 | 3E.31 → X3 | Routine learning (beyond pattern matching) |
| 6.4 | 3E.32 → X4 | Context awareness (current app / project, permission-gated) |
| 6.5 | 3E.33 → X5 | Predictive suggestions (no unwanted interruptions) |
| 6.6 | 3E.34 → X6 | Personal knowledge assistant (PDFs/notes/books, answers with sources) |
| 6.7 | 3E.35 → X7; G10 | Goal tracking (goals → milestones + progress); productivity reports |

### Phase 7 — Plugin Ecosystem (M9)

| # | Tracker row → build | Work |
|---|---|---|
| 7.1 | 1G.1 → E7.1; AD.4 → E7.1; AD.5 → E7.1 + E7.4 | Plugin / skill system: manifest + isolation + version management; testing framework + developer docs |
| 7.2 | 3F.44 → S5.18; G24 | Plugin sandboxing; plugin installation and removal flow |
| 7.3 | 1G.3 → E7.3; 3H.56 → E7.3; 3H.64 → E7.3; G14 | Good UI + onboarding; premium desktop dashboard; Android dashboard redesign; settings + diagnostics panel |
| 7.4 | 3H.57 → E7.12; 3H.61 → E7.12; 3H.62 → E7.12; 3H.63 → E7.12; AD.7 → E7.12 | Real-time agent activity panel; AI model selector; memory management dashboard (inspect / edit / export / delete); performance + token usage analytics |
| 7.5 | 3H.59 → E7.11; 3H.60 → E7.11 | Custom agent creation; workflow visual builder |
| 7.6 | 3H.58 → E7.10 | Plugin marketplace |
| 7.7 | 3H.65 → E7.13 | Custom wake words and voice profiles |
| 7.8 | 1G.2 → E7.2 | Smart home / wearable / car **[!]** no devices exist — groundwork only, no speculative integrations |
| 7.9 | 1G.4 → E7.4; G18; G25 | English docs, demo video, website; document known limitations; clear install instructions for Windows, Android and Termux |
| 7.10 | 1G.5 → E7.5; 2G.38 → E7.5; AD.6 → E7.5 | Open-source community (contributors, issues, roadmap); issue templates + good-first-issue labels; code of conduct + security policy + PR templates + contribution guidelines (CONTRIBUTING.md exists) |
| 7.11 | 2F.32 → E7.14; AD.14 → E7.14 + E7.15; 2F.34 → E7.15 | Signed APK in GitHub Releases with SHA-256 checksums + release notes + auto-update check **[B]** releases need the user's decision on signing; APK currently gitignored, zero releases |
| 7.12 | 2F.35 → E7.16; AD.13 → E7.16 | Docker image for server mode |

### Phase 8 — Production Readiness (M10; final report: done / blocked-on-user / remaining per item)

> **DONE 1 Dec 2026** (notes `docs/phase8.md`; tracker M10). Status per row:

| # | Tracker row → build | Work | Outcome |
|---|---|---|---|
| 8.1 | 1E.4 → S5.19 | Independent security audit **[!]** needs a third party — prepare the codebase, do not claim it done | **Not done — [!] third party.** Codebase prepared (security-architecture doc, file scan, redaction); no audit exists. |
| 8.2 | 1F.1 → R6.1 | Public benchmark (Hinglish accuracy, latency, battery, task success) | **Done.** 24/24, task success 1.0; battery `available: false`. |
| 8.3 | 1F.2 → R6.2; XQ.6 → R6.2 | Reproducible public benchmarks vs Google Assistant / Siri / ChatGPT Voice — fair, reproducible conditions; no unsupported superiority claims | **Blocked on measurement.** Protocol complete; no comparison run, no number. |
| 8.4 | 1F.3 → R6.3 + R6.4; G19 | 50–100 beta users' feedback **[B]** needs real users; scaffolding only, no fake users/feedback; fix frequently reported bugs via the beta loop | **Scaffolding done; users [B].** Feedback store + CLI + dashboard endpoint + fix process (`docs/beta-process.md`); store honestly empty until real users exist. |
| 8.5 | 1F.4 → R6.5 | Public failure tracker (real failures only) | **Done.** Seeded with the 7 real recorded failures only. |
| 8.6 | 3I.66 → X18; 3I.68 → X19; G16 | Windows 10/11 compatibility testing; automated regression testing; coverage checklist (unit, integration, Windows, Android, voice, AI eval, agent execution, memory retrieval, security, regression, offline, performance) | **Done (checklists + runner; Windows verification [B] his machine).** `docs/windows-test-checklist.md`; `scripts/run_regression.py` passes (pytest + eval gate). |
| 8.7 | 3I.69 → X20; 3I.70 → X21; 3I.71 → X22 | Crash recovery + automatic restart; network failure handling; API rate-limit management | **Done.** Supervisor + backoff + crash log; degradation matrix verified by tests; per-provider 429 state. |
| 8.8 | 3I.72 → R6.6; 3I.73 → R6.6 | AI response quality evaluation; agent task success-rate tracking | **Done.** Quality eval (84 entries, traps 13/13, hallucination 0.0); success rate from agent-loop traces. |
| 8.9 | 3I.74 → X23 | Performance and latency optimisation | **Done (measured, nothing to fix).** Hot path 2.6 ms mean; no regression found. |
| 8.10 | 3F.36 → S5.12; 3F.39 → S5.14; 3F.40 → S5.15; 3F.42 → S5.16; 3F.43 → S5.17; 3F.45 → S5.11; G22; G12 | Zero-trust permission architecture; malware/suspicious-file analysis (static, honest scope — NOT a full antivirus); dangerous-command approval system (incl. voice-never-authorises-finance rule); automatic backup and recovery; sensitive data redaction; emergency stop button; malicious content detection | **Done, with stated limits.** Zero-trust documented (`docs/security-architecture.md`); static file scan; approval verified; backup/restore tested; trace redaction; emergency stop (Phase 1). 3F.37 encrypted memory stays **blocked** (needs a user-held key decision). |
| 8.11 | G23 | Program rule, restated: quality, reliability, privacy and real-world performance take priority over feature count | **Rule honoured** — see the honest negatives in `docs/phase8.md` and the tracker. |

**Cross-cutting (applies to every phase, tracker Section 19):** never delete a working feature
without a documented replacement; no unnecessary full rewrites; no fake implementations or
placeholders; never claim a feature works unless implemented **and** tested; never hardcode
personal info, API keys or credentials; clean modular architecture; Windows and Android stay
synchronised through shared interfaces; tests for every new critical feature; keep existing
functionality working during development; stable, maintained dependencies; document
platform-specific limitations; do not bypass Android permissions or security restrictions; never
execute destructive commands without authorisation; changelog of every significant modification;
preserve a rollback path for risky changes. **Per-phase report required** at the end of each
phase: features implemented · files created/modified · tests executed · tests passed/failed ·
security issues found · remaining work · next phase. **Audit rule:** at the end of every phase,
re-verify `docs/v40-tracker.md` against the originals; flag ambiguities/conflicts rather than
skipping them.

## 6. Platform-specific limitations (honest, verified in this examination)

1. **Gradle does not build in this VM.** No Android SDK/Gradle on PATH (`which java gradle` —
   nothing). The APK is built by the manual pipeline (`android-app/tools/build-manual.sh`), which
   dexes the ONNX Runtime AAR by hand and **cannot** merge ML Kit — so the manual APK has no OCR
   by design (`MlKitOcr.kt`, `scripts/apk_smoke.py`). A Gradle build needs a machine with the
   Android SDK (AGP 8.5.0, Kotlin 1.9.24, compileSdk 34).
2. **The APK has never been verified on a real phone.** `docs/phone-test-v1.md` is an unexecuted
   checklist (written for APK v1, patched for v3). The smoke suite (`scripts/apk_smoke.py`) only
   pre-checks the built APK. No install, launch, tap-to-talk, wake-word, SMS-review or OCR run on
   hardware has been recorded in this repo.
3. **6 GB RAM ceiling on the reference phone (Galaxy A15 5G).** Qwen2.5-1.5B (~1 GB) fits;
   Qwen2.5-0.5B (~380 MB) is the fallback; a 7B model is **not viable** and is out of scope (N2).
   On Termux, `llama-cpp-python` has no prebuilt wheel and compiles from source (needs
   `cmake` + `clang`, phone charging, long build).
4. **Python 3.13+ breaks the pinned stack.** SpeechRecognition 3.10.4 imports `audioop`/`aifc`
   (removed in 3.13); Termux ships Python 3.14, so the backports `audioop-lts` /
   `standard-aifc` are mandatory (`android/requirements.txt`). `webrtcvad` 2.0.10 is unmaintained.
   The supported matrix is "3.11–3.12 supported, 3.13+ with patch" (tracker 2G.41) — the patch
   is the backports, not a code fix.
5. **Voice is verified only in this VM (text mode + synthetic samples).** Real microphone
   recognition, hotword detection on-device, Piper voice quality, and fall detection have no
   real-hardware evidence in the repo. Fall detection runs only on synthetic accelerometer samples
   (`peter/fall_detect.py:4-5`). Voiceprint is EXPERIMENTAL and TTS-trained; the hotword model
   false-triggers on "peter pan".
6. **Network-dependent features are untestable offline and flaky in CI.** The speed test
   (`test_speed_and_cricket_live_android`) failed once and passed once across two runs in this
   examination; cricket scores, weather, news, DuckDuckGo answers and train status all need live
   network and (for train/YouTube/Gmail) user-supplied keys.
7. **No CI, no releases.** There is no `.github/` directory, no signed APK, no GitHub Releases,
   no auto-update. The APK is gitignored and delivered as a file.
8. **Git history still contains personal values** (commits ≤ `9e99967e`); sanitising the current
   files (3.8.1) does not rewrite history, and the snapshot-push route cannot rewrite it either
   (CHANGELOG 3.8.1 caveat). The user must be told.
9. **Sync is manual and plaintext** (§2.1 step 4). There is no encrypted, real-time, or
   cross-device sync in v3.8.1.

## 7. What Phase 1 should start with

In order, because each unblocks the next:

1. **1.1 (F1.4) — de-personalisation + setup wizard + profiles.** It is the only item that
   touches nearly every file (§4.3: 99 traces), and it must land before the big refactors or the
   refactors will re-copy the traces. Includes fixing `test_skills.py:62`, which currently
   asserts the hardcoded default.
2. **1.5 (F1.8) — `peter.db`.** The 20+ JSON files are the shared state every other Phase 1 item
   touches (tools, memory, scheduler, idempotency, audit log). Migrations must preserve existing
   data (G2).
3. **1.2 + 1.3 (F1.1, F1.2, F1.3) — split the Android monolith and build the shared core.**
   This is the highest-leverage debt item (T-01): it deletes the fork that makes every later
   feature cost double.
4. **1.4 + 1.6 (F1.9, F1.10) — declarative tool schemas + confidence router + `peter/tools/`.**
   This is what the agent loop (Phase 2) is built on; without it, Phase 2 has nothing to plan over.
5. **1.25–1.27 + 1.31 (S5.4, S5.5, S5.6, S5.2) — the security fixes that are cheap and
   unambiguous:** Argon2 PIN, nonce confirmations, fail-closed dashboard tokens, prompt-injection
   marking. Do these before any new consequential capability (agent loop, autopilot wiring,
   Accessibility) exists to abuse.
6. **1.13 (F1.7) — CI.** Unblock the `.github/workflows/` push route first (blocked B1); once CI
   exists, the coverage/eval gates (1.11, 1.12, 1.19) become enforceable instead of aspirational.
7. **Then** 1.7–1.10 (memory schema, hybrid retrieval, GBNF, provider adapters), 1.28–1.30
   (durable scheduler, idempotency, degradation matrix), 1.20–1.23 (packaging, version matrix,
   dependency updates, docs shape), 1.24 + 1.32 + 1.35 (audit log, privacy dashboard, secret
   storage), 1.14–1.19 (test reorganisation, subprocess migration, typed exceptions, structured
   logging, config validation, offline/perf tests).

**First shippable chunk (M4, version 4.0.0):** privacy (done, 3.8.1) + Phase 1 Foundation +
Phase 2 AI Brain, pushed and verified — per the tracker header.

## 8. Final state — PETER 4.0.0 (Phase 8, 1 Dec 2026)

All 8 phases are implemented and tested locally. Full suite **1,763 passed + 9 skipped,
0 failed** (1 warning: the pre-existing onnxruntime CUDA-provider warning). 77 tools.
Store schema v4. Benchmark 24/24 (task success 1.0). Offline eval gate 138/140 scored
(the same 2 pre-existing prompt mismatches as the 30 Nov baseline). Quality eval:
84 entries, traps 13/13 refused, hallucination rate 0.0 measured.

### What shipped (Phases 0–8)

- **Foundation:** privacy-first multi-user design (generic defaults, first-run wizard,
  per-user local profiles); `peter.db` consolidation (schema v4: memories, audit log,
  idempotency keys, goals, reminders, beta feedback, failures); declarative tool
  schemas + confidence router; GBNF grammar; provider adapters with backoff/circuit
  breaker; structured logging; config validation; offline + performance tests.
- **AI Brain:** agent loop (5 steps, timeouts, cancellation), 10 specialised agents,
  universal brain (local-first / cloud-first, cloud only on opt-in + own key),
  embedding long-term memory with honest offline fallback, Hinglish understanding,
  reference resolution, coding agent, multi-agent collaboration.
- **Computer Automation:** desktop control, screen understanding, browser automation
  (Playwright, optional), file intelligence, task automation builder, self-verification.
- **Voice:** streaming STT (sherpa), barge-in, tuned endpointing, wake-word verification;
  Hindi, English, Bhojpuri (labelled Hindi-voice fallback — no native Bhojpuri voice
  exists yet, B4).
- **Android Ecosystem:** Accessibility app control (opt-in per action), encrypted
  laptop–phone sync, clipboard sync, notifications, remote vision, device health,
  authenticated pairing, local calendar, SMS autopilot (off by default).
- **Proactive:** daily AI planner, smart reminders, routine learning, goal tracking,
  productivity reports, study planning.
- **Plugin Ecosystem:** plugins with manifests + sandbox scan, local marketplace,
  custom agents, workflow builder/runner with idempotency, model selector, dashboards
  (analytics / activity / diagnostics), memory edit/delete, workflow editor.
- **Production Readiness:** public benchmark + quality eval + success-rate tracking,
  beta feedback + failure tracker, crash-recovery supervisor, degradation-matrix
  verification, per-provider rate-limit state, one-command regression runner,
  backup/restore, trace redaction, static file scan, zero-trust documentation,
  devsec tool wiring, startup update check, release tooling (SHA256SUMS + notes),
  final checklists and docs.

### Blocked on the user (needs his decision / device / action)

- **B1** CI file + stale remote files deletion — browser route.
- **B2** Cloud models — opt-in + his own API key.
- **B3** Wake-word retrain — his voice recordings (shipped model fails the ship bars).
- **B4** Bhojpuri native TTS — may not exist; labelled fallback shipped.
- **B5** Phone items — his phone + grants (Accessibility, pairing, battery/Doze, SMS
  autopilot on a real SMS, APK install/run).
- **B6** Beta users (50–100) — recruitment is his; the beta store is honestly empty.
- **B7** Independent security audit — needs a third party.
- **B8** Play Store — his account + decision.
- **B9** Nmap / vulnerability assessment — explicit per-use go-ahead (authorised only).
- **B10** Signed APK / GitHub Release — signing-key decision + browser route.

### Needs a real device (never claimed as verified)

- Real Android device testing (`docs/android/phone-test-final.md`) — APK never
  installed/run on a real phone; Gradle does not run in this VM; Playwright Chromium
  download fails in this VM (4 tests skip).
- Windows 10/11 compatibility (`docs/windows-test-checklist.md`) — nothing verified
  on Windows; the Inno Setup installer can only be built on Windows.
- `docker build` — not run (no Docker in this VM).
- Comparison vs Google Assistant / Siri / ChatGPT Voice — blocked on measurement
  (needs phones, accounts, operator, his go-ahead).

### Explicitly not done (out of scope by instruction / third party)

- 1E.4 independent security audit; 1G.2 smart home / wearable / car (no devices);
  3F.37 encrypted memory/secrets (needs a user-held key decision); 3G.51 Nmap and
  3G.52 vulnerability assessment (authorised-only, per-use); 1F.2 / XQ.6 comparison
  (blocked on measurement, no numbers invented).

### Push status

Remote head is still `ae63c652` (Phase 3). Phases 4, 5, 6 and 7 push attempts all
timed out on their approval cards; nothing from Phases 4–7 is on the remote yet.
The Phase 8 snapshot manifest (all still-unpushed Phase 4–8 files) is computed
fresh by blob-SHA comparison; see the M10 tracker line for the attempt outcome.

---

*Prepared by M2 (Section 20 steps 1–4). Method: read the repository files listed in §1.1 and ran
the test suites in §1.3. No source code was modified. If a claim here is wrong, the file:line
citation next to it is where to check. §8 added by Phase 8 (1 Dec 2026) as the final-state
record.*
