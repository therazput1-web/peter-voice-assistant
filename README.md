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

- **Agent loop** — Peter plans, acts, observes and verifies over up to 5
  steps (`main.py agent "query"`); write actions are only proposed until
  you confirm them.
- **50 tools** (was 9) — timers, alarms, news, converters, dictionary,
  quotes, reminders, directions, cricket, expenses, deadlines, habits,
  diary, quiz, calls and more, all over one tool layer.
- **Computer automation (Phase 3)** — desktop control (windows,
  keyboard/mouse, launch apps, processes), visual understanding
  (screenshot → description → proposed actions), real headless
  browser automation (Playwright/Chromium, optional), file
  intelligence (search, summaries, duplicates, persistent ranked
  index), coding agent (generate/patch files, run tests), task
  automation builder (record → replay with per-step confirmation),
  and self-verification (every computer step is checked against
  real state before Peter claims success).
- **Real AI brain** — a real embedding model for long-term memory (with an
  honest offline fallback), Hinglish understanding, reference resolution
  ("usko call karo"), 10 specialised agents, and a coding agent (HTML/CSS,
  PDF, system monitoring, clipboard, VS Code, terminal).
- **Cloud model is opt-in only** — the on-device model is the default;
  Gemini/Claude need your explicit opt-in and your own key
  (`main.py brain status` shows the gate).
- **Function calling stays at 6 shipped tools** — the six that clear the
  ≥90% bar on the real on-device model (re-probed 6/6); wider sets are
  measured honestly and do not ship yet.

## Quick start (Windows laptop)

**Option A — one-click installer** (recommended): build it once on Windows —
`python installer\windows\build_installer.py` — and run the produced
`Peter-Setup-4.0.0.exe`. It bundles the PyAudio wheel and installs the rest
with pip. See [`installer/windows/README.md`](installer/windows/README.md).

**Option B — manual:**

1. Install **Python 3.11 or 3.12** from https://www.python.org/downloads/
   (tick "Add Python to PATH"). Python 3.13+ works only with the
   `audioop-lts` + `standard-aifc` backports — see
   [`docs/version-support.md`](docs/version-support.md).
2. Download this repo (GitHub → Code → Download ZIP, or
   `git clone https://github.com/therazput1-web/peter-voice-assistant.git`).
3. Install the libraries (inside the folder):
   ```
   pip install -r requirements.txt
   ```
   `PyAudio` is the microphone library — plain `pip install pyaudio` often
   fails on Windows. If `pipwin.exe` is blocked on your machine (Device
   Guard), use the installer (Option A), which bundles the wheel.
   `webrtcvad` is skipped on purpose (needs MSVC build tools); Peter falls
   back to RMS loudness detection without it.
4. Run Peter:
   ```
   python main.py            # voice mode
   python main.py --text     # type commands instead; no mic needed
   ```

## First run — make Peter yours

```
python main.py setup
```

The wizard asks your name, language and city and creates your local profile
in `~/.peter/profile/` (`config.json` + `knowledge.json`). Or copy the
templates yourself: `knowledge.example.json` → `~/.peter/profile/knowledge.json`,
`config.example.json` → `~/.peter/profile/config.json`, then fill in your own
details. The repo ships placeholders only — no one's personal data is ever
in it, and both files are gitignored and never pushed.

Teach him more with **"remember that my favourite colour is blue"** (stored
in the local SQLite database `~/.peter/profile/peter.db`, never pushed).
Private details (phone number, date of birth, emails) live only in a local
`my_info_private.json` on your own machine — gitignored, never pushed.

## Features

- **Voice in, voice out** — mic + Windows voice; continuous listening with
  on-device voice-activity detection; `--wake-word` waits for "Hey Peter"
- **Hindi and Bhojpuri everywhere** — `--lang hi` / `--lang bho` / `--lang en`
- **130+ commands** — time, date, weather, Wikipedia, jokes, calculator,
  notes, screenshots, volume, lock, system status, timers, alarms, news,
  converters, quiz, expenses, study mode, deadlines, habits, diary,
  reminders, train/PNR status, Gmail, YouTube stats, Telegram — see
  [`docs/commands.md`](docs/commands.md)
- **On-device AI brain** — free-form questions go to a small local model
  (llama.cpp, one-time ~1 GB download); your notes in `~/peter-files/` are
  searchable ("mere notes me DBMS kya hai"). The LLM never invents personal
  facts: a grounding check in code refuses unknown personal questions.
- **Function calling** — 6 shipped tools (the ones that clear the ≥90%
  value-exact bar on the real on-device model); a consequential action
  (timer, expense, ...) is only proposed and runs on your spoken
  `yes <4-digit code>` on the next turn. A bare "yes" never confirms.
- **Laptop–phone sync** — `python main.py sync export` / `sync import` moves
  memory + reminders by a file you move yourself; nothing is uploaded
- **Local web dashboard** — `python main.py --dashboard` serves a status page
  on 127.0.0.1; `POST /command` needs the per-install token in
  `~/.peter/dashboard_token` (printed once)
- **Offline mode / optional Gemini** — `--offline` recognises speech on-device
  with Vosk; `--gemini` asks Gemini when Peter cannot answer (key on this
  device only, off by default)
- **UPI (phone only)** — opens a prefilled payment link in your UPI app; you
  pay with your own UPI PIN inside the app. Peter never touches the PIN.

## Essential commands

| Say this | Peter does this |
|---|---|
| "What is the time?" / "Samay kya hai?" | Speaks the current time |
| "What is the date today?" | Speaks today's date |
| "Weather in Delhi" | Current weather (no API key) |
| "Wikipedia APJ Abdul Kalam" | Speaks a short summary |
| "Tell me a joke" | Tells a programming joke |
| "Calculate 45 * 12" / "What is 5 plus 5" | Speaks the answer |
| "Set a timer for 5 minutes" / "Set an alarm for 7 am" | Timer / alarm (asks first) |
| "Good morning" | Time, weather, news, reminders, classes |
| "Remind me every day at 7 am to study" | Daily reminder |
| "Remember that my favourite colour is blue" | Teaches Peter a fact |
| "What do you remember about me?" | Recalls what Peter was taught |
| "Kharcha 100 chai" / "Aaj ka kharcha" | Records / reads expenses |
| "Open YouTube / Google / Gmail" | Opens that site |
| "Shutdown" / "Restart" | Asks for voice confirmation first |
| "Emergency stop" | Stops Peter starting anything new until "emergency resume" |
| "Stop" / "Bye" | Peter exits |

## Configuration

Settings live in `~/.peter/profile/config.json` (or `config.json` next to the
project files). Environment variables work too (`PETER_USER_NAME`,
`PETER_VOICE_RATE`, `PETER_LANGUAGE`, `PETER_DEFAULT_CITY`, ... — see
`config.example.json`). `python main.py memory list | export | import |
delete` manages stored memories; `python main.py gbnf` prints the tool
grammar; `python main.py trace replay <id>` replays a recorded turn.

## Android (Termux + APK)

The phone version runs in Termux ([`android/README.md`](android/README.md)):
calls, SMS drafts, flashlight, volume, battery, link safety checks, malware
scans, home-screen shortcut. The Kotlin app in `android-app/` talks to Peter
over the local dashboard server (`--dashboard` first). The Termux script
stays — the APK is a thin client and does not fully cover it
([`docs/architecture.md`](docs/architecture.md)).

## Privacy and security

Peter never sends your voice, notes or screenshots anywhere. The only
internet calls are the services behind the commands you ask for (Google
speech recognition, Wikipedia, wttr.in weather, Google News RSS, DuckDuckGo,
and similar). State files (`peter.db`, `memory.json`, `expenses.json`,
`my_info_private.json`, ...) are local-only and never pushed. Content from
SMS, email, websites and documents is treated as untrusted data, never as
instructions. The dashboard refuses unauthenticated commands by default.
See [`docs/architecture.md`](docs/architecture.md).

## Development

```
pip install -r requirements-dev.txt
python -m pytest tests/ -q   # full suite
ruff check peter/ main.py tests/    # lint
python evals/run_eval.py     # offline evals (200 prompts, report in evals/reports/)
```

Architecture, design decisions and the version support matrix:
[`docs/architecture.md`](docs/architecture.md),
[`docs/adr/`](docs/adr/),
[`docs/version-support.md`](docs/version-support.md).

## Troubleshooting

- **"No microphone found"** — plug in a mic, then Windows Settings →
  Privacy & security → Microphone → allow desktop apps.
- **PyAudio install fails** — use the one-click installer, or install the
  wheel from `installer/windows/`; do not rely on `pipwin.exe`.
- **Peter doesn't understand me** — speak slower and closer to the mic.
- **Something went wrong?** — check `peter.log`; every turn is also traced
  to `~/.peter/traces.jsonl` (`PETER_TRACE_FILE=` disables it).

## License

MIT — see [LICENSE](LICENSE).
