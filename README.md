# Peter — Voice Assistant for Windows

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Version](https://img.shields.io/badge/version-3.2.0-green)
![License](https://img.shields.io/badge/license-MIT-lightgrey)
![Platform](https://img.shields.io/badge/platform-Windows-lightblue)

Speak a command, Peter listens and acts. Built for Alex's Windows laptop.

## Android (Termux) — Peter on your phone

There is a phone version too: [`android/peter_android.py`](android/peter_android.py).
It runs in Termux on Android — voice commands, calls, SMS drafts, flashlight,
volume, battery, reminders, social media post drafts (you press Post),
**UPI payments** (opens a prefilled payment link in your UPI app — you pay
with your own UPI PIN inside the app; Peter never touches the PIN), link
safety checks, malware scans, and a home-screen shortcut via Termux:Widget.
Full setup guide: [`android/README.md`](android/README.md).
UPI is mobile-only — the laptop version cannot do it.

## Peter knows Alex

Peter keeps Alex's safe profile in [`knowledge.json`](knowledge.json) —
name, hometown, college, course, YouTube channel, bots, Student Ambassador
GID, training — and answers questions about him: "mera naam kya hai",
"main kahan padhta hoon", "mera goal kya hai", "who is Alex". He never
invents facts: an unknown personal question gets an honest "I don't know".

Teach him more with **"remember that my favourite colour is blue"** —
it goes into a local `memory.json` (never pushed). Ask
**"what do you remember about me"** to hear it back.

Private details (phone number, date of birth, email addresses) live only
in a local `my_info_private.json` on your own machine. It is gitignored
and **never** pushed to the repo.

## Features

- **Voice in, voice out** — listens on the microphone (Google speech recognition, `en-IN`) and answers with a Windows voice. Continuous listening uses real voice-activity detection (`webrtcvad`, on-device) — a pause mid-sentence no longer cuts you off
- **Text mode** — `python main.py --text` types commands instead of speaking; no microphone needed
- **Wake word** — `python main.py --wake-word` waits for "Hey Peter" before listening; `--conversation` keeps listening ~8s for a follow-up without the wake word
- **Hindi everywhere** — `--lang hi` makes every skill reply Hindi (laptop default is English; the phone defaults to Hindi). `--lang en` switches back
- **53 skills** — time, date, websites, apps, search, YouTube, Wikipedia, weather, jokes, calculator, notes, screenshots, volume, lock, system status, IP address, shutdown/restart, plus timer, alarm, news, currency, dictionary, unit converter, quotes, Hindi commands, file opener, memory, history, daily reminders, speed test, brightness, window management, directions, translate, cricket scores, Wi-Fi status, voice change, notes search, HUD dashboard, good-morning routine, morning briefing, and web Q&A fallback (DuckDuckGo, no key)
- **Offline mode** — `python main.py --offline` recognises speech on-device with Vosk (needs a one-time model download, see below); Google stays the default
- **Optional Gemini AI** — `python main.py --gemini` (or "gemini on") asks Gemini when Peter cannot answer; your key stays on this device only, off by default
- **Laptop-phone sync** — `python main.py sync export` / `sync import` moves taught memory + reminders between devices by a file you move yourself; nothing is ever uploaded
- **Safe by design** — shutdown and restart always ask for a voice "yes" first; the calculator only accepts digits and operators, never code
- **Easy to extend** — every skill is one small function in `peter/skills.py`; add one and it just works
- **Tested** — 212 tests (`pytest`); every run is logged to `peter.log`

## What's new in 3.2.0

- Real voice-activity detection (webrtcvad) instead of loudness for continuous listening
- Full Hindi replies for every skill (`--lang hi` / `--lang en`)
- "Good morning" routine and "morning briefing" (time, weather, news, reminders, today's classes)
- Alarm ("set alarm 7 am"), TTS backup engines (pyttsx3 → espeak → gTTS)
- Offline mode with Vosk (`--offline`), optional Gemini fallback (`--gemini`, off by default)
- College timetable from `timetable.json` (see `timetable.example.json` — fill your real timings)
- Laptop-phone sync by a local file (`sync export` / `sync import`)
- See [CHANGELOG.md](CHANGELOG.md) for the full list.

## Quick start (Windows laptop, 5 minutes)

**1. Install Python 3.11** — from https://www.python.org/downloads/.
While installing, tick **"Add Python to PATH"**.

**2. Download this repo** — on GitHub click the green **Code** button, then **Download ZIP**, and extract it. Or:
```
git clone https://github.com/therazput1-web/peter-voice-assistant.git
```

**3. Install the libraries** — open Command Prompt inside the folder and run:
```
pip install -r requirements.txt
pip install pipwin
pipwin install pyaudio
```
`PyAudio` is the microphone library — plain `pip install pyaudio` often fails on Windows, so `pipwin` is the reliable way.

**4. Run Peter**
```
python main.py
```
Allow microphone access when Windows asks. Peter will greet you, then listen. Speak clearly, in English (Indian accent works fine).

No microphone handy? Try text mode first:
```
python main.py --text
```

## Commands

| Say this | Peter does this |
|---|---|
| "What is the time?" | Speaks the current time |
| "What is the date today?" | Speaks today's date |
| "Open YouTube / Google / Gmail / WhatsApp / GitHub / LinkedIn" | Opens that site in the browser |
| "Open Notepad / Calculator / Paint / Chrome" | Opens that app |
| "Search for Python tutorial" | Google search in the browser |
| "Play Arijit Singh songs" | Opens the YouTube search for it |
| "Wikipedia APJ Abdul Kalam" | Speaks a short summary |
| "Weather in Example Town" | Speaks the current weather (no API key needed) |
| "Tell me a joke" | Tells a programming joke |
| "Calculate 45 * 12" | Speaks the answer |
| "Take a note buy milk tomorrow" | Saves it in `notes.txt` with date and time |
| "Take a screenshot" | Saves a screenshot in `screenshots/` |
| "Volume up / volume down / mute" | Changes the system volume |
| "Lock the screen" | Locks Windows |
| "System status" | Speaks battery, CPU and memory usage |
| "What is my IP address?" | Speaks the public IP address |
| "Shutdown" / "Restart" | Asks for voice confirmation first, then does it |
| "Set a timer for 5 minutes" | Starts a timer, speaks when it finishes |
| "Set an alarm for 7 am" | Alarm for a clock time, speaks when it fires |
| "Good morning" / "Suprabhat" | Time, weather, news, reminders, today's classes in one go |
| "Morning briefing" | Same as good morning, on demand |
| "Gemini on" / "Gemini off" | Turn the optional Gemini AI fallback on/off (key stays on this device) |
| "Offline mode on" / "Offline mode off" | On-device speech recognition (needs a Vosk model, see below) |
| "Sync export" / "Sync import" | Save/import a sync file to move memory + reminders to your phone |
| "Latest news" | Reads the top headlines (Google News RSS, no key) |
| "Convert 5 km to miles" / "Convert 100 USD to INR" | Unit / currency converter (no key) |
| "Meaning of serendipity" | Dictionary definition (dictionaryapi.dev, no key) |
| "Motivate me" | A motivational quote |
| "Samay kya hai?" / "Mausam kaisa hai?" | Hindi commands work too (samay, mausam, kholo, ...) |
| "Mera naam kya hai?" / "Who is Alex?" | Answers from Alex's profile (knowledge.json) |
| "Remember that my favourite colour is blue" | Teaches Peter a fact (local memory.json) |
| "What do you remember about me?" | Recalls what Peter was taught |
| "What can you do?" | Lists every skill with an example |
| "Show my history" | Reads back your recent commands |
| "Remind me every day at 7 am to study" | Daily reminder (fires while Peter runs) |
| "Open file report" | Finds and opens a file in Desktop / Documents / Downloads |
| "Play Tum Hi Ho" | Plays it from ~/Music if it is there, else YouTube |
| "Check my internet speed" | Download speed + ping (no key) |
| "Brightness 70%" / "Brightness up" | Screen brightness (Windows only) |
| "Minimise window" / "Switch to Chrome" / "Close window" | Window management (Windows only) |
| "Directions to Example Town" | Opens Google Maps directions |
| "Translate hello to Hindi" | Translation (MyMemory, no key) |
| "Cricket score" | Live scores (Cricinfo RSS, no key) |
| "Which Wi-Fi am I on?" | Current Wi-Fi network + signal (Windows) |
| "Change your voice" | Cycles the installed Windows voices |
| "Find in my notes milk" | Searches notes.txt |
| "Show dashboard" | Opens the HUD dashboard window |
| "What is the capital of France?" | Answered from the web (DuckDuckGo) when no skill matches |
| "Stop" / "Bye" / "Good night" | Peter exits |

## Configuration

Copy `config.example.json` to `config.json` and edit it, or set environment variables:

| Setting | `config.json` key | Environment variable |
|---|---|---|
| Your name | `user_name` | `PETER_USER_NAME` |
| Assistant's name | `assistant_name` | `PETER_ASSISTANT_NAME` |
| Speaking speed | `voice_rate` | `PETER_VOICE_RATE` |
| Speech language | `language` | `PETER_LANGUAGE` |
| Default city (weather) | `default_city` | `PETER_DEFAULT_CITY` |
| Real voice detection (default on) | `vad_enabled` | `PETER_VAD` |
| Offline mode (default off) | `offline` | `PETER_OFFLINE` |
| Gemini fallback (default off) | `gemini_enabled` | `PETER_GEMINI` |

Other flags: `python main.py --version` prints the version, `python main.py --config my-config.json` uses a different config file, `python main.py --offline` / `--gemini` / `--lang hi` turn those modes on for one run.

## Offline mode (Vosk, one-time setup)

1. `pip install vosk`
2. Download a small model once (~40 MB), e.g. `vosk-model-small-hi-0.22.zip` from https://alphacephei.com/vosk/models/ — Hindi, or `vosk-model-small-en-us-0.15.zip` for English.
3. Unzip it to `~/.peter/vosk-model-small-hi-0.22` (your home folder, `.peter` subfolder).
4. Run `python main.py --offline` or say "offline mode on".

Without a model Peter says so plainly and uses Google recognition instead — offline mode is never faked. The model is never in the repo.

## College timetable

Copy `timetable.example.json` to `timetable.json` and fill in **your real** class timings (day → list of `{"time": "09:00", "subject": "DBMS"}`). The example has placeholder slots only — no timings were invented. "Good morning" and "morning briefing" then read today's classes. If `timetable.json` is missing or empty, Peter says so and the briefing still works.

## Laptop-phone sync

1. On the laptop: `python main.py sync export` (or say "sync export") — writes `peter-sync.json`.
2. Move that file to the phone yourself (USB cable, or send the file to yourself).
3. On the phone: say "sync import" (the file must be next to the phone script, or give the path: "sync import /path/to/peter-sync.json").
4. The other way round works the same ("sync export" on the phone, "sync import" on the laptop).

Merge is newest-wins per memory entry; reminders dedupe. Nothing is uploaded anywhere — no GitHub, no cloud. `memory.json` stays local-only and is never pushed.

## Gemini AI (optional, off by default)

For questions Peter cannot answer, Gemini can answer instead — only when you turn it on, and only with **your own key, stored only on your device**:

1. Get a free key at https://aistudio.google.com/app/apikey (Google AI Studio).
2. Either set the environment variable `PETER_GEMINI_API_KEY=your-key` or put the key alone in a file called `gemini_key.txt` next to `main.py` (gitignored, never pushed, never logged).
3. Run `python main.py --gemini` or say "gemini on". Say "gemini off" to stop it.

DuckDuckGo stays the default web fallback. Gemini answers are labelled "AI se" / "From Gemini AI" so you know the source. No screen-vision, no key in code.

## Project structure

```
peter-voice-assistant/
├── main.py                 # Entry point (python main.py [--text])
├── peter.py               # Backwards-compatible launcher (v1)
├── peter/
│   ├── __init__.py         # Version
│   ├── assistant.py        # The loop: listen → route → respond
│   ├── skills.py           # All command handlers (the registry)
│   ├── speech.py           # Microphone + voice (lazy imports, TTS fallback, VAD listen)
│   ├── config.py           # config.json + environment overrides
│   ├── logging_config.py   # Logs to peter.log + console
│   ├── features.py         # Pure helpers (timer, alarm, timetable, units, memory, ...)
│   ├── strings.py          # Spoken replies in English + Hindi
│   ├── vad.py              # Real voice-activity detection (webrtcvad)
│   ├── gemini.py           # Optional Gemini AI fallback (off by default)
│   ├── offline.py          # Offline recognition with Vosk
│   ├── sync.py             # Laptop-phone sync (local file, nothing uploaded)
│   ├── knowledge.py        # knowledge.json loader + Alex Q&A
│   ├── hud.py              # Tkinter HUD dashboard
│   └── utils.py            # Pure helpers (calculator, topic parsing)
├── android/
│   ├── peter_android.py    # The whole phone assistant (one script)
│   └── shortcuts/          # Termux:Widget one-tap launchers
├── knowledge.json          # Alex's safe profile facts
├── timetable.example.json  # Copy to timetable.json, fill your real classes
├── tests/
│   ├── test_skills.py      # pytest tests, no mic/internet needed
│   ├── test_features.py    # Feature helpers + HUD + speech tests
│   ├── test_knowledge.py   # Knowledge base tests
│   ├── test_vad.py         # Real VAD + segmenter (synthetic audio)
│   ├── test_strings.py     # Hindi/English reply parity
│   ├── test_sync.py        # Sync export/import + merge
│   ├── test_gemini.py      # Gemini fallback (mocked HTTP)
│   ├── test_offline.py     # Offline recognition (fake Vosk module)
│   ├── test_timetable.py   # Alarm parsing + timetable + Hindi dates
│   └── test_v32.py         # v3.2.0 integration tests
├── config.json             # Your settings
├── config.example.json     # Template settings
├── requirements.txt        # Runtime dependencies
├── requirements-dev.txt    # + pytest and ruff
├── pyproject.toml          # Project metadata, pytest/ruff config
├── CHANGELOG.md
└── LICENSE                 # MIT
```

## Adding your own skill

In `peter/skills.py`, add a function and decorate it:

```python
@command(["remind me"], "Set a reminder")
def remind(ctx, query):
    ctx.say("Reminder feature coming soon.")
```

That is all — no other file needs to change. `ctx.say()` speaks, `ctx.ask()` asks a question and listens for the answer.

## Development

```
pip install -r requirements-dev.txt
python -m pytest tests/ -q   # run the tests
ruff check peter/ tests/    # lint
```

## Troubleshooting

- **"No microphone found"** — plug in a mic or headset, then Windows Settings → Privacy & security → Microphone → allow desktop apps.
- **PyAudio install fails** — make sure you used `pipwin install pyaudio`, and that Python is 3.11 (not 3.13+).
- **Peter doesn't understand me** — speak a little slower and closer to the mic; noisy rooms make it harder. Voice recognition needs internet.
- **Voice is too fast or slow** — change `voice_rate` in `config.json` (lower = slower).
- **"Could not reach the internet"** — check Wi-Fi; voice recognition needs internet.
- **Something went wrong?** — check `peter.log` in the project folder; it records every command and error.

## Privacy

Peter never sends your voice, notes or screenshots anywhere. Notes and screenshots stay in this folder on your laptop. The only internet calls are Google speech recognition, Wikipedia, wttr.in weather, api.ipify.org, Google News RSS, open.er-api.com (currency), dictionaryapi.dev, DuckDuckGo instant answers, Cricinfo RSS, MyMemory translation and the Cloudflare speed test — the services behind the commands you ask for. `memory.json`, `history.json`, `schedules.json`, `timetable.json`, `gemini_key.txt`, `peter-sync.json` and `my_info_private.json` are local-only and never pushed.

**Gemini AI fallback (optional, off by default).** Turned on only with `--gemini` or "gemini on", it sends only the question text to Google's Gemini API with your own key (stored only on your device, never logged). It never sees your screen. DuckDuckGo stays the default web fallback.

## Roadmap

- Reminders that survive a restart (Termux:Boot / Windows Task Scheduler)

## License

MIT — see [LICENSE](LICENSE).
