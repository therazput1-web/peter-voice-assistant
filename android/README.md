# Peter for Android (Termux)

Peter on your phone — speak a command, it listens and acts. Built for Alex's Samsung Galaxy A15 5G, works on any Android phone with Termux.

## What it can do

| Say this | Peter does this |
|---|---|
| "What is the time?" | Speaks the current time |
| "What is the date today?" | Speaks today's date |
| "Open YouTube / WhatsApp / Instagram / Facebook / Gmail" | Opens that app or site |
| "Open Camera / Settings" | Opens it with a real Android intent |
| "Search for Python tutorial" | Google search in the browser |
| "Play Arijit Singh songs" | Opens the YouTube search for it |
| "Wikipedia APJ Abdul Kalam" | Speaks a short summary |
| "Weather in Example Town" | Speaks the current weather (no API key needed) |
| "Tell me a joke" | Tells a joke — Hindi jokes in Hindi mode, programming jokes in English |
| "Calculate 45 * 12" | Speaks the answer |
| "Good morning" / "Suprabhat" | Time, weather, news, reminders, today's classes in one go |
| "Morning briefing" | Same as good morning, on demand |
| "Set an alarm for 7 am" / "Alarm 7 baje" | Real alarm — notification + vibrate + voice when it fires |
| "Gemini on" / "Gemini off" | Turn the optional Gemini AI fallback on/off (key stays on this device) |
| "Offline mode on" / "Offline mode off" | On-device speech recognition (needs a Vosk model, see below) |
| "Sync export" / "Sync import" | Save/import a sync file to move memory + reminders to your laptop |
| "Take a note buy milk tomorrow" | Saves it in `notes.txt` with date and time |
| "Call 9876543210" | Opens the dialler with the number — you press Call |
| "Text 9876543210 hello" | Opens Messages with the text ready — you press Send |
| "Flashlight on / off" | Turns the torch on or off |
| "Volume up / down / mute" | Changes the media volume |
| "Battery" | Speaks battery level and charging status |
| "System status" | Battery + free storage |
| "What is my IP address?" | Speaks the public IP address |
| "Draft a post for Instagram about Diwali" | Saves the caption to `post-draft.txt` and opens the app — **you** press Post |
| "Remind me in 5 minutes to call mom" | Toast + voice reminder after 5 minutes (only while Peter is running) |
| "Set a timer for 5 minutes" | Spoken alert when it finishes |
| "Latest news" | Top headlines (Google News RSS, no key) |
| "Convert 5 km to miles" / "Convert 100 USD to INR" | Unit / currency converter (no key) |
| "Meaning of serendipity" | Dictionary definition (no key) |
| "Motivate me" | A motivational quote |
| "Samay kya hai?" / "Mausam kaisa hai?" | Hindi commands work too |
| "Mera naam kya hai?" / "Who is Alex?" | Answers from Alex's profile (knowledge.json) |
| "Remember that my favourite colour is blue" | Teaches Peter a fact (local memory.json) |
| "What can you do?" | Lists every skill with an example |
| "Show my history" | Reads back your recent commands |
| "Remind me every day at 7 am to study" | Daily reminder (fires while Peter runs) |
| "Open file report" | Finds and opens a file in Downloads / Documents / DCIM |
| "Take a photo" | Saves a photo to DCIM/Peter (needs camera permission) |
| "Where am I?" | Current location (needs GPS permission) |
| "Copy hello to clipboard" / "What is in my clipboard?" | Clipboard read/write |
| "Vibrate" | Vibrates the phone |
| "WhatsApp 9876543210 hello" | Opens the WhatsApp chat — **you** type and press Send |
| "Check this link <url>" | Link safety: SAFE / SHAK / KHATRA (never opens it) |
| "Phone security check" | Encryption + Termux:API status (only what can be checked) |
| "Check my password strength hunter2" | Rates it (never stored or sent) |
| "Scan for malware" | Scans APKs in Downloads (basic static check, not antivirus) |
| "Pay 500 to mom" | Opens a prefilled UPI payment link — **you** pay with your own UPI PIN in the app |
| "Save payee mom mom@okhdfcbank" | Saves a payee on the phone only |
| "Directions to Example Town" | Opens Google Maps directions |
| "Translate hello to Hindi" | Translation (MyMemory, no key) |
| "Cricket score" | Live scores (Cricinfo RSS, no key) |
| "Which Wi-Fi am I on?" | Current Wi-Fi network |
| "Check my internet speed" | Download speed + ping (no key) |
| "Change my wallpaper" | Random image from your Wallpapers folder |
| "Battery announcements on" | Time + battery every hour (while running) |
| "Change your voice" | Cycles the TTS engine voices |
| "Find in my notes milk" | Searches notes.txt |
| "What is the capital of France?" | Answered from the web (DuckDuckGo) when no skill matches |
| "Stop" / "Bye" | Peter exits |

## Peter knows Alex

Peter keeps Alex's safe profile in `../knowledge.json` — name, hometown,
college, course, YouTube channel, bots, Student Ambassador GID, training —
and answers questions about him: "mera naam kya hai", "mera goal kya hai",
"who is Alex". He never invents facts: an unknown personal question gets
an honest "I don't know".

Teach him more with **"remember that my favourite colour is blue"** —
it goes into a local `memory.json` on the phone (never pushed). Ask
**"what do you remember about me"** to hear it back.

Private details (phone number, date of birth, email addresses) live only
in a local `my_info_private.json` in the repo root on your own machine.
It is gitignored and **never** pushed to the repo.

## Security — phone only, no root needed

| Say this | What happens |
|---|---|
| "Check this link <url>" | Rule-based check (same rules as the Telegram Cyber Safety Bot): http vs https, IP host, short links, risky TLDs, brand spoofing, OTP/password/urgency/prize red flags. Verdict SAFE / SHAK / KHATRA with reasons. **Peter never opens the link.** No API key on the phone, so this is rule-based only. |
| "Phone security check" | Reports what can actually be checked without root: encryption state (`getprop ro.crypto.state`), Termux:API availability. Screen lock and Play Protect say **"could not determine"** — never a faked secure/insecure verdict. |
| "Check my password strength <password>" | Rates it by length and character variety, with tips. **Never stored, never sent, never logged, never echoed back.** |
| Peter PIN lock | A simple PIN for sensitive actions (call, SMS, UPI). Off by default. Set it by creating `android/peter_config.json` on the phone with `{"pin_sha256": "<sha256 of your PIN>"}` — make the hash with `python3 -c "import hashlib; print(hashlib.sha256(b'1234').hexdigest())"`. Peter asks for the PIN by voice/text before the action, up to 3 tries. The file is gitignored and never pushed. The same file can hold `"lang": "en"` to make Peter answer in English instead of Hindi (the `--lang` flag wins over it). |

## Malware scan — phone only

"Scan for malware" (or "check this file <path>") scans APK files in your
Downloads folder. For each `.apk` it opens it as a zip, reads
`AndroidManifest.xml`, and checks the requested permissions and the package
name. It flags dangerous combinations (SEND_SMS + READ_CONTACTS +
RECEIVE_BOOT_COMPLETED, BIND_DEVICE_ADMIN, READ_SMS + INTERNET,
SYSTEM_ALERT_WINDOW + BIND_ACCESSIBILITY_SERVICE, READ_SMS + SEND_SMS) and
suspicious package names that mimic system apps (`systemupdate`,
`googleplay` fakes, `playstore`, `securityupdate`). Verdict SAFE /
SUSPICIOUS per file, with the exact reasons — and it advises you not to
install suspicious ones.

**Honest limit: this is a BASIC static check of APK files before
installing, not a full antivirus. It cannot detect all malware. Real
protection is Google Play Protect (on by default) plus installing only
from the Play Store.**

## UPI payments — phone only

**The only safe and real way.** UPI is mobile-only — the laptop version
cannot do it.

1. Say **"pay 500 to mom"** (or "pay 250 to rahul@okhdfcbank").
2. Peter confirms the amount and recipient **first**, and asks for a
   second confirmation for amounts above ₹1000.
3. If a Peter PIN is set (see Security above), Peter asks for it first.
4. Peter then opens a prefilled UPI payment link
   (`upi://pay?pa=...&pn=...&am=...&cu=INR`) in your UPI app (Google Pay /
   PhonePe / Paytm, whichever is default) with the amount and recipient
   already filled in.
5. **You** complete the payment inside the UPI app with **your own UPI
   PIN**.

**Peter NEVER asks for, stores, types or handles your UPI PIN, and NEVER
auto-sends money.** No app or script can submit a UPI PIN or authorise a
transaction — the PIN only works inside the UPI app's own secure screen —
and a spoken PIN could be overheard or recorded, so Peter must never ask
for it.

Saved payees: **"save payee mom mom@okhdfcbank"** stores a name → UPI ID
in a local-only `payees.json` on the phone (gitignored, never pushed).
The UPI ID must contain `@`.

## Home-screen shortcut — one tap to start Peter

No real APK build — that needs a full Android app and is out of scope.
The standard route is **Termux:Widget**, and Peter now has its own
custom home-screen icon: a dark-navy square with a gold **P** (plus a
microphone mark for voice mode, text lines for text mode), 192×192 —
big enough for high-density screens like the Galaxy A15.

**1. Install Termux:Widget from F-Droid (NOT the Play Store)** — and from
the same F-Droid source as Termux itself, or the widget will not talk to
Termux. Custom icons need Termux:Widget **0.12 or newer** (any recent
F-Droid build has it).

**2. Install the shortcuts and the icons — one command, from the repo:**
```
bash android/shortcuts/install-shortcuts.sh
```
It copies `peter.sh` (voice mode) and `peter-text.sh` (`--text` mode —
type commands, no microphone needed) to `~/.shortcuts/`, and the icon
PNGs to `~/.shortcuts/icons/` (`peter.sh.png`, `peter-text.sh.png`) with
the permissions Termux:Widget expects. Both scripts use an `INSTALL_PATH`
variable at the top — it defaults to `$HOME/peter-voice-assistant`, so
change it if you cloned the repo somewhere else.

Manual alternative (same result): copy the two scripts to `~/.shortcuts/`
and decode the icons yourself —
```
cp android/shortcuts/peter.sh android/shortcuts/peter-text.sh ~/.shortcuts/
mkdir -p ~/.shortcuts/icons
base64 -d android/shortcuts/icons/peter.sh.png.b64 > ~/.shortcuts/icons/peter.sh.png
base64 -d android/shortcuts/icons/peter-text.sh.png.b64 > ~/.shortcuts/icons/peter-text.sh.png
chmod -R a-x,u=rwX,go-rwx ~/.shortcuts/icons
```
The icons ship as base64 text (`.png.b64`) because the repo's push tool
only handles UTF-8 text files — the install script turns them back into
real PNGs on the phone.

**3. Long-press the home screen → Widgets → Termux:Widget → pick "Peter"**
(or "Peter-text"). Tapping it opens Termux and starts Peter listening
immediately — the greeting prints at once and there is no waiting for
the voice to load. Tap "Peter" to start, say "stop" (or press Ctrl+C in
Termux) to turn it off.

**Already had a Peter shortcut?** Remove the old shortcut from the home
screen and add it again after step 2 — Termux:Widget reads the icon
when the shortcut is created, so an old shortcut keeps the old
(default) icon. The scripts themselves are unchanged (`peter.sh`,
`peter-text.sh`, same paths and flags), so your existing setup keeps
working either way.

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
Tap **Allow** when Android asks. This lets Peter save notes and drafts.

**3. Allow the microphone.**
Open Termux:API once (tap its icon), then go to Android Settings → Apps → Termux:API → Permissions → Microphone → Allow. Do the same for Termux itself if it asks.

**4. Install Python, Termux:API tools and the libraries.**
In Termux, run:
```
pkg update
pkg install python termux-api flac
pip install -r android/requirements.txt
```
`pkg install flac` is required — speech recognition converts recordings
with the `flac` tool, and without it every voice command fails. `pip
install` may take a minute. If `pip` is missing, run `pkg install python-pip` first.

On Python 3.13+ (Termux ships 3.14), `requirements.txt` also installs
`audioop-lts` and `standard-aifc`: SpeechRecognition needs the old
`audioop`/`aifc` modules that Python 3.13 removed, and without these two
it fails to import even though pip says "already satisfied".

**5. Get the code.**
- Easiest: on GitHub, open the repo, tap **Code → Download ZIP**, extract it with any file manager, and move the `android` folder into Termux storage (`/sdcard/Download` works, or use `termux-setup-storage` paths).
- Or in Termux: `pkg install git` then `git clone https://github.com/therazput1-web/peter-voice-assistant.git`

**6. Run Peter.**
```
cd peter-voice-assistant/android
python peter_android.py
```
Peter greets you instantly, then listens. Speak in Hindi or English —
Peter understands both, and answers in Hindi by default. There is no
fixed recording time: keep talking, and Peter stops listening about
1.5 seconds after you finish (30 seconds max per command).

Useful flags:
```
python peter_android.py --lang en        # English replies instead of Hindi
python peter_android.py --max-seconds 45 # allow longer commands
python peter_android.py --seconds 15     # fixed-length fallback recording
python peter_android.py --offline        # on-device Vosk recognition (needs a model, see below)
python peter_android.py --gemini         # allow the optional Gemini AI fallback (key on this device only)
python peter_android.py --wake-word      # wait for "Hey Peter" first (off by default, uses more battery)
```

**Try text mode first (no mic needed):**
```
python peter_android.py --text
```
Type your commands instead of speaking. Good for testing.

## Offline mode (Vosk, one-time setup)

1. `pip install vosk`
2. Download a small model once (~40 MB), e.g. `vosk-model-small-hi-0.22.zip` from https://alphacephei.com/vosk/models/ — Hindi, or `vosk-model-small-en-us-0.15.zip` for English.
3. Unzip it to `~/.peter/vosk-model-small-hi-0.22` (your home folder, `.peter` subfolder).
4. Run `python peter_android.py --offline` or say "offline mode on".

Without a model Peter says so plainly and uses Google recognition instead — offline mode is never faked. The model is never in the repo.

## Wake word ("Hey Peter", off by default)

Run `python peter_android.py --wake-word` and Peter waits quietly until
you say "Hey Peter". It is an **energy-gated spotter, not a dedicated
hotword model**: it records short 2-second bursts and only recognises
the loud ones, so a loud TV can wake it, and it uses more battery than
idle — keep the phone charging for long sessions. It is off by default
for that reason. OpenWakeWord is not bundled (it needs a "hey peter"
model file); if you install it, Peter logs that and keeps using the
spotter.

## College timetable

Copy `../timetable.example.json` to `../timetable.json` (repo root) and
fill in **your real** class timings (day → list of
`{"time": "09:00", "subject": "DBMS"}`). The example has placeholder
slots only — no timings were invented. "Good morning" and "morning
briefing" then read today's classes. If `timetable.json` is missing or
empty, Peter says so and the briefing still works.

## Laptop-phone sync

1. On the phone: say "sync export" — writes `peter-sync.json` next to the script.
2. Move that file to the laptop yourself (USB cable, or send the file to yourself).
3. On the laptop: `python main.py sync import` (or say "sync import" to laptop Peter).
4. The other way round works the same ("sync export" on the laptop, "sync import" on the phone).

Merge is newest-wins per memory entry; reminders dedupe. Nothing is uploaded anywhere — no GitHub, no cloud. `memory.json` stays local-only and is never pushed.

## Gemini AI (optional, off by default)

For questions Peter cannot answer, Gemini can answer instead — only when you turn it on, and only with **your own key, stored only on your device**:

1. Get a free key at https://aistudio.google.com/app/apikey (Google AI Studio).
2. Either set the environment variable `PETER_GEMINI_API_KEY=your-key` or put the key alone in a file called `gemini_key.txt` in the repo root (gitignored, never pushed, never logged).
3. Run `python peter_android.py --gemini` or say "gemini on". Say "gemini off" to stop it.

DuckDuckGo stays the default web fallback. Gemini answers are labelled "Gemini AI se" so you know the source. No screen-vision, no key in code.

## How voice works

1. `termux-microphone-record` (Termux:API) records until you stop
   speaking — real voice-activity detection (`webrtcvad`, on-device)
   decides when you finished, so a pause mid-sentence does not cut you
   off (30 seconds max). If live monitoring cannot run, it falls back
   to a fixed 15-second recording.
2. Google speech recognition turns it into text (needs internet) — Hindi
   first (`hi-IN`), then English (`en-IN`) if Hindi gives nothing.
   With `--offline`, on-device Vosk recognition runs instead (needs the
   one-time model above).
3. Peter answers out loud with `termux-tts-speak` (`-l hi-IN` for Hindi
   replies). Speaking runs in a background thread, so a reply never makes
   you wait. If the phone's speech engine fails, Peter falls back
   automatically to espeak-ng (`pkg install espeak-ng`) and then to gTTS
   (mp3 via termux-media-player) — only when every engine fails does
   Peter stay text-only for the session.

If a recording cannot be read, Peter retries once after converting it with
`ffmpeg` (`pkg install ffmpeg` if you want that fallback).

## Reminders — how they work

"Remind me in 5 minutes to call mom" starts a background timer inside the running script. When the time comes, you get a toast message, a vibration and a spoken reminder. **Reminders only fire while Peter is running.** If you close Termux, the reminder is lost (it is still written to `reminders.txt` so you can see what was set).

Want reminders that work even when Peter is closed? That needs Termux:Boot (from F-Droid) to start a script at boot, or `termux-job-scheduler` to run a script on a schedule. That is an optional advanced step — ask and it can be set up.

## Honest limits — please read

- **Power off: not possible.** Android does not let any normal app switch the phone off without root. Peter will tell you this if you ask, instead of pretending. Hold the power button.
- **Screen lock: not included.** There is no reliable non-root way to lock the screen from Termux. Press the power button.
- **Social media: Peter drafts, you post.** It can open Instagram, Facebook or WhatsApp and save a caption + hashtags to `post-draft.txt`, but only you can press Post inside those apps. No app lets an outside script post for you, and anything claiming to do that is either fake or needs your password (never share it).
- **Calls and SMS: Peter opens the app, you press the button.** It opens the dialler with the number filled in, or Messages with the text ready. It never calls or texts by itself.
- **UPI: Peter opens the payment link, you pay with your own PIN.** Peter never asks for, stores, types or handles the UPI PIN and never auto-sends money. A spoken UPI PIN would be unsafe and no app can submit one anyway.
- **Malware scan is a basic static check, not a full antivirus.** Real protection is Google Play Protect + Play Store only.
- **Link check is rule-based only** (no API key on the phone) and never opens the link.
- **Wake word is a lightweight spotter, not a hotword model.** `--wake-word` waits for "Hey Peter" by recording short bursts and recognising only the loud ones — a loud TV can wake it, and it uses more battery than idle. Off by default; keep the phone charging for long sessions.
- **Voice recognition needs internet — unless offline mode is on.** With `--offline` and a downloaded Vosk model, listening works without internet (answers that need the web still do not).
- **Keep Termux open.** Peter only listens while the script is running. Switching to another app pauses it (Android may stop background Termux after a while).
- **Real VAD, not perfect VAD.** Peter now uses webrtcvad to decide when you finished speaking — a pause mid-sentence no longer cuts you off. Very loud steady noise can still look like speech to it, and the 30-second cap stays as a safety net. Speak in one flow, in a reasonably quiet room.
- **Peter's voice depends on the phone.** Spoken replies start with the phone's text-to-speech engine plus the Termux:API app. If `termux-tts-speak` fails, Peter falls back to espeak-ng (`pkg install espeak-ng`) and then gTTS automatically — only when every engine fails does Peter stay text-only. Check the engine in Settings → General management → Text-to-speech, and open the Termux:API app once after installing it.

## Troubleshooting

- **"Termux:API commands were not found"** — Termux:API is not installed, or it was installed from the Play Store. Install it from F-Droid, then open the Termux:API app once.
- **"Could not record" / mic not working** — Settings → Apps → Termux:API → Permissions → Microphone → Allow. Also allow it for Termux. Then try again.
- **"Speech recognition is not installed"** — run `pip install -r android/requirements.txt` again inside the `android` folder. On Python 3.13+ this message can also mean the `audioop`/`aifc` backports are missing: run `python -m pip install audioop-lts standard-aifc` (newer `requirements.txt` already includes them).
- **"FLAC conversion utility not available" / "FLAC नहीं मिला"** — run `pkg install flac` in Termux, then restart Peter. Speech recognition cannot work without it.
- **Peter doesn't understand me** — speak a little slower and closer to the mic, in a quiet room. Try `--text` mode to check the command itself works. Note Peter stops listening ~1.5 seconds after you go quiet, so don't pause mid-sentence.
- **Peter answers in text but never speaks** — the phone's text-to-speech engine or the Termux:API app is not responding. Test it directly: `termux-tts-speak "hello"`. If nothing speaks, check Settings → General management → Text-to-speech (a preferred engine must be set) and open the Termux:API app once.
- **"Could not reach the internet"** — check mobile data / Wi-Fi; voice recognition needs internet.
- **Termux:API commands do nothing** — open the Termux:API app once after installing, and make sure both Termux and Termux:API are the F-Droid versions (same version family). Mixed Play Store + F-Droid installs do not talk to each other.
- **Something went wrong?** — check `peter_android.log` in the `android` folder; it records every command and error.

## Files

| File | What it is |
|---|---|
| `peter_android.py` | The whole assistant — one self-contained script |
| `requirements.txt` | Python libraries it needs |
| `shortcuts/peter.sh` | Termux:Widget one-tap launcher (voice mode) |
| `shortcuts/peter-text.sh` | Termux:Widget one-tap launcher (text mode) |
| `shortcuts/install-shortcuts.sh` | Installs both launchers + custom icons into `~/.shortcuts/` |
| `shortcuts/icons/peter.sh.png.b64` | Voice-mode home-screen icon, 192×192 (base64 PNG) |
| `shortcuts/icons/peter-text.sh.png.b64` | Text-mode home-screen icon, 192×192 (base64 PNG) |
| `notes.txt` | Your saved notes (created when you take the first note) |
| `reminders.txt` | Reminders you set (created on first reminder) |
| `post-draft.txt` | Social media post drafts (created on first draft) |
| `memory.json` | Things you taught Peter (local only, never pushed) |
| `history.json` | Your recent commands (local only, never pushed) |
| `schedules.json` | Your daily reminders (local only, never pushed) |
| `peter_config.json` | Peter PIN hash + optional `"lang"` (local only, never pushed) |
| `payees.json` | Saved UPI payees (local only, never pushed) |
| `../timetable.json` | Your real class timings for the briefing (local only, never pushed) |
| `../timetable.example.json` | Placeholder timetable to copy and fill in |
| `../gemini_key.txt` | Your Gemini API key, if you use it (local only, never pushed) |
| `peter-sync.json` | Sync file to move between laptop and phone (you move it yourself) |
| `peter_android.log` | Activity log |

## Privacy

Your voice recordings stay in the `android` folder on your phone and are deleted after each command is recognised (only the `.peter_rec.wav` file from the last command remains). Notes, reminders and drafts stay on your phone. The only internet calls are Google speech recognition, Wikipedia, wttr.in weather, api.ipify.org, Google News RSS, open.er-api.com (currency), dictionaryapi.dev, DuckDuckGo instant answers, Cricinfo RSS, MyMemory translation and the Cloudflare speed test — the services behind the commands you ask for. `memory.json`, `history.json`, `schedules.json`, `peter_config.json`, `payees.json`, `timetable.json`, `gemini_key.txt` and `peter-sync.json` are local-only and never pushed. Gemini (only when you turn it on) sends only the question text to Google's Gemini API with your own key.
