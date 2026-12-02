# Peter for Android (Termux)

Peter on your phone — speak a command, it listens and acts. Built for the user's Samsung Galaxy A15 5G, works on any Android phone with Termux.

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
| "Weather in Delhi" | Speaks the current weather (no API key needed) |
| "Tell me a joke" | Tells a joke — Hindi jokes in Hindi mode, programming jokes in English |
| "Calculate 45 * 12" | Speaks the answer |
| "Good morning" / "Suprabhat" | Time, weather, news, reminders, today's classes in one go |
| "Morning briefing" | Same as good morning, on demand |
| "Set an alarm for 7 am" / "Alarm 7 baje" | Real alarm — notification + vibrate + voice when it fires |
| "Gemini on" / "Gemini off" | Turn the optional Gemini AI fallback on/off (key stays on this device) |
| "LLM on" / "LLM off" / "LLM status" | Turn the on-device LLM brain on/off, or check whether its model is downloaded (needs the one-time ~1 GB download, see below) |
| "Mere notes me DBMS kya hai" | Answer from your own notes, quiz banks and files (second brain, local only) |
| "Rebuild my notes" | Re-index your notes after adding files to `~/peter-files/` |
| "Offline mode on" / "Offline mode off" | On-device speech recognition (needs a Vosk model, see below) |
| "Sync export" / "Sync import" | Save/import a sync file to move memory + reminders to your laptop |
| "Take a note buy milk tomorrow" | Saves it in `notes.txt` with date and time |
| "Call 9876543210" | Opens the dialler with the number — you press Call |
| "Call mom" / "Mom ko call karo" | Finds Mom in your contacts (Termux contacts first, contacts.json fallback) and opens the dialler — you press Call |
| "Text 9876543210 hello" | Opens Messages with the text ready — you press Send |
| "Mere message padho" | Reads your latest unread SMS out loud (needs the SMS permission) |
| "Reply hello, coming home" | Replies to the last SMS you read (PIN + voice checked) |
| "Kharcha 100 chai" / "100 rupay kharcha likh lo" | Records a ₹100 expense |
| "Aaj ka kharcha" / "Is mahine ka kharcha" / "Kharcha summary" | Speaks today's / this month's totals |
| "Study mode" / "Padhai mode" | 25-minute focus timer, then a 5-minute break (notification + vibrate + voice) |
| "Assignment DBMS 10 December yaad rakhna" | Remembers the deadline; the morning briefing lists upcoming ones |
| "Exam countdown" | Days left to your stored exam date |
| "Bhojpuri" / "Speak Hindi" / "Speak English" | Switches Peter's replies (Bhojpuri is Roman script, read by the Hindi voice) |
| "Piper voice" / "Normal voice" | Natural Hindi voice on/off (needs the one-time voice download) |
| "Dashboard on" / "Web dashboard" | Read-only status page on the phone itself (127.0.0.1 only) |
| "Meri awaaz seekho" | Learns your voice — sensitive actions then check it is you (experimental) |
| "Hotword on" / "Hotword off" | Real "Hey Peter" wake-word model on/off (needs the decoded model, see below) |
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
| "Mera naam kya hai?" / "Who am I?" | Answers from your profile (`~/.peter/profile/knowledge.json`) |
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
| "Directions to Delhi" | Opens Google Maps directions |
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
| "Meri train kahan hai?" / "PNR status 1234567890" | Train / PNR status (needs a provider API key, see below — live data depends on the provider and may be delayed) |
| "Quiz me on DBMS" / "Mujhse sawal poocho" | Quiz mode — questions one by one from `quiz/*.json` (DBMS, Networks, Python), score kept |
| "Is photo me kya likha hai?" | Reads the text in the latest photo with Tesseract (needs `pkg install tesseract`, see below) |
| "Emergency" / "SOS" / "Madad" | **Real SOS:** sends an SMS with live GPS location to your saved emergency contact (see below — NOT PIN-gated, by design) |
| "Roz subah 7 baje alarm" / "Mere alarm dikhao" / "Alarm band karo" | Daily recurring alarm / list them / cancel one (fires while Peter runs) |
| "5 minute baad phir yaad dilana" / "Snooze" | Snoozes the reminder/alarm that just fired |
| "Habit exercise add karo" / "Aaj exercise ho gaya" / "Meri streak dikhao" | Habit tracker with streaks |
| "Aaj ka diary" / "Din ka summary" | Speaks today back: expenses, Pomodoros, habits, reminders, deadlines |
| "Nudges on" / "Nudges off" | Proactive reminders while Peter runs: exam tomorrow/today, class in 30 min, deadline today/in 2 days |
| "Telegram on" / "Telegram off" | Peter on Telegram too (needs its own bot from BotFather — NOT your another assistant's bot) |
| "Mere kitne subscriber hain?" / "Channel stats" | alex-plays channel stats (needs a YouTube API key, see below) |
| "Mere kitne email aaye?" / "Email dikhao" | Unread Gmail count + latest 3 (needs an app password, see below) |
| "Battery saver on" / "Battery saver off" | Wake word off, nudges off, short replies |
| "Aur batao" / "Usko yaad rakhna" / "Wahan ka mausam" | Follow-ups: repeats the last command, remembers the last topic, weather for the last city |

## Peter knows you

Your profile lives in your own local profile folder,
`~/.peter/profile/knowledge.json` (name, hometown, college, course,
YouTube channel, bots) — copy `../knowledge.example.json` there and
fill in your own details. Peter answers questions about you from it:
"mera naam kya hai", "mera goal kya hai", "who am I". He never invents
facts: an unknown personal question gets an honest "I don't know".
The example file holds placeholders only; your details are never in
the repo. A `knowledge.json` next to the project files still works as
a fallback; it is gitignored and never pushed.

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
Open Termux:API once (tap its icon), then go to Android Settings → Apps → Termux:API → Permissions → Microphone → Allow. Do the same for Termux itself if it asks. While you are there, also allow **Contacts** (for "call mom") and **SMS** (for "mere message padho" / "reply ...") — Peter asks for them only when you use those features, and they stay off until you allow them.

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
python peter_android.py --lang bho       # Bhojpuri replies (Roman script, Hindi voice)
python peter_android.py --max-seconds 45 # allow longer commands
python peter_android.py --seconds 15     # fixed-length fallback recording
python peter_android.py --offline        # on-device Vosk recognition (needs a model, see below)
python peter_android.py --gemini         # allow the optional Gemini AI fallback (key on this device only)
python peter_android.py --llm            # use the on-device LLM brain (needs the one-time model, see below)
python peter_android.py --no-llm         # do not use the on-device LLM brain for this run
python peter_android.py --wake-word      # wait for "Hey Peter" first (off by default, uses more battery)
python peter_android.py --tts piper      # natural Hindi Piper voice (needs the one-time download)
python peter_android.py --dashboard      # also start the read-only local web dashboard
python peter_android.py --telegram       # also start Peter on Telegram (needs its own bot token, see below)
python peter_android.py --battery-saver  # wake word off, nudges off, short replies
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
you say "Hey Peter". With the model below it is a **real on-device
hotword model** (OpenWakeWord) that scores the microphone directly.
Without a model it falls back to the v3.2.0 **energy-gated spotter**:
it records short 2-second bursts and only recognises the loud ones,
so a loud TV can wake it, and it uses more battery than idle — keep
the phone charging for long sessions. It is off by default for that
reason.

**One-time setup — decode the model (the model ships as text):**
the trained model cannot go through the snapshot push as a binary, so
it ships as base64 text at `models/hey-peter.onnx.b64` (266 KB). After
downloading the ZIP, decode it once on the phone (Termux has `base64`):
```
base64 -d models/hey-peter.onnx.b64 > ~/.peter/hey-peter.onnx
```
(or decode it into `models/hey-peter.onnx` in the repo folder — Peter
looks in both places, plus `PETER_HOTWORD_MODEL`). Then install the
detector and try it:
```
pip install openwakeword onnxruntime
python peter_android.py --wake-word
```
Say "hotword on" / "hotword off" to switch it while Peter runs. The
default threshold is 0.7 (override with `PETER_HOTWORD_THRESHOLD`).

**Honest numbers for the shipped model:** it was trained on synthetic
TTS voices, not on your voice. Held-out TTS samples: TPR 1.00, FAR
0.08 at threshold 0.7. Known false trigger: "peter pan" scores 0.99.
Real-voice accuracy is unvalidated. For a model trained on YOUR voice:
1. On the phone, run `bash android/scripts/record_hotword_samples.sh`
   and say "Hey Peter" ~10 times when asked (WAVs land in
   `~/peter-hotword-samples/`, never uploaded anywhere).
2. Copy the folder to the laptop and run
   `python scripts/train_hotword.py --samples-dir <folder>`.
3. The model is saved to `~/.peter/hey-peter.onnx` (copy it to the
   phone's `~/.peter/` too). The script prints an honest TPR/FAR —
   use the new model only if both numbers look good.

## What's new in v3.3.0

**Bhojpuri.** `python peter_android.py --lang bho`, or say "bhojpuri"
("speak hindi" / "speak english" to go back). All of Peter's replies
switch to Roman Bhojpuri — "ka ba" (what is), "samay ka ba", "kharcha
100 chai" all work. Honest limit: there is **no native Bhojpuri TTS
engine** — the phone's Hindi voice reads the Roman Bhojpuri text, so
it is intelligible but not a native Bhojpuri voice.

**Did you mean?** A misheard command no longer gets a flat "I did not
understand" — Peter suggests the closest known command ("tine" →
"time", "wether" → "weather").

**Call contacts by name.** "Call mom" / "mom ko call karo" looks the
name up in your phone contacts (`termux-contact-list`) with fuzzy
matching, and falls back to a local `contacts.json` (same format as
the laptop: `[{"name": ..., "number": ...}]`) when Termux contacts are
unavailable. No match asks again; several matches asks which one.
Needs the Contacts permission for Termux:API (Settings → Apps →
Termux:API → Permissions → Contacts → Allow). The dialler still opens
and **you** press Call; calls are PIN-gated (and voice-checked once
enrolled, see below).

**SMS read + reply (phone only).** "Mere message padho" reads your
latest unread SMS via `termux-sms-inbox`; "reply <text>" sends a reply
via `termux-sms-send` to that sender. Needs the SMS permission for
Termux:API (Settings → Apps → Termux:API → Permissions → SMS → Allow).
Sending is PIN-gated and voice-checked once enrolled. **Privacy: SMS
bodies are never written to `peter_android.log` or `history.json` —
they are spoken through a private channel and kept on the phone only.**

**Expenses.** "Kharcha 100 chai" records ₹100 in a local-only
`expenses.json` (same format as the laptop, so sync can move it).
"Aaj ka kharcha", "is mahine ka kharcha" and "kharcha summary" speak
the totals. Deleting an expense ("delete expense 100") is
voice-checked once enrolled.

**Study mode + deadlines.** "Study mode" / "padhai mode" starts a
25-minute Pomodoro, then a 5-minute break — when focus ends you get a
notification, a vibration and a voice message. Today's completed
sessions live in `study.json` ("kitne pomodoro" asks). "Assignment
DBMS 10 December yaad rakhna" stores a deadline in `deadlines.json`
(dates understood: "10 december", "10 dec", "2026-12-10", "10/12/2026",
"tomorrow"/"kal"); the morning briefing lists upcoming deadlines, and
"exam countdown" speaks the days left to a stored exam date ("exam on
15 january" sets it).

**Piper voice (optional).** A more natural Hindi voice than the
phone's default TTS:
1. `pip install piper-tts` and `pkg install espeak-ng`.
2. Download the voice once (~63 MB): `hi_IN-pratham-medium.onnx` +
   `hi_IN-pratham-medium.onnx.json` from
   https://huggingface.co/rhasspy/piper-voices/tree/main/hi/hi_IN/pratham/medium
   into `~/.peter/piper/` (never in the repo).
3. Run `python peter_android.py --tts piper` or say "piper voice";
   "normal voice" goes back. Without the package or the voice model
   Peter says so plainly and uses the normal voice — never faked.
   Validated in the VM: real synthesis, non-silent, 0.74 s for
   "Hey Peter" — but the voice itself still needs its first run on
   your phone.

**Phone dashboard (optional).** `python peter_android.py --dashboard`
or say "dashboard on" / "web dashboard": a read-only status page on
`http://127.0.0.1:8765/` — version, language, reminders, today's
expenses, upcoming deadlines, battery (via `termux-battery-status`)
and recent commands. It binds 127.0.0.1 only and nothing leaves the phone. The page itself has no control buttons — but the server also accepts `POST /command` with `{"text": "..."}` and returns Peter's reply as JSON; that is how the real Android app talks to Peter (see "What's new in v3.5.0"). Since v3.6.0, `POST /command` needs the per-install token: on the first dashboard start Peter prints it once and saves it at `~/.peter/dashboard_token` (0600) — send it as the `X-Peter-Token` header (the APK has a token field for it; see `android-app/README.md`). Without the token the server answers 401, and it is rate-limited to ~10 requests/second.

**Speaker / voice check (EXPERIMENTAL).** UPI payments, calls, SMS
sending and expense deletion check the speaker once enrolled:
1. `pip install onnxruntime numpy`.
2. Download the model once (~26 MB): `voxceleb_resnet34_LM.onnx` from
   https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM
   into `~/.peter/` (never in the repo).
3. Say "meri awaaz seekho" and say "Hey Peter" 3 times when asked.
   Only the 256-number embedding is stored, in local-only
   `voiceprint.json` (gitignored) — no audio is kept.
4. If the model is missing, or the voice cannot be recorded, Peter
   **refuses** the sensitive action (fails closed) and says to use the
   PIN instead — it never auto-allows. If the voice does not match,
   he refuses outright.
   Honest limit: validated mechanically only — same-voice 3 s clips
   scored 0.948–0.987, but synthetic Google TTS voices from different
   locales scored up to 0.824, so the margin on synthetic voices is
   small and real-voice accuracy is unvalidated. Treat this as an
   extra layer, **not** strong security — the PIN remains the real
   protection.

## What's new in v3.5.0

**AI brain: on-device LLM + second brain.** Free-form questions Peter cannot answer another way go to a small model running on the phone (llama.cpp, Qwen2.5-1.5B-Instruct Q4_K_M, one-time ~1 GB download to `~/.peter/models/`; ~380 MB 0.5B fallback for low-RAM phones). The laptop runs it best. "Mere notes me X kya hai" answers from your own notes, quiz banks and files in `~/peter-files/` — all local, nothing uploaded. Honest note: real inference was verified in this VM in v3.6.0 (Qwen2.5-1.5B, 33/60 on a 60-prompt harness) and v3.7.0 added a grounding guard so the LLM never invents personal facts (0 inventions on the same harness, 43/60 correct); the Termux compile is still unproven on a real phone — the first phone install is the real test; without a model Peter skips the step and never fakes it.

**Real Android app (APK v2).** A native Kotlin app (`android-app/`, `com.peter.voiceassistant`): mic tap-to-talk, conversation list, Android TTS replies, language setting, connection status, plus a foreground service with a persistent notification, exact alarms that survive reboot, notifications, an opt-in on-device "Hey Peter" wake word (off by default), a bank-SMS review screen (pending approval only), and camera OCR groundwork (on-device OCR needs the Gradle build). It talks to Peter over the local dashboard server — start Peter with `--dashboard` first, and paste the dashboard token into the app (v3.6.0; see `android-app/README.md`). The APK is delivered as a file for sideloading (not in the repo). The APK has not been run on a real phone yet — phone test checklist: `docs/phone-test-v1.md`.

**Dashboard POST /command.** The local dashboard server now accepts `POST /command {"text": "..."}` and returns Peter's reply as JSON. The APK uses it. Since v3.6.0 the endpoint needs the `X-Peter-Token` header (per-install token in `~/.peter/dashboard_token`) and is rate-limited to ~10 requests/second.

## What's new in v3.4.0

**Train status / PNR.** "Meri train kahan hai?" / "PNR status" / "train
14006 kahan hai" reads the live status. Honest position: the free
no-key sources were tested live on 30 Nov 2026 and **all fail**
(etrain.info 404, confirmtkt 404, railwayapi no-key unreachable,
ixigo 403) — so Peter needs a provider API key. Get a free key from
https://www.railwayapi.com/ and either set the environment variable
`PETER_TRAIN_API_KEY=your-key` or put the key alone in a file called
`train_key.txt` in the `android` folder (local only, never pushed,
never logged). Say "my train PNR 1234567890" (your real 10-digit PNR)
to save your train — it goes into a local-only `my_train.json`
(never pushed) — then "meri train" reads it. **Live data depends on
the provider and may be delayed**; Peter never invents a status and
says so plainly when the provider fails.

**Quiz mode.** "Quiz me on DBMS" / "mujhse sawal poocho" asks questions
one by one from the banks in `quiz/` (DBMS, Networks, Python ship in
the repo), checks the answer (letter a/b/c/d, number 1-4, or the
answer text), says right/wrong with the correct answer, and keeps the
score. Say "stop" to end early. "Quiz banao python" tells you how to
add a subject: make `quiz/python.json` with questions like the DBMS
bank — each question needs `q`, four `options` and the `answer`
number. "Exam prep" is not a quiz command — the exam-date skill owns
"exam".

**Photo OCR.** "Is photo me kya likha hai?" reads the text in your
latest photo (`/sdcard/DCIM/Camera`) with Tesseract and speaks it
back; give a file name or path to read a specific photo ("ocr
note.jpg"). **Needs `pkg install tesseract` on first run** — without
it Peter says so plainly with the install command and never pretends
to have read the photo. "Translate karo" translates the text just
read (MyMemory, no key).

**Emergency SOS (REAL on the phone).** Say "emergency contact mom
1111111111" once to save a contact (local-only
`emergency_contact.json`, never pushed). Then "emergency" / "SOS" /
"madad" asks once ("emergency SMS bheju?") and sends an SMS with
your live GPS location via `termux-sms-send` — "emergency abhi bhejo"
skips the confirmation. Needs the Location and SMS permissions for
Termux:API (Settings → Apps → Termux:API → Permissions). **SOS is
deliberately NOT PIN-gated and NOT voice-checked** — asking for a PIN
in an emergency would defeat its purpose. The SMS text is never
written to the log or history. The laptop version cannot send SMS,
so it says so there; the phone actually sends it.

**Snooze + recurring alarms.** "Roz subah 7 baje alarm" creates a
daily alarm (local-only `alarms.json`, never pushed) that fires with
a notification + vibration + voice while Peter runs; "mere alarm
dikhao" lists them, "alarm band karo 7 baje" cancels one. "5 minute
baad phir yaad dilana" / "snooze" reminds you again about the
reminder or alarm that just fired (default 5 minutes).

**Habits + daily diary.** "Habit exercise add karo" starts tracking
a habit (local-only `habits.json`, never pushed); "aaj exercise ho
gaya" marks it done for today; "meri streak dikhao" / "habit list"
speaks the streaks. "Aaj ka diary" / "din ka summary" speaks today
back from what Peter already knows locally: today's expenses,
completed Pomodoros, reminders that fired, habits done, and deadlines
due soon.

**Proactive nudges.** While Peter runs (voice mode only, once a
minute at most, cheap date arithmetic over your timetable, deadlines
and exam), he speaks at the right moment: "kal exam hai, revise kar
lo", "30 minute me class hai", "aaj assignment due hai". Each nudge
fires once per day. "Nudges on" / "nudges off" switches them; battery
saver turns them off too.

**Peter on Telegram.** Run `python peter_android.py --telegram` or say
"telegram on": Peter answers text messages to his own Telegram bot.
**You need a separate bot from BotFather — it must NOT use your
existing another assistant's bot token** (that bot is a different n8n+Gemini
assistant). Put the new bot's token alone in `telegram_token.txt` in
the `android` folder, or set `PETER_TELEGRAM_TOKEN` (local only,
never pushed, never logged). Voice notes are not supported yet —
Peter says so instead of pretending. Say "telegram off" to stop it.

**YouTube stats.** "Mere kitne subscriber hain?" / "channel stats"
reads your alex-plays channel's subscribers, views and videos via the
YouTube Data API v3. It needs a free API key: Google Cloud Console →
enable YouTube Data API v3 → create an API key, then put it alone in
`youtube_key.txt` in the `android` folder, or set
`PETER_YOUTUBE_API_KEY` (local only, never pushed, never logged).
Without a key Peter explains how to add one — it never guesses the
numbers. Hidden subscriber counts are reported as hidden.

**Gmail by voice.** "Mere kitne email aaye?" speaks the unread count;
"mere email dikhao" adds the sender + subject of the latest 3. It
uses IMAP with an app password — **not your normal Gmail password**:
1. Turn on 2-Step Verification on the Google account (Google Account
   → Security → 2-Step Verification).
2. Create an app password (Google Account → Security → App passwords
   → give it a name, e.g. "Peter") — Google shows 16 letters.
3. Put your email and the app password (spaces removed) in
   `gmail_creds.json` in the `android` folder:
   `{"email": "you@gmail.com", "app_password": "abcdefghijklmnop"}`,
   or set `PETER_GMAIL_EMAIL` / `PETER_GMAIL_APP_PASSWORD`.
   The file is local only, never pushed, never logged. **Needs his
   setup on first run** — it is implemented and stub-tested, but the
   live login cannot be tested in this VM. Off by default: Peter only
   touches Gmail when you ask. Only headers (sender, subject, date)
   are read — never bodies.

**Fast startup + battery saver.** Peter still starts fast: all new
code is stdlib-only at import time, no new heavy top-level imports —
measured `python peter_android.py --help` ~0.30 s, same as v3.3.0
(~0.29 s). `python peter_android.py --battery-saver` or "battery
saver on" turns the wake word off, nudges off, and keeps replies to
the first sentence. When the battery drops under 20% in voice mode,
Peter suggests turning it on ("battery saver off" goes back).

**Multi-turn conversation.** Follow-ups now work in the same session
(last ~6 turns, never saved): "aur batao" repeats the last real
command, "usko yaad rakhna" saves the last mentioned topic,
"wahan ka mausam" re-asks the weather for the last city. Exact
phrases only — "remember that my favourite colour is blue" still
teaches Peter a fact and is never swallowed as a follow-up.

**Sync.** Habits and alarms now ride along in `peter-sync.json` too
(merged by content on import, same as memory and reminders). Old
sync files without them still import fine.

**Honest limits (v3.4.0):** train status needs the provider key and
the data may be delayed; OCR needs `pkg install tesseract` first;
SOS sends a real SMS and is not PIN-gated; Telegram needs its own
bot token; YouTube stats and Gmail need their key / app password;
Gmail was stub-tested only and needs the live login on the phone.

## Boot auto-start (Termux:Boot, optional)

Peter can start by himself when the phone boots:
1. Install **Termux:Boot** from F-Droid — from the **same** F-Droid
   source as Termux itself, or it will not talk to Termux.
2. Copy the script and make it executable:
   ```
   mkdir -p ~/.termux/boot
   cp android/boot/peter-boot.sh ~/.termux/boot/
   chmod +x ~/.termux/boot/peter-boot.sh
   ```
   It defaults to the repo at `$HOME/peter-voice-assistant` — change
   `INSTALL_PATH` at the top of the script if yours is elsewhere.
3. Reboot (or run the script once to test it).
4. To stop Peter starting at boot: `rm ~/.termux/boot/peter-boot.sh`.

What it starts: Peter in **voice mode with the wake word OFF**, so he
listens for commands straight after boot. That is the safe default
for a boot script: it only runs because you put it in
`~/.termux/boot/` yourself, and it posts a notification the moment
Peter starts ("Peter started at boot and is listening"), so he never
listens without you knowing. **Battery:** continuous listening keeps
the microphone on and holds a wake lock, so it drains the battery
faster than idle — keep the phone charging for long sessions, and
remove the file when you do not want Peter running. Say "stop" (or
kill the Termux session) to stop him until the next boot.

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

## AI brain: on-device LLM + second brain (v3.5.0)

For questions Peter cannot answer any other way, a small AI model running **on this phone** answers — no cloud, no API key, nothing leaves the phone. The order is always: commands first → what you taught Peter → DuckDuckGo web search → **on-device LLM** → Gemini (only if you turned it on). LLM answers are labelled "on-device AI se" so you know the source. The laptop runs the same model best (more RAM/CPU); on the phone it works but answers more slowly.

**One-time setup — the model (~1.0 GB, downloaded once):**

1. Install the runner (no prebuilt wheel exists for Android, so pip compiles llama.cpp from source — it takes a while, keep the phone charging):
   ```
   pkg install cmake clang
   pip install llama-cpp-python
   ```
2. Download the model once into `~/.peter/models/`:
   ```
   mkdir -p ~/.peter/models && cd ~/.peter/models
   curl -L -o qwen2.5-1.5b-instruct-q4_k_m.gguf https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf
   ```
   Recommended model: **Qwen2.5-1.5B-Instruct, Q4_K_M** (~1.0 GB, needs ~2 GB free RAM while answering). Low-RAM phone? Use the ~380 MB **Qwen2.5-0.5B-Instruct, Q4_K_M** instead: https://huggingface.co/bartowski/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/Qwen2.5-0.5B-Instruct-Q4_K_M.gguf
3. Update Peter from the repo (whole-repo copy, so the shared `peter/llm.py` and `peter/secondbrain.py` are on the phone too), then just ask a question he cannot answer another way — the model loads on first use only, so startup stays fast. Say "llm off" to stop it, "llm status" to check whether the model is ready.

Without a model (or without `llama-cpp-python`) Peter simply skips the LLM step and says he does not know — a missing model is never faked. Whether the llama.cpp build actually works on Termux is **not yet verified on a real phone** — it is expected to compile (llama.cpp supports Android/aarch64), but the first phone install is the real test.

**Second brain — "mere notes me X kya hai":**

1. Put `.txt`, `.md` or `.pdf` files in `~/peter-files/` on the phone (same folder as on the laptop).
2. Ask: "mere notes me DBMS kya hai" — Peter searches his local index and answers from your notes, quiz banks and `notes.txt`. With the LLM downloaded, the answer is generated from your notes; without it, the best matching notes are quoted with the file they came from.
3. After adding files, say "rebuild my notes" to re-index.

Everything is local-only: the index is a SQLite file at `~/.peter/secondbrain.db`, your files stay in `~/peter-files/`, and nothing is ever uploaded or pushed. `my_info_private.json` (phone, date of birth, emails) is **never** indexed. PDFs need `pypdf` (`pip install pypdf`); without it a PDF is skipped and reported, never pretended to be read.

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

Want reminders that work even when Peter is closed? That needs Termux:Boot (from F-Droid) to start a script at boot — see "Boot auto-start" above for the ready-made `android/boot/peter-boot.sh` — or `termux-job-scheduler` to run a script on a schedule.

## Honest limits — please read

- **Power off: not possible.** Android does not let any normal app switch the phone off without root. Peter will tell you this if you ask, instead of pretending. Hold the power button.
- **Screen lock: not included.** There is no reliable non-root way to lock the screen from Termux. Press the power button.
- **Social media: Peter drafts, you post.** It can open Instagram, Facebook or WhatsApp and save a caption + hashtags to `post-draft.txt`, but only you can press Post inside those apps. No app lets an outside script post for you, and anything claiming to do that is either fake or needs your password (never share it).
- **Calls and SMS: Peter opens the app, you press the button.** It opens the dialler with the number filled in, or Messages with the text ready. It never calls or texts by itself.
- **UPI: Peter opens the payment link, you pay with your own PIN.** Peter never asks for, stores, types or handles the UPI PIN and never auto-sends money. A spoken UPI PIN would be unsafe and no app can submit one anyway.
- **Malware scan is a basic static check, not a full antivirus.** Real protection is Google Play Protect + Play Store only.
- **Link check is rule-based only** (no API key on the phone) and never opens the link.
- **Wake word is a real model only when decoded.** `--wake-word` uses the OpenWakeWord model once you decode `models/hey-peter.onnx.b64` (see above) — without it, it falls back to a lightweight spotter that records short bursts and recognises only the loud ones, so a loud TV can wake it. Either way it uses more battery than idle. Off by default; keep the phone charging for long sessions. The shipped model was trained on synthetic voices, false-triggers on "peter pan", and real-voice accuracy is unvalidated.
- **Bhojpuri has no native voice.** Bhojpuri replies are Roman script read by the Hindi TTS voice — intelligible, not a native Bhojpuri voice.
- **Voice check is experimental.** It is an extra layer only, validated mechanically — the PIN remains the real protection for UPI, calls, SMS and expense deletes.
- **SMS bodies stay private.** They are never written to the log or history — but they are spoken out loud, so do not read messages where others can hear.
- **Boot auto-start listens after boot.** Only install `peter-boot.sh` if you want Peter listening from boot; remove it to stop that.
- **Emergency SOS sends a real SMS with your live location.** It is deliberately NOT PIN-gated — anyone who can speak to your phone can trigger it, so only save a contact you trust and keep the phone with you.
- **Gmail needs an app password, not your normal password.** Never put your normal Gmail password in `gmail_creds.json` — use the 16-letter app password (needs 2-Step Verification). Peter reads headers only, never bodies.
- **Train status depends on the provider.** The free no-key sources were tested 30 Nov 2026 and all fail, so a provider API key is required, and live data may be delayed.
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
| `peter_android.py` | Entry-point shim — re-exports the split `pa_*` modules and `pa_core/` (Phase 7.1 split, 2 Dec 2026; no longer one self-contained script) |
| `boot/peter-boot.sh` | Termux:Boot auto-start script (copy to `~/.termux/boot/`, see above) |
| `scripts/record_hotword_samples.sh` | Records ~10 "Hey Peter" samples to train your own hotword model |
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
| `expenses.json` | Your recorded expenses (local only, never pushed) |
| `deadlines.json` | Assignment deadlines + exam date (local only, never pushed) |
| `contacts.json` | Contacts fallback for "call mom" (local only, never pushed) |
| `study.json` | Completed Pomodoro sessions per day (local only, never pushed) |
| `voiceprint.json` | Your voice embedding, numbers only, no audio (local only, never pushed) |
| `habits.json` | Tracked habits + done dates (local only, never pushed) |
| `alarms.json` | Daily recurring alarms (local only, never pushed) |
| `emergency_contact.json` | SOS contact name + number (local only, never pushed) |
| `my_train.json` | Your saved PNR / train number (local only, never pushed) |
| `train_key.txt` | Train API key (local only, never pushed, never logged) |
| `telegram_token.txt` | Peter's own Telegram bot token — NOT another assistant's bot (local only, never pushed, never logged) |
| `youtube_key.txt` | YouTube Data API key (local only, never pushed, never logged) |
| `gmail_creds.json` | Gmail address + app password (local only, never pushed, never logged) |
| `../models/hey-peter.onnx.b64` | The shipped hotword model as base64 text — decode once on the phone (see above). The binary model is never in the repo. |
| `../timetable.json` | Your real class timings for the briefing (local only, never pushed) |
| `../timetable.example.json` | Placeholder timetable to copy and fill in |
| `../gemini_key.txt` | Your Gemini API key, if you use it (local only, never pushed) |
| `peter-sync.json` | Sync file to move between laptop and phone (you move it yourself) |
| `peter_android.log` | Activity log (never contains SMS bodies or passwords) |

## Privacy

Your voice recordings are deleted as soon as they are read (v3.6.0 — the transient `.peter_rec.wav` no longer lingers after a command). Notes, reminders and drafts stay on your phone. The only internet calls are Google speech recognition, Wikipedia, wttr.in weather, api.ipify.org, Google News RSS, open.er-api.com (currency), dictionaryapi.dev, DuckDuckGo instant answers, Cricinfo RSS, MyMemory translation and the Cloudflare speed test — the services behind the commands you ask for — plus, only when you use those v3.4.0 features, the RailwayAPI train provider, the YouTube Data API, Gmail IMAP (imap.gmail.com, headers only) and the Telegram Bot API. `memory.json`, `history.json`, `schedules.json`, `peter_config.json`, `payees.json`, `expenses.json`, `deadlines.json`, `contacts.json`, `study.json`, `voiceprint.json`, `habits.json`, `alarms.json`, `emergency_contact.json`, `my_train.json`, `train_key.txt`, `telegram_token.txt`, `youtube_key.txt`, `gmail_creds.json`, `timetable.json`, `gemini_key.txt`, `peter-sync.json`, `dashboard_token`, `routine_patterns.json`, `routine_learning.json`, `secondbrain.db`, `*.gguf` model files in `~/.peter/models/` and your `~/peter-files/` folder are local-only and never pushed. SMS message bodies are never written to the log or the history file. Gemini (only when you turn it on) sends only the question text to Google's Gemini API with your own key.
