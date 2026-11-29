# Peter — Voice Assistant for Windows

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Version](https://img.shields.io/badge/version-3.0.0-green)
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

- **Voice in, voice out** — listens on the microphone (Google speech recognition, `en-IN`) and answers with a Windows voice
- **Text mode** — `python main.py --text` types commands instead of speaking; no microphone needed
- **Wake word** — `python main.py --wake-word` waits for "Hey Peter" before listening; `--conversation` keeps listening ~8s for a follow-up without the wake word
- **44 skills** — time, date, websites, apps, search, YouTube, Wikipedia, weather, jokes, calculator, notes, screenshots, volume, lock, system status, IP address, shutdown/restart, plus timer, news, currency, dictionary, unit converter, quotes, Hindi commands, file opener, memory, history, daily reminders, speed test, brightness, window management, directions, translate, cricket scores, Wi-Fi status, voice change, notes search, HUD dashboard, and web Q&A fallback (DuckDuckGo, no key)
- **Safe by design** — shutdown and restart always ask for a voice "yes" first; the calculator only accepts digits and operators, never code
- **Easy to extend** — every skill is one small function in `peter/skills.py`; add one and it just works
- **Tested** — the pure logic has tests (`pytest`); every run is logged to `peter.log`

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

Other flags: `python main.py --version` prints the version, `python main.py --config my-config.json` uses a different config file.

## Project structure

```
peter-voice-assistant/
├── main.py                 # Entry point (python main.py [--text])
├── peter.py               # Backwards-compatible launcher (v1)
├── peter/
│   ├── __init__.py         # Version
│   ├── assistant.py        # The loop: listen → route → respond
│   ├── skills.py           # All command handlers (the registry)
│   ├── speech.py           # Microphone + voice (lazy imports)
│   ├── config.py           # config.json + environment overrides
│   ├── logging_config.py   # Logs to peter.log + console
│   ├── features.py         # Pure helpers (timer, units, memory, ...)
│   ├── knowledge.py        # knowledge.json loader + Alex Q&A
│   ├── hud.py              # Tkinter HUD dashboard
│   └── utils.py            # Pure helpers (calculator, topic parsing)
├── android/
│   ├── peter_android.py    # The whole phone assistant (one script)
│   └── shortcuts/          # Termux:Widget one-tap launchers
├── knowledge.json          # Alex's safe profile facts
├── tests/
│   ├── test_skills.py      # pytest tests, no mic/internet needed
│   ├── test_features.py    # Feature helpers + HUD + speech tests
│   └── test_knowledge.py   # Knowledge base tests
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

Peter never sends your voice, notes or screenshots anywhere. Notes and screenshots stay in this folder on your laptop. The only internet calls are Google speech recognition, Wikipedia, wttr.in weather, api.ipify.org, Google News RSS, open.er-api.com (currency), dictionaryapi.dev, DuckDuckGo instant answers, Cricinfo RSS, MyMemory translation and the Cloudflare speed test — the services behind the commands you ask for. `memory.json`, `history.json`, `schedules.json` and `my_info_private.json` are local-only and never pushed.

**No Gemini AI fallback.** An optional Gemini answer for unmatched questions was considered and left out on purpose: it would need your API key on the laptop and would send your screen to Google for vision — too much risk for a voice assistant. Unmatched questions use the free, key-free DuckDuckGo answers instead.

## Roadmap

- Wake word on the phone too (only if it can be done without draining the battery — the phone listens continuously while running instead)
- Reminders that survive a restart (Termux:Boot / Windows Task Scheduler)

## License

MIT — see [LICENSE](LICENSE).
