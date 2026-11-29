# JARVIS for Android (Termux)

JARVIS on your phone — speak a command, it listens and acts. Built for Alex's Samsung Galaxy A15 5G, works on any Android phone with Termux.

## What it can do

| Say this | JARVIS does this |
|---|---|
| "What is the time?" | Speaks the current time |
| "What is the date today?" | Speaks today's date |
| "Open YouTube / WhatsApp / Instagram / Facebook / Gmail" | Opens that app or site |
| "Open Camera / Settings" | Opens it with a real Android intent |
| "Search for Python tutorial" | Google search in the browser |
| "Play Arijit Singh songs" | Opens the YouTube search for it |
| "Wikipedia APJ Abdul Kalam" | Speaks a short summary |
| "Weather in Example Town" | Speaks the current weather (no API key needed) |
| "Tell me a joke" | Tells a programming joke |
| "Calculate 45 * 12" | Speaks the answer |
| "Take a note buy milk tomorrow" | Saves it in `notes.txt` with date and time |
| "Call 9876543210" | Opens the dialler with the number — you press Call |
| "Text 9876543210 hello" | Opens Messages with the text ready — you press Send |
| "Flashlight on / off" | Turns the torch on or off |
| "Volume up / down / mute" | Changes the media volume |
| "Battery" | Speaks battery level and charging status |
| "System status" | Battery + free storage |
| "What is my IP address?" | Speaks the public IP address |
| "Draft a post for Instagram about Diwali" | Saves the caption to `post-draft.txt` and opens the app — **you** press Post |
| "Remind me in 5 minutes to call mom" | Toast + voice reminder after 5 minutes (only while JARVIS is running) |
| "Stop" / "Bye" | JARVIS exits |

## Setup — step by step

**1. Install Termux and Termux:API from F-Droid — NOT the Play Store.**
The Play Store build of Termux is old and broken. Do this:
- Open Chrome on your phone and go to https://f-droid.org
- Download and install the F-Droid app, then open it
- In F-Droid, search **Termux** and install it
- In F-Droid, search **Termux:API** and install it too

**2. Open Termux and give it storage access.**
```
termux-setup-storage
```
Tap **Allow** when Android asks. This lets JARVIS save notes and drafts.

**3. Allow the microphone.**
Open Termux:API once (tap its icon), then go to Android Settings → Apps → Termux:API → Permissions → Microphone → Allow. Do the same for Termux itself if it asks.

**4. Install Python and the libraries.**
In Termux, run:
```
pkg update
pkg install python
pip install -r android/requirements.txt
```
`pip install` may take a minute. If `pip` is missing, run `pkg install python-pip` first.

**5. Get the code.**
- Easiest: on GitHub, open the repo, tap **Code → Download ZIP**, extract it with any file manager, and move the `android` folder into Termux storage (`/sdcard/Download` works, or use `termux-setup-storage` paths).
- Or in Termux: `pkg install git` then `git clone https://github.com/therazput1-web/jarvis-voice-assistant.git`

**6. Run JARVIS.**
```
cd jarvis-voice-assistant/android
python jarvis_android.py
```
JARVIS will greet you, then listen. Speak clearly, in English (Indian accent works fine). Each command records about 8 seconds — speak right after it says "Listening...".

**Try text mode first (no mic needed):**
```
python jarvis_android.py --text
```
Type your commands instead of speaking. Good for testing.

## How voice works

1. `termux-microphone-record` (Termux:API) records a few seconds of audio.
2. Google speech recognition turns it into text (needs internet).
3. JARVIS answers out loud with `termux-tts-speak`.

If a recording cannot be read, JARVIS retries once after converting it with `ffmpeg` (`pkg install ffmpeg` if you want that fallback).

## Reminders — how they work

"Remind me in 5 minutes to call mom" starts a background timer inside the running script. When the time comes, you get a toast message, a vibration and a spoken reminder. **Reminders only fire while JARVIS is running.** If you close Termux, the reminder is lost (it is still written to `reminders.txt` so you can see what was set).

Want reminders that work even when JARVIS is closed? That needs Termux:Boot (from F-Droid) to start a script at boot, or `termux-job-scheduler` to run a script on a schedule. That is an optional advanced step — ask and it can be set up.

## Honest limits — please read

- **Power off: not possible.** Android does not let any normal app switch the phone off without root. JARVIS will tell you this if you ask, instead of pretending. Hold the power button.
- **Screen lock: not included.** There is no reliable non-root way to lock the screen from Termux. Press the power button.
- **Social media: JARVIS drafts, you post.** It can open Instagram, Facebook or WhatsApp and save a caption + hashtags to `post-draft.txt`, but only you can press Post inside those apps. No app lets an outside script post for you, and anything claiming to do that is either fake or needs your password (never share it).
- **Calls and SMS: JARVIS opens the app, you press the button.** It opens the dialler with the number filled in, or Messages with the text ready. It never calls or texts by itself.
- **Voice recognition needs internet.** Without internet, only `--text` mode works.
- **Keep Termux open.** JARVIS only listens while the script is running. Switching to another app pauses it (Android may stop background Termux after a while).

## Troubleshooting

- **"Termux:API commands were not found"** — Termux:API is not installed, or it was installed from the Play Store. Install it from F-Droid, then open the Termux:API app once.
- **"Could not record" / mic not working** — Settings → Apps → Termux:API → Permissions → Microphone → Allow. Also allow it for Termux. Then try again.
- **"Speech recognition is not installed"** — run `pip install -r android/requirements.txt` again inside the `android` folder.
- **JARVIS doesn't understand me** — speak a little slower and closer to the mic, in a quiet room. Try `--text` mode to check the command itself works.
- **"Could not reach the internet"** — check mobile data / Wi-Fi; voice recognition needs internet.
- **Termux:API commands do nothing** — open the Termux:API app once after installing, and make sure both Termux and Termux:API are the F-Droid versions (same version family). Mixed Play Store + F-Droid installs do not talk to each other.
- **Something went wrong?** — check `jarvis_android.log` in the `android` folder; it records every command and error.

## Files

| File | What it is |
|---|---|
| `jarvis_android.py` | The whole assistant — one self-contained script |
| `requirements.txt` | Python libraries it needs |
| `notes.txt` | Your saved notes (created when you take the first note) |
| `reminders.txt` | Reminders you set (created on first reminder) |
| `post-draft.txt` | Social media post drafts (created on first draft) |
| `jarvis_android.log` | Activity log |

## Privacy

Your voice recordings stay in the `android` folder on your phone and are deleted after each command is recognised (only the `.jarvis_rec.wav` file from the last command remains). Notes, reminders and drafts stay on your phone. The only internet calls are Google speech recognition, Wikipedia, wttr.in weather and api.ipify.org — the services behind the commands you ask for.
