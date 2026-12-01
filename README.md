# Peter — Voice Assistant for Windows and Android

![Python](https://img.shields.io/badge/python-3.11%E2%80%933.12-blue)
![Version](https://img.shields.io/badge/version-4.0.0-green)
![License](https://img.shields.io/badge/license-MIT-lightgrey)
![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Android-lightblue)

Speak a command, Peter listens and acts. I am Peter, your personal voice assistant.

Peter runs on a Windows laptop (`python main.py`) and on a phone in Termux
(`android/peter_android.py`), plus a native Kotlin app in `android-app/`.
Everything is local-first: your profile, memories, expenses and notes live
on your device, never uploaded. Full command list: [`docs/commands.md`](docs/commands.md).
Version history: [`docs/CHANGELOG.md`](docs/CHANGELOG.md).

## What's new in 4.0.0

- **Agent loop + 77 tools** — plans, acts, observes and verifies over up to 5 steps
  (`main.py agent "query"`); write actions run only after you confirm them. Tools
  cover timers, news, expenses, deadlines, habits, diary, quiz, calls, plus a
  developer & cybersecurity tool (`analyse repo`, `summarise log`, `security review`).
- **Computer automation + voice** — desktop control, screen understanding, browser
  automation (Playwright, optional), file intelligence, coding agent, task automation
  builder, self-verification; streaming STT (sherpa), barge-in, tuned endpointing,
  wake-word verification; Hindi, English, Bhojpuri.
- **Android + proactive** — Accessibility app control (opt-in per action), encrypted
  laptop–phone sync, clipboard sync, notifications, remote vision, device health,
  authenticated pairing; daily AI planner, smart reminders, routine learning, goal
  tracking (`main.py plan` / `goals`).
- **Plugin ecosystem + production readiness** — plugins with manifests + sandbox scan,
  local marketplace, custom agents, workflow builder, model selector,
  analytics/activity/diagnostics dashboard; public benchmark (24/24 local-skill prompts,
  1 Dec 2026), response-quality evaluation, beta feedback + failure tracker,
  crash-recovery supervisor, backup/restore, one-command regression runner.
- **Real AI brain** — embedding-based long-term memory (honest offline fallback),
  Hinglish understanding, reference resolution, 10 specialised agents, coding agent.
- **Cloud model is opt-in only** — the on-device model is the default;
  Gemini/Claude need your explicit opt-in and your own key.
- **Function calling stays at 6 shipped tools** — the six that clear the
  ≥90% bar on the real on-device model (re-probed 6/6); wider sets are
  measured honestly and do not ship yet.

## Quick start (Windows laptop)

**Option A — one-click installer** (recommended): build it once on Windows —
`python installer\windows\build_installer.py` — and run the produced
`Peter-Setup-4.0.0.exe`. It bundles the PyAudio wheel and installs the rest
with pip. See [`installer/windows/README.md`](installer/windows/README.md).

**Option B — manual:**

1. Install **Python 3.11 or 3.12** from https://www.python.org/downloads/ (tick
   "Add Python to PATH"). Python 3.13+ needs the `audioop-lts` + `standard-aifc`
   backports — see [`docs/version-support.md`](docs/version-support.md).
2. Download this repo (GitHub → Code → Download ZIP, or
   `git clone https://github.com/therazput1-web/peter-voice-assistant.git`).
3. Install the libraries: `pip install -r requirements.txt` (`pipx install .`
   also works — `peter --version` should print 4.0.0). `PyAudio` often fails
   on Windows with plain pip; if `pipwin.exe` is blocked (Device Guard), use
   the installer (Option A). `webrtcvad` is skipped (needs MSVC build tools).
4. Run Peter: `python main.py` (voice mode) or `python main.py --text`
   (type commands instead; no mic needed).

## First run — make Peter yours

`python main.py setup` — the wizard asks your name, language and city and creates
your local profile in `~/.peter/profile/` (`config.json` + `knowledge.json`). Or
copy the templates yourself (`knowledge.example.json` / `config.example.json` →
`~/.peter/profile/`), then fill in your own details. The repo ships placeholders
only — no one's personal data is ever in it, and both files are gitignored and
never pushed. Teach him more with **"remember that my favourite colour is blue"**
(stored in the local SQLite database `~/.peter/profile/peter.db`, never pushed).
Private details live only in a local `my_info_private.json` — gitignored, never pushed.

## Features

- **Voice in, voice out** — mic + Windows voice; continuous listening with on-device
  voice-activity detection; `--wake-word` waits for "Hey Peter"
- **Hindi and Bhojpuri everywhere** — `--lang hi` / `--lang bho` / `--lang en`
- **130+ commands** — time, weather, Wikipedia, jokes, calculator, notes, screenshots,
  volume, timers, alarms, news, converters, quiz, expenses, study mode, deadlines,
  habits, diary, reminders, train/PNR status, Gmail, YouTube stats, Telegram — see
  [`docs/commands.md`](docs/commands.md)
- **On-device AI brain** — free-form questions go to a small local model (llama.cpp,
  one-time ~1 GB download); notes in `~/peter-files/` are searchable. The LLM never
  invents personal facts: a grounding check refuses unknown personal questions.
- **Function calling** — 6 shipped tools (≥90% value-exact bar); a
  consequential action runs only on your spoken `yes <4-digit code>` on the
  next turn. A bare "yes" never confirms.
- **Laptop–phone sync** — encrypted, authenticated pairing
  (`main.py pairing`); memories, expenses and deadlines merge idempotently.
- **Local web dashboard** — `python main.py --dashboard` serves a status page on
  127.0.0.1 with Analytics / Activity / Diagnostics / Workflows / Beta panels;
  `POST /command` needs the per-install token in `~/.peter/dashboard_token`.
- **Offline mode / optional Gemini** — `--offline` recognises speech on-device
  with Vosk; `--gemini` asks Gemini when Peter cannot answer (key on this
  device only, off by default).
- **Backup & crash recovery** — `main.py backup create` snapshots the store + profile
  with SHA-256 verification; `main.py run-supervised` restarts Peter on crash.
- **UPI (phone only)** — opens a prefilled payment link in your UPI app; you
  pay with your own UPI PIN inside the app. Peter never touches the PIN.

## Essential commands

| Say this | Peter does this |
|---|---|
| "What is the time?" / "Samay kya hai?" | Speaks the current time |
| "Weather in Delhi" | Current weather (no API key) |
| "Tell me a joke" | Tells a programming joke |
| "Set a timer for 5 minutes" / "Set an alarm for 7 am" | Timer / alarm (asks first) |
| "Remind me every day at 7 am to study" | Daily reminder |
| "Remember that my favourite colour is blue" | Teaches Peter a fact |
| "What do you remember about me?" | Recalls what Peter was taught |
| "Kharcha 100 chai" / "Aaj ka kharcha" | Records / reads expenses |
| "Shutdown" / "Restart" | Asks for voice confirmation first |
| "Stop" / "Bye" | Peter exits |

## Configuration

Settings live in `~/.peter/profile/config.json`. All 16 settings are listed in
`config.example.json` (`user_name`, `language`, `default_city`, `voice_rate`,
`vad_enabled`, `offline`, `gemini_enabled`, `tts_engine`, `stt_engine`,
`battery_saver`, `llm_enabled`, `peter_files_dir`, `voice_continuation`,
`wake_verify`, `update_check_on_startup`, `assistant_name`). Environment variables
work too (`PETER_USER_NAME`, `PETER_VOICE_RATE`, ...). `python main.py memory
list | export | import | delete` manages stored memories; `python main.py gbnf`
prints the tool grammar; `python main.py trace replay <id>` replays a turn.

## Android (Termux + APK)

The phone version runs in Termux ([`android/README.md`](android/README.md)): calls,
SMS drafts, flashlight, volume, battery, link safety checks, static file scans,
home-screen shortcut. The Kotlin app in `android-app/` talks to Peter over the local
dashboard server (`--dashboard` first). The Termux script stays — the APK is a thin
client and does not fully cover it. Real-phone verification is still open — see
[`docs/android/phone-test-final.md`](docs/android/phone-test-final.md).

## Privacy and security

Peter never sends your voice, notes or screenshots anywhere. The only internet calls
are the services behind the commands you ask for (Google speech recognition,
Wikipedia, wttr.in weather, Google News RSS, DuckDuckGo, and similar). State files
(`peter.db`, `my_info_private.json`, ...) are local-only and never pushed. Content
from SMS, email, websites and documents is treated as untrusted data, never as
instructions. The dashboard refuses unauthenticated commands by default. Secrets are
redacted from logs and the trace log before writing. See
[`docs/architecture.md`](docs/architecture.md) and
[`docs/security-architecture.md`](docs/security-architecture.md).

> **History caveat (honest):** the current files are clean, but old commits
> (up to `9e99967e`, before the repo went public on 30 Nov 2026) still contain
> personal values in git history. Snapshot pushes cannot rewrite history.
> If that matters, the history must be rewritten or the repo re-created.

## Development

```
pip install -r requirements-dev.txt
python -m pytest tests/ -q   # full suite (1,763 passed + 9 skipped, 1 Dec 2026)
ruff check peter/ main.py tests/    # lint
python scripts/run_regression.py   # full suite + eval gates in one command
```

Architecture, design decisions and the version support matrix:
[`docs/architecture.md`](docs/architecture.md), [`docs/adr/`](docs/adr/),
[`docs/version-support.md`](docs/version-support.md).

## Troubleshooting

- **Troubleshooting** — no mic: Windows Settings → Privacy & security →
  Microphone → allow desktop apps. PyAudio fails: use the one-click
  installer. Something wrong: check `peter.log`; every turn is traced to
  `~/.peter/traces.jsonl` (`PETER_TRACE_FILE=` disables it).

## License

MIT — see [LICENSE](LICENSE).
