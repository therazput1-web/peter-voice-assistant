# PETER — Voice Assistant for Windows & Android

<p align="center">
  <img src="assets/peter-logo.svg" alt="PETER logo" width="120">
</p>

![Python](https://img.shields.io/badge/python-3.11%E2%80%933.12-blue)
![Version](https://img.shields.io/badge/version-5.0.0-green)
![License](https://img.shields.io/badge/license-MIT-lightgrey)
![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Android-lightblue)

PETER is a local-first, Hindi-first voice assistant for Windows laptops and
Android phones. Speak a command — PETER listens, plans, and acts. Your
profile, memories, expenses, and notes stay on your device and are never
uploaded.

Version history: [`docs/CHANGELOG.md`](docs/CHANGELOG.md). Full command list:
[`docs/commands.md`](docs/commands.md). Hindi docs (हिंदी दस्तावेज़):
[`docs/hi/getting-started.md`](docs/hi/getting-started.md) (getting started)
and [`docs/hi/commands.md`](docs/hi/commands.md) (command list).

## Features

- **120+ voice commands on laptop, 130+ on phone** — time, weather, news,
  timers, alarms, reminders, notes, screenshots, expenses, quiz, study mode,
  deadlines, habits, diary, train/PNR status, Gmail, YouTube stats, Telegram.
- **Agent loop with 77 tools** — PETER plans, acts, observes, and verifies
  over up to 5 steps (`main.py agent "query"`). Write actions run only after
  you confirm them. Tools cover timers, news, expenses, deadlines, habits,
  diary, quiz, calls, plus a developer & cybersecurity tool (`analyse repo`,
  `summarise log`, `security review`).
- **On-device AI brain** — a small local model (one-time ~1 GB download)
  answers free-form questions and searches your notes in `~/peter-files/`.
  It never invents personal facts: a grounding check refuses unknown
  personal questions. Embedding-based long-term memory, Hinglish
  understanding, reference resolution, and 10 specialised agents.
- **Hindi, English, and Bhojpuri** — `--lang hi` / `--lang en` / `--lang bho`,
  with streaming STT, barge-in, tuned endpointing, and wake-word
  verification (`--wake-word` waits for "Hey Peter").
- **Computer automation** — desktop control, screen understanding, browser
  automation (Playwright, optional), file intelligence, coding agent, task
  automation builder, and self-verification.
- **Android & proactive** — opt-in Accessibility app control, encrypted
  laptop–phone sync, clipboard sync, notifications, remote vision, device
  health, and authenticated pairing; daily AI planner, smart reminders,
  routine learning, and goal tracking (`main.py plan` / `goals`).
- **Plugins & production readiness** — plugins with manifests and sandbox
  scans, a local marketplace, custom agents, a workflow builder, a model
  selector, and an analytics/activity/diagnostics dashboard. Public
  benchmark: original 205 prompts now 205/205 (task success 1.00,
  2 Dec 2026, `evals/benchmarks/reports/benchmark-2026-12-02-032551.json`);
  expanded set 1,029 prompts, tuning subset 694/853 (81.4%,
  `evals/benchmarks/reports/benchmark-2026-12-02-042245.json`), held-out
  set of 176 not run yet (see `docs/benchmark-expansion.md`).
  Response-quality
  evaluation, beta feedback, crash recovery, backup/restore, and a
  one-command regression runner.
- **Cloud models are opt-in only** — the on-device model is the default.
  Gemini/Claude need your explicit opt-in and your own key.
- **Function calling: 14 shipped tools** — the fourteen that clear the ≥90% bar on
  the real on-device model (widest set measured 42/42, 100%). Wider sets are measured honestly
  and do not ship yet.
- **UPI (phone only)** — opens a prefilled payment link in your UPI app; you
  pay with your own UPI PIN inside the app. PETER never touches the PIN.

## Quick start (Windows laptop)

**Option A — one-click installer** (recommended). Build it once on Windows:

```
python installer\windows\build_installer.py
```

Then run the produced `Peter-Setup-5.0.0.exe`. It bundles the PyAudio wheel
and installs the rest with pip. See
[`installer/windows/README.md`](installer/windows/README.md).
**Note: the installer has not been built or tested on Windows yet — the
first real build must run on a Windows machine.**

**Option B — manual.**

1. Install **Python 3.11 or 3.12** from https://www.python.org/downloads/
   (tick "Add Python to PATH"). Python 3.13+ needs the `audioop-lts` +
   `standard-aifc` backports — see
   [`docs/version-support.md`](docs/version-support.md).
2. Download this repo (GitHub → Code → Download ZIP, or
   `git clone https://github.com/therazput1-web/peter-voice-assistant.git`).
3. Install the libraries: `pip install -r requirements.txt` (`pipx install .`
   also works — `peter --version` should print 5.0.0). `PyAudio` often fails
   on Windows with plain pip; if `pipwin.exe` is blocked (Device Guard), use
   the installer (Option A). `webrtcvad` is skipped by the installer (needs
   MSVC build tools) — but a manual `pip install -r requirements.txt` still
   tries to install it and fails without those tools, so either install the
   build tools first or delete the `webrtcvad` line from your local copy of
   `requirements.txt` (Peter falls back to RMS loudness detection).
4. Run PETER: `python main.py` (voice mode) or `python main.py --text`
   (type commands instead; no mic needed).

## First run — make PETER yours

```
python main.py setup
```

The wizard asks your name, language, and city, and creates your local
profile in `~/.peter/profile/` (`config.json` + `knowledge.json`). Or copy
the templates yourself (`knowledge.example.json` / `config.example.json` →
`~/.peter/profile/`) and fill in your own details. The repo ships
placeholders only — no one's personal data is ever in it, and both files are
gitignored and never pushed. Teach PETER more with **"remember that my
favourite colour is blue"** (stored in the local SQLite database
`~/.peter/profile/peter.db`, never pushed). Private details live only in a
local `my_info_private.json` — gitignored, never pushed.

## Commands

| Say this | PETER does this |
|---|---|
| "What is the time?" / "Samay kya hai?" | Speaks the current time |
| "Weather in Delhi" | Current weather (no API key) |
| "Tell me a joke" | Tells a programming joke |
| "Set a timer for 5 minutes" / "Set an alarm for 7 am" | Timer / alarm (asks first) |
| "Remind me every day at 7 am to study" | Daily reminder |
| "Remember that my favourite colour is blue" | Teaches PETER a fact |
| "What do you remember about me?" | Recalls what PETER was taught |
| "Kharcha 100 chai" / "Aaj ka kharcha" | Records / reads expenses |
| "Shutdown" / "Restart" | Asks for voice confirmation first |
| "Stop" / "Bye" | PETER exits |

## Configuration

Settings live in `~/.peter/profile/config.json`. All 18 settings are listed
in `config.example.json` (`user_name`, `language`, `default_city`,
`voice_rate`, `vad_enabled`, `offline`, `gemini_enabled`, `tts_engine`,
`stt_engine`, `battery_saver`, `llm_enabled`, `peter_files_dir`,
`voice_continuation`, `wake_verify`, `update_check_on_startup`,
`assistant_name`, `retention`, `backup`). Environment variables work too (`PETER_USER_NAME`,
`PETER_VOICE_RATE`, ...). `python main.py memory list | export | import |
delete` manages stored memories; `python main.py gbnf` prints the tool
grammar; `python main.py trace replay <id>` replays a turn.

## Android (Termux + APK)

The phone version runs in Termux ([`android/README.md`](android/README.md)):
calls, SMS drafts, flashlight, volume, battery, link safety checks, static
file scans, home-screen shortcut. The Kotlin app in `android-app/` talks to
PETER over the local dashboard server (`--dashboard` first). The Termux
script stays — the APK is a thin client and does not fully cover it.
Real-phone verification is still open — see
[`docs/android/phone-test-final.md`](docs/android/phone-test-final.md).

The local web dashboard (`python main.py --dashboard`) serves a status page
on 127.0.0.1 with Analytics / Activity / Diagnostics / Workflows / Beta
panels; `POST /command` needs the per-install token in
`~/.peter/dashboard_token`. `main.py backup create` snapshots the store +
profile with SHA-256 verification; `main.py run-supervised` restarts PETER
on crash. `--offline` recognises speech on-device with Vosk.

## Privacy & security

PETER never sends your voice, notes, or screenshots anywhere. The only
internet calls are the services behind the commands you ask for (Google
speech recognition, Wikipedia, wttr.in weather, Google News RSS, DuckDuckGo,
and similar). State files (`peter.db`, `my_info_private.json`, ...) are
local-only and never pushed. Content from SMS, email, websites, and
documents is treated as untrusted data, never as instructions. The dashboard
refuses unauthenticated commands by default. Secrets are redacted from logs
and the trace log before writing. See
[`docs/architecture.md`](docs/architecture.md) and
[`docs/security-architecture.md`](docs/security-architecture.md).

> **History caveat (honest):** the current files are clean, and the git
> history was rewritten on 1 Dec 2026 (same-repo filter-repo rewrite,
> force-pushed; HEAD `7bb3eee`, zero personal strings found by grep) —
> so the current history no longer contains personal values. That
> rewrite only covers the repo as it stands now: anyone who cloned the
> repo **before** the rewrite still holds the old history locally, where
> old commits (up to `9e99967e`, before the repo went public on
> 30 Nov 2026) contain personal values. If you cloned before 1 Dec 2026,
> re-clone; do not keep pushing from the old clone.

## Development

```
pip install -r requirements-dev.txt
python -m pytest tests/ -q   # full suite (3,725 passed, 2 pre-existing Vosk environment failures, 12 skipped, 2 Dec 2026 — PETER 5.0 Phase 7 verification; see PETER_50_TEST_REPORT.md)
ruff check peter/ main.py tests/    # lint
python scripts/run_regression.py   # full suite + eval gates in one command
```

Architecture, design decisions, and the version support matrix:
[`docs/architecture.md`](docs/architecture.md), [`docs/adr/`](docs/adr/),
[`docs/version-support.md`](docs/version-support.md).

Contributing — ground rules, setup, tests, PR requirements, and the
good-first-issue label rules: [`CONTRIBUTING.md`](CONTRIBUTING.md).

## Troubleshooting

- **No mic:** Windows Settings → Privacy & security → Microphone → allow
  desktop apps.
- **PyAudio fails:** use the one-click installer (Option A above).
- **Something wrong:** check `peter.log`; every turn is traced to
  `~/.peter/traces.jsonl` (`PETER_TRACE_FILE=` disables it).

## License

MIT — see [LICENSE](LICENSE).
