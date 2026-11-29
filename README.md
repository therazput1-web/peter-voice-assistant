# JARVIS — Voice Assistant for Windows

Speak a command, JARVIS listens and acts. Built for Alex's Windows laptop.

## What it can do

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
| "Shutdown" / "Restart" | Asks for voice confirmation first, then does it |
| "Stop" / "Bye" / "Good night" | JARVIS exits |

## Setup (Windows laptop, 5 minutes)

**1. Install Python**
- Download Python 3.11 from https://www.python.org/downloads/
- While installing, tick **"Add Python to PATH"** — this step is important.

**2. Download this repo**
- On GitHub, click the green **Code** button, then **Download ZIP**, and extract it.
- Or with git: `git clone https://github.com/therazput1-web/jarvis-voice-assistant.git`

**3. Install the needed libraries**
- Open Command Prompt inside the extracted folder and run:
  ```
  pip install -r requirements.txt
  pip install pipwin
  pipwin install pyaudio
  ```
  `PyAudio` is the microphone library — plain `pip install pyaudio` often fails
  on Windows, so `pipwin` is the reliable way.

**4. Run JARVIS**
```
python jarvis.py
```
- Allow microphone access when Windows asks.
- JARVIS will greet you, then listen. Speak clearly, in English (Indian accent works fine).

## Customise it

- Open `config.json` to change your name, JARVIS's name, speaking speed (`voice_rate`), or default city for weather.
- To add your own command, open `jarvis.py` and add a new branch in the `handle()` function — see the examples already there.

## Troubleshooting

- **"No microphone found"** — plug in a mic or headset, then Windows Settings → Privacy & security → Microphone → allow desktop apps.
- **PyAudio install fails** — make sure you used `pipwin install pyaudio`, and that Python is 3.11 (not 3.13+).
- **JARVIS doesn't understand me** — speak a little slower and closer to the mic; noisy rooms make it harder. It uses Google's speech recognition, so internet is required.
- **Voice is too fast or slow** — change `voice_rate` in `config.json` (lower = slower).
- **"Could not reach the internet"** — check Wi-Fi; voice recognition needs internet.

## Safety

- Shutdown and restart always ask for a voice "yes" first — JARVIS never switches the laptop off on a misunderstood command.
- JARVIS never sends your voice, notes or screenshots anywhere. Notes and screenshots stay in this folder on your laptop.
