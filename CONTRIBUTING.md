# Contributing to Peter

Peter is a personal voice assistant for one user (the user Kumar, BCA
student, Example University) — a Windows laptop app, a
Termux phone script, and a native Android app that share one brain.
This file is for anyone who wants to contribute a fix or a feature,
now or when the planned open-source copy of Peter goes public.

**Status note:** the repo is currently private. This guide is written
so the future open-source copy (a sanitised copy — example
`knowledge.json`, no private files) can take contributions from day
one. The rules below already apply to this repo.

## Ground rules

- **Honesty over completeness.** Peter never fakes a capability. If
  a model, key, permission or device is missing, Peter says so
  plainly instead of pretending. A contribution that invents a
  result, a status or a capability will not be accepted — add the
  honest "not available" path and a test for it.
- **Local-first, private by default.** Memory, notes, expenses,
  habits, deadlines, voiceprints and keys live in local-only files
  and are never uploaded. Do not add a network call, a cloud service
  or an upload without saying so in the PR and getting it agreed
  first.
- **No real personal data, ever.** No real names, phone numbers,
  email addresses, PNRs, tokens, keys, passwords or OTPs — in code,
  tests, fixtures, screenshots or docs. Test fixtures use
  placeholders only (see `tests/test_v38b.py` for the pattern).
  Anything in `.gitignore` under "Local-only files" must never be
  committed, even "just for testing".
- **The PIN is the real protection.** The speaker/voice check is
  experimental and fails closed; never let a new feature treat a
  voice match as a password, and never weaken the PIN gate on a
  sensitive action (call, SMS send, UPI, expense delete).
- **UPI PIN: never.** No contribution may ask for, store, type or
  handle a UPI PIN. Peter opens a prefilled `upi://pay` link and
  the user pays inside the UPI app.
- **SOS is deliberately not PIN-gated.** Do not "fix" that — asking
  for a PIN in an emergency would defeat its purpose.

## Setup

**Laptop (Windows, the reference implementation):**

1. Install **Python 3.11** (pyproject requires `>=3.10`; 3.11 is the
   version the install steps are verified against — plain
   `pip install pyaudio` often fails on Windows).
2. Clone the repo and install the runtime libraries:
   ```
   git clone https://github.com/therazput1-web/peter-voice-assistant.git
   cd peter-voice-assistant
   pip install -r requirements.txt
   pip install pipwin
   pipwin install pyaudio
   ```
3. For development, also install the dev tools (pytest 8.3.4,
   ruff 0.6.9):
   ```
   pip install -r requirements-dev.txt
   ```
4. Run Peter in text mode (no microphone needed):
   ```
   python main.py --text
   ```

**Phone (Termux, Android):** see `android/README.md` — Termux +
Termux:API from F-Droid, `pkg install python termux-api flac`,
`pip install -r android/requirements.txt`. The phone script is a
single self-contained file, `android/peter_android.py`, that
duplicates much of the laptop logic by hand: a laptop improvement
usually needs the matching phone change (and vice versa) until that
duplication is removed. Say so in the PR if you only changed one
side.

**Android app (Kotlin):** see `android-app/README.md`. Gradle build
(`./gradlew assembleDebug`, JDK 17, Android SDK API 34) or the
manual plain-tools pipeline (`android-app/tools/build-manual.sh`).
The APK binary is never committed to the repo.

## Running the tests

All tests run without a microphone, speaker, model, phone or
internet (network skills are stubbed or faked). Run them from the
repo root:

```
python -m pytest tests/ -q        # full Python suite
ruff check peter/ tests/          # lint (line-length 100, see pyproject.toml)
```

Targeted runs (faster while working on one area):

```
python -m pytest tests/test_skills.py -q
python -m pytest tests/test_strings.py -q     # i18n parity (see below)
python -m pytest tests/test_v38b.py tests/test_v38_apk.py -q
```

**Kotlin (pure logic only, no phone/emulator/Gradle):**

```
bash scripts/run_kotlin_tests.sh   # JVM tests in tests/kotlin/ (needs kotlinc)
```

**APK smoke checks** (against a built APK, default
`~/workspace/peter-apk/peter-v1-debug.apk`):

```
python scripts/apk_smoke.py --apk <path-to-apk>
```

It asserts package, launcher activity, the exact permission set,
signature, zipalign, the bundled ONNX Runtime wake-word models, and
that ML Kit is *absent* from the manual-pipeline APK (Gradle-only).

A PR should leave `pytest` and `ruff` green. If a test needs a
microphone, model, phone or network, it does not belong in the
suite — restructure it with a fake backend (see `peter/llm.py`'s
`llama_cls` injection or the fake Vosk module in
`tests/test_offline.py`).

## Adding a skill (laptop)

Every skill is one small function in `peter/skills.py`, registered
with the `@command` decorator. That is all — no other file needs to
change for routing:

```python
@command(["remind me"], "Set a reminder")
def remind(ctx, query):
    ctx.say("Reminder feature coming soon.")
```

- `ctx.say()` speaks, `ctx.ask()` asks a question and listens for
  the answer.
- **Reply text goes in `peter/strings.py`, not inline.** Every
  string key must exist in all three languages — English, Hindi and
  Bhojpuri (Roman script) — with matching `{placeholders}`.
  `tests/test_strings.py` enforces parity and fails the suite if a
  key is missing in any language.
- **Keep the reply short.** Spoken answers are 1–3 sentences; put
  detail on a screen (dashboard / APK chat) instead.
- **Confirm before anything consequential.** Money, messages,
  deletions and settings changes get a spoken confirmation (or the
  PIN gate) before they run — follow the UPI/expense-delete pattern,
  do not invent a lighter one.
- **Fail honestly.** Missing model/key/permission → say so with the
  fix, never a faked answer. See the train-status skill for the
  pattern ("needs a key, here is where to get one").
- Add tests in `tests/` — a new `tests/test_vXX.py` per version is
  the established pattern (see `tests/test_v37a.py`,
  `tests/test_v38b.py`). Cover the happy path, the missing-dependency
  path, and the refusal path.

## Adding a quiz bank

One JSON file per subject in `quiz/`, same shape as
`quiz/dbms.json`: a list of questions, each with `q`, four
`options`, the `answer` number (0–3) and an `explain` line. Peter
lists subjects from the files in `quiz/`, so a new file just works
— no code change. Keep questions factual and checkable; do not
invent syllabus facts.

## Adding to the phone script or the APK

- **Phone (`android/peter_android.py`):** stdlib-only at import time
  where possible (startup stays fast); Termux:API calls go through
  the existing helpers; SMS bodies are never written to the log or
  history; sensitive actions stay PIN-gated. Test in
  `tests/test_android*.py`.
- **APK (`android-app/`):** pure logic that can run on the JVM goes
  in a file with no `android.*` imports so
  `scripts/run_kotlin_tests.sh` can cover it (see
  `RoutinePattern.kt`, `SmsExpenseParser.kt`). The manifest is
  changed rarely and deliberately — a new permission or component
  must be justified in the PR, and `tests/test_v38_apk.py` asserts
  the exact permission set, so update that test with the reason.
  The APK talks to Peter only over the authenticated
  `POST /command` endpoint (`X-Peter-Token`); never add an
  unauthenticated local interface.

## What a PR should contain

1. **The change** — code + tests, in the smallest scope that works.
   One feature per PR.
2. **Tests that prove it** — new behaviour gets new tests; a bug fix
   gets a regression test that fails without the fix.
3. **Docs if the user can see it** — a new voice command goes in
   the command tables in `README.md` / `android/README.md`; a new
   feature gets a section in `docs/vXX-new-features.md` (see
   `docs/v38-new-features.md` for the shape: what it does, how to
   enable it, honest limits, what is *not* verified).
4. **No version bumps, no CHANGELOG entry.** The maintainer updates
   `peter/__init__.py`, `pyproject.toml`, the README badges and
   `CHANGELOG.md` when a release is cut. Describe user-visible
   changes in the PR text instead, with the measured numbers
   (test counts, benchmark results) so the changelog can quote them.
5. **No secrets, no personal data** — see Ground rules. If your
   change touches a local-only file, confirm in the PR that the
   file is still gitignored and still 0600 where it was.

## Project layout (for orientation)

```
peter-voice-assistant/
├── main.py                 # Entry point (python main.py [--text])
├── peter/                  # Laptop package: assistant, skills, speech,
│   │                       #   config, llm, secondbrain, dashboard, quiz, ...
│   └── skills.py           # All command handlers (the @command registry)
├── android/
│   └── peter_android.py    # The whole phone assistant (one script)
├── android-app/            # Native Kotlin APK (com.peter.voiceassistant)
├── quiz/                   # Quiz question banks (one JSON per subject)
├── scripts/                # VM-only helpers: bench_llm, eval_llm, probe_json,
│                           #   train_hotword, run_kotlin_tests, apk_smoke
├── tests/                  # pytest suite (+ tests/kotlin/ JVM tests)
├── docs/                   # User guides + studies (v36-study, phone-test,
│                           #   hotword-retrain-checklist, v38-new-features)
├── knowledge.json          # Safe profile facts (example-safe in the open copy)
├── requirements.txt        # Runtime dependencies
├── requirements-dev.txt    # + pytest and ruff
└── pyproject.toml          # Project metadata, pytest/ruff config
```

Local-only files (never committed, see `.gitignore`): `memory.json`,
`history.json`, `my_info_private.json`, `gemini_key.txt`,
`train_key.txt`, `youtube_key.txt`, `telegram_token.txt`,
`gmail_creds.json`, `peter_config.json`, `payees.json`,
`expenses.json`, `deadlines.json`, `contacts.json`, `study.json`,
`voiceprint.json`, `habits.json`, `alarms.json`,
`emergency_contact.json`, `my_train.json`, `sms_autopilot.json`,
`timetable.json`, `peter-sync.json`, `~/.peter/dashboard_token`,
`~/.peter/models/`, `~/.peter/secondbrain.db`.

## License

MIT — see `LICENSE`.
