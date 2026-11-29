# JARVIS — Voice Assistant for Windows

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Version](https://img.shields.io/badge/version-2.1.0-green)
![License](https://img.shields.io/badge/license-MIT-lightgrey)
![Platform](https://img.shields.io/badge/platform-Windows-lightblue)

Speak a command, JARVIS listens and acts. Built for Alex's Windows laptop.

## Android (Termux) — JARVIS on your phone

There is a phone version too: [`android/jarvis_android.py`](android/jarvis_android.py).
It runs in Termux on Android — voice commands, calls, SMS drafts, flashlight,
volume, battery, reminders, and social media post drafts (you press Post).
Full setup guide: [`android/README.md`](android/README.md).

## Features

- **Voice in, voice out** — listens on the microphone (Google speech recognition, `en-IN`) and answers with a Windows voice
- **Text mode** — `python main.py --text` types commands instead of speaking; no microphone needed
- **20+ skills** — time, date, websites, apps, search, YouTube, Wikipedia, weather, jokes, calculator, notes, screenshots, volume, lock, system status, IP address, shutdown/restart
- **Safe by design** — shutdown and restart always ask for a voice "yes" first; the calculator only accepts digits and operators, never code
- **Easy to extend** — every skill is one small function in `jarvis/skills.py`; add one and it just works
- **Tested** — the pure logic has tests (`pytest`); every run is logged to `jarvis.log`

## Quick start (Windows laptop, 5 minutes)

**1. Install Python 3.11** — from https://www.python.org/downloads/.
While installing, tick **"Add Python to PATH"**.

**2. Download this repo** — on GitHub click the green **Code** button, then **Download ZIP**, and extract it. Or:
```
git clone https://github.com/therazput1-web/jarvis-voice-assistant.git
```

**3. Install the libraries** — open Command Prompt inside the folder and run:
```
pip install -r requirements.txt
pip install pipwin
pipwin install pyaudio
```
`PyAudio` is the microphone library — plain `pip install pyaudio` often fails on Windows, so `pipwin` is the reliable way.

**4. Run JARVIS**
```
python main.py
```
Allow microphone access when Windows asks. JARVIS will greet you, then listen. Speak clearly, in English (Indian accent works fine).

No microphone handy? Try text mode first:
```
python main.py --text
```

## Commands

| Say this | JARVIS does this |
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
| "Stop" / "Bye" / "Good night" | JARVIS exits |

## Configuration

Copy `config.example.json` to `config.json` and edit it, or set environment variables:

| Setting | `config.json` key | Environment variable |
|---|---|---|
| Your name | `user_name` | `JARVIS_USER_NAME` |
| Assistant's name | `assistant_name` | `JARVIS_ASSISTANT_NAME` |
| Speaking speed | `voice_rate` | `JARVIS_VOICE_RATE` |
| Speech language | `language` | `JARVIS_LANGUAGE` |
| Default city (weather) | `default_city` | `JARVIS_DEFAULT_CITY` |

Other flags: `python main.py --version` prints the version, `python main.py --config my-config.json` uses a different config file.

## Project structure

```
jarvis-voice-assistant/
├── main.py                 # Entry point (python main.py [--text])
├── jarvis.py               # Backwards-compatible launcher (v1)
├── jarvis/
│   ├── __init__.py         # Version
│   ├── assistant.py        # The loop: listen → route → respond
│   ├── skills.py           # All command handlers (the registry)
│   ├── speech.py           # Microphone + voice (lazy imports)
│   ├── config.py           # config.json + environment overrides
│   ├── logging_config.py   # Logs to jarvis.log + console
│   └── utils.py            # Pure helpers (calculator, topic parsing)
├── tests/
│   └── test_skills.py      # pytest tests, no mic/internet needed
├── config.json             # Your settings
├── config.example.json     # Template settings
├── requirements.txt        # Runtime dependencies
├── requirements-dev.txt    # + pytest and ruff
├── pyproject.toml          # Project metadata, pytest/ruff config
├── CHANGELOG.md
└── LICENSE                 # MIT
```

## Adding your own skill

In `jarvis/skills.py`, add a function and decorate it:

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
ruff check jarvis/ tests/    # lint
```

## Troubleshooting

- **"No microphone found"** — plug in a mic or headset, then Windows Settings → Privacy & security → Microphone → allow desktop apps.
- **PyAudio install fails** — make sure you used `pipwin install pyaudio`, and that Python is 3.11 (not 3.13+).
- **JARVIS doesn't understand me** — speak a little slower and closer to the mic; noisy rooms make it harder. Voice recognition needs internet.
- **Voice is too fast or slow** — change `voice_rate` in `config.json` (lower = slower).
- **"Could not reach the internet"** — check Wi-Fi; voice recognition needs internet.
- **Something went wrong?** — check `jarvis.log` in the project folder; it records every command and error.

## Privacy

JARVIS never sends your voice, notes or screenshots anywhere. Notes and screenshots stay in this folder on your laptop. The only internet calls are Google speech recognition, Wikipedia, wttr.in weather, and api.ipify.org — the services behind the commands you ask for.

## Roadmap

- Wake word ("Hey JARVIS") so it only listens when called
- Reminders and alarms
- Opening files and folders by name

## License

MIT — see [LICENSE](LICENSE).
