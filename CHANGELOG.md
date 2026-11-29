# Changelog

All notable changes to Peter are documented here.

## 3.2.0 — 29 Nov 2026 (laptop + phone)

All 10 improvements Alex ordered on 29 Nov 2026 ("Sab kuch bana do").
Laptop version bumped to 3.2.0 too (it was still on 3.0.0 — v3.1.0 was
phone-only). Full suite: 212 passed (was 144).

- **Real voice-activity detection (item 1):** continuous listening now
  uses `webrtcvad` (free, on-device, no key, no cloud) instead of RMS
  loudness — a pause mid-sentence no longer cuts a command short, and
  steady noise no longer holds the mic open. The 30-second cap and the
  fixed-recording fallback stay as safety nets. On the phone the
  recorder's 44.1 kHz audio is resampled to 16 kHz in pure Python
  first (webrtcvad only accepts 8/16/32/48 kHz). If `webrtcvad` is not
  installed, Peter says so and falls back to the old RMS check.
  New: `peter/vad.py` (+ `tests/test_vad.py`, synthetic audio).
- **Full Hindi (item 2):** every fixed skill reply is now Hindi too when
  `--lang hi` (phone default) — timer, alarm, news, converters,
  dictionary, memory, reminders, notes, UPI, security, malware scan,
  calls, SMS, battery, volume, and all the rest. `--lang en` switches
  everything back. Jokes are Hindi on the phone too (built-in Hindi
  jokes; pyjokes is English-only). Fetched content (news headlines,
  Wikipedia text, web answers) stays in its source language — only
  Peter's own words are translated. New: `peter/strings.py` (+
  `tests/test_strings.py` checks both tables have the same keys and
  placeholders). The phone's `STRINGS` table grew the same way.
- **"Good morning" routine (item 3):** "good morning" / "suprabhat"
  speaks time + date + weather + top news headlines + today's
  reminders in one go, in the active language. Laptop and phone.
- **Phone alarm (item 4):** "set alarm 7 am" / "alarm 7 baje" sets a
  real clock-time alarm on Android (notification + vibrate + voice when
  it fires). Works in `--text` mode too. Laptop alarm added the same
  way ("set alarm 7 am"); the laptop timer is unchanged.
- **TTS backup (item 5):** if the primary voice fails, Peter falls back
  automatically instead of going silent — phone: termux-tts-speak →
  espeak-ng (`pkg install espeak-ng`) → gTTS mp3 via termux-media-player;
  laptop: pyttsx3 → espeak → gTTS. Only when every engine fails does
  TTS go quiet for the session (logged). No engine blocks more than
  ~10 seconds.
- **Offline mode (item 6):** `--offline` (or "offline mode on") uses
  on-device Vosk recognition instead of Google. One-time setup: `pip
  install vosk`, then download a small model once (~40 MB,
  vosk-model-small-hi-0.22) and unzip it to `~/.peter/`. Google stays
  the default. Without a model Peter says so plainly and falls back to
  Google — offline mode is never faked. The real model is NOT tested in
  this repo (tests use a stub recogniser); the first run on his
  phone/laptop must download the model. New: `peter/offline.py` (+
  `tests/test_offline.py`).
- **Phone wake word (item 7):** `--wake-word` waits for "Hey Peter" on
  Android. It is an energy-gated spotter (short 2-second bursts, only
  loud ones are recognised) — NOT a dedicated hotword model, so a loud
  TV can wake it and it uses more battery than idle; keep the phone
  charging for long sessions. Off by default. Laptop wake word
  unchanged. OpenWakeWord is not bundled (it needs a "hey peter"
  model); Peter logs that and uses the spotter.
- **Morning briefing + college timetable (item 8):** "morning briefing"
  reads time/date/weather/news/reminders AND today's classes from an
  editable `timetable.json` (gitignored). `timetable.example.json`
  ships with clearly-marked placeholder slots — **no class timings
  were invented**; Alex must fill his real Example University BCA III Sem A
  timetable. With an empty timetable Peter says so and the briefing
  still works. Laptop and phone.
- **Gemini AI, optional and off by default (item 9):** for questions
  Peter cannot answer, an opt-in Gemini fallback (`--gemini` or
  "gemini on"). The key comes only from `PETER_GEMINI_API_KEY` or a
  local `gemini_key.txt` (gitignored, never in the repo, never logged).
  DuckDuckGo stays the default. Gemini answers are labelled "AI se" /
  "From Gemini AI". No screen-vision, no key in code. New:
  `peter/gemini.py` (+ `tests/test_gemini.py`, mocked HTTP).
- **Laptop-phone sync (item 10):** `python main.py sync export` writes
  a local `peter-sync.json`; Alex moves it himself (USB/cable/file)
  and runs `sync import` on the other device (or says "sync export" /
  "sync import" to Peter). Merge is newest-wins per memory entry and
  dedupes reminders. NOTHING is auto-uploaded: no GitHub, no cloud.
  `memory.json` stays gitignored and is never pushed. New:
  `peter/sync.py` (+ `tests/test_sync.py`).
- **Version & flags:** `python main.py --version` now says 3.2.0;
  `python main.py --offline --gemini --lang hi` and the matching
  Android flags (`--offline --gemini --wake-word`) are all wired.
  `config.json` also accepts `offline`, `gemini_enabled`, `vad_enabled`
  (env: `PETER_OFFLINE`, `PETER_GEMINI`, `PETER_VAD`).
- **Honest limits that remain:** VAD decides speech vs non-speech, not
  words — very loud steady noise can still look like speech to it.
  The phone wake word is a lightweight spotter, not a hotword model.
  Offline recognition needs the one-time model download and is only as
  good as the small Vosk model. Gemini needs his own key and internet.
  No power-off, no screen lock, no auto-posting, no UPI PIN handling,
  no full antivirus — all unchanged.

## 3.1.0 — 29 Nov 2026 (phone / Termux only)

Built from Alex's live test of v3.0.0 on his Galaxy A15 (Termux, Python 3.14).
He asked for: no waiting, keep listening while he talks, Hindi replies,
multiple languages, and a home-screen button that starts speaking at once.

- **Fast replies, no waiting (the big fix):** `termux-tts-speak` now runs in
  a background daemon thread, so `say()` never blocks the main loop — the
  greeting prints instantly and the next "Listening..." follows at once.
  A TTS call may take at most 10 seconds (was 60). If the phone's speech
  engine fails once, TTS is disabled for the rest of the session (logged
  once) instead of stalling every reply. Replies always print in text.
- **Continuous listening (no more 8-second cut-off):** recording now runs
  without a time limit and stops ~1.5 seconds after speech ends (waits up
  to ~5 seconds for speech to start, caps at 30 seconds per command via
  `--max-seconds`). Loudness is measured with dependency-free RMS on the
  growing WAV file. If live monitoring cannot run, it falls back to a
  fixed-length recording (`--seconds`, now 15 by default, up from 8).
  A stale recording file is deleted before each listen so old audio can
  never look like fresh speech.
- **Hindi by default, multi-language:** core replies (greeting, goodbye,
  unknown command, "could not understand", time/date/weather, listening
  prompt, voice errors) are now in Hindi (Devanagari). `--lang en` (or
  `"lang": "en"` in the phone-only `peter_config.json`) switches back to
  English. Speech recognition tries `hi-IN` first, then `en-IN`; Devanagari
  results ("समय क्या है") are mapped back to the Roman-Hindi words the
  command matching already understands. TTS gets `-l hi-IN` / `-l en-IN`.
- **FLAC fix:** SpeechRecognition shells out to the `flac` binary — on a
  phone without it every recording failed with a confusing error. Peter now
  says so plainly in Hindi ("FLAC नहीं मिला — Termux में `pkg install flac`
  चलाएँ"), and warns at startup when `flac` is absent. Setup now includes
  `pkg install flac`.
- **Python 3.13+ fix (root cause of the 29 Nov "not installed" loop):**
  `android/requirements.txt` now installs `audioop-lts` and `standard-aifc`
  on Python ≥ 3.13 — SpeechRecognition 3.10.4 imports `audioop`/`aifc`,
  removed in Python 3.13, so on Termux's Python 3.14 the import failed even
  though pip said "already satisfied".
- **Home-screen button:** the Termux:Widget shortcut (`android/shortcuts/
  peter.sh`, INSTALL_PATH `$HOME/peter-voice-assistant`) is unchanged and
  verified with v3.1.0 — tap the icon and Peter starts listening
  immediately, with no greeting TTS wait. Say "stop" or press Ctrl+C to
  turn it off.
- **Tests:** 21 new tests (RMS/energy, WAV header, listen-stop decisions,
  language fallback order, TTS disable-after-failure, FLAC message,
  Hindi strings/dates, Devanagari routing, stale-recording guard).
  Full suite: 141 passed (was 120).
- **Honest limits that remain:** continuous listening is simple level
  detection, not true voice-activity detection — a long pause mid-sentence
  can end a recording early and loud background noise can hold it open
  until the 30-second cap. Spoken replies still depend on the phone's
  text-to-speech engine and the Termux:API app responding. Skill-specific
  replies (jokes, Wikipedia, news, UPI, security) stay in English for now;
  only the core replies are Hindi. No power-off, no screen lock, no
  auto-posting, no UPI PIN handling — all unchanged.

## 3.0.0 — 29 Nov 2026

- Renamed JARVIS → Peter everywhere: assistant name, greetings, package
  `jarvis/` → `peter/`, launcher `peter.py`, `android/peter_android.py`,
  project name `peter-voice-assistant`; repo renamed to
  `therazput1-web/peter-voice-assistant` (stays private)
- Personal knowledge: `knowledge.json` with Alex's safe profile facts
  (name, hometown, college, course, YouTube, bots, Gemini GID, training);
  Peter answers "mera naam kya hai", "mera goal kya hai", "who is Alex" and
  more from it — and says it does not know instead of inventing facts.
  A local-only `my_info_private.json` (phone, date of birth, emails) is
  gitignored and never pushed.
- Phone security (Android only): link safety check (SAFE / SHAK / KHATRA,
  rule-based, never opens the link), phone security status (only what can be
  checked without root), password strength check (never stored or sent),
  Peter PIN lock for call/SMS/UPI (hash in `peter_config.json`, phone only)
- Malware scan (Android only): basic static check of APK files in Downloads
  (dangerous permission combos, fake system-app package names) with
  SAFE / SUSPICIOUS verdicts — NOT a full antivirus; real protection is
  Google Play Protect + Play Store only
- New features, laptop + phone: timer/alarm, news headlines (Google News RSS,
  no key), currency converter (open.er-api.com, no key), dictionary
  (dictionaryapi.dev, no key), unit converter (length/weight/temperature),
  motivational quotes, Roman-Hindi command words (samay, mausam, kholo...),
  time-based greetings, open a file by name; laptop system status now also
  reports disk usage (psutil)
- Phone extras: take a photo, location, clipboard read/write, vibrate,
  WhatsApp message via wa.me intent (opens the chat, you send it yourself)
- UPI payments (phone only): "pay <amount> to <name or UPI ID>" confirms
  first, then opens a prefilled `upi://pay` link in your UPI app — you
  complete it with your own UPI PIN inside the app. Peter NEVER asks for,
  stores, types or handles the UPI PIN and NEVER auto-sends money.
  Saved payees live in a phone-only `payees.json` (gitignored, never pushed);
  amounts above ₹1000 need a second confirmation
- Home-screen shortcut (phone): `android/shortcuts/peter.sh` (voice) and
  `peter-text.sh` (text mode) for Termux:Widget — copy to `~/.shortcuts/`,
  add the widget, tap to start Peter. A real APK icon is out of scope
- Fixed routing: the greeting ("hello") is now registered last, so it no
  longer swallows commands that contain the word hello ("play hello",
  "whatsapp 9876543210 hello", "copy hello to clipboard")
- JARVIS-analysis batch (same 3.0.0 build): wake word "Hey Peter" (laptop,
  `--wake-word`; phone skipped — continuous listening would drain the
  battery), conversation mode (`--conversation`, ~8s follow-up listen),
  "remember this" teach-me memory (`memory.json`, local only), DuckDuckGo
  web Q&A fallback for unmatched questions (labelled "from the web"),
  "what can you do" help (auto-generated from the skill registry), command
  history (`history.json`, local only), local music playback from ~/Music,
  internet speed test, daily reminders (schedule file + background thread,
  fires while Peter runs), Tkinter HUD dashboard (`--hud`, stdlib only),
  brightness control (screen-brightness-control, Windows only), window
  management (pygetwindow, Windows only), Google Maps directions, translate
  (MyMemory, no key), cricket scores (Cricinfo RSS, live), voice choice
  (cycles Windows SAPI voices / TTS engines), notes search, simplified
  barge-in (sentence-chunked TTS with a stop flag — true full-duplex
  barge-in is not feasible), Wi-Fi status (netsh / termux-wifi-info)
- Phone extras in the same batch: wallpaper change (random image from a
  Wallpapers folder via termux-wallpaper), hourly battery/time
  announcements (background thread while running)
- Wikipedia now falls back to the DuckDuckGo web answer when the Wikipedia
  package is missing or finds nothing, instead of giving up
- Dropped: Gemini AI fallback — left out on purpose (needs an API key on
  the laptop and would send screen contents to Google for vision; the
  key-free DuckDuckGo fallback covers unmatched questions instead)
- Tests: 119 passing (was 16) — knowledge, link checker, password strength,
  PIN, malware scan with fake APKs, timer/units/currency/dictionary/Hindi,
  UPI link builder + double confirmation, shortcuts, memory/history/
  scheduler, web Q&A, music, speed, brightness, windows, directions,
  translate, Wi-Fi, notes search, HUD, barge-in, wake word

## 2.1.0 — 29 Nov 2026

- Android (Termux) version: `android/jarvis_android.py` — one self-contained
  script for Alex's phone (Galaxy A15 5G)
- Voice via `termux-microphone-record` + Google speech recognition, answers
  with `termux-tts-speak`; `--text` mode for testing without a mic
- Phone skills: call (opens dialler), SMS (opens Messages prefilled),
  flashlight, media volume, battery, system status, reminders (while running)
- Social media: opens Instagram/Facebook/WhatsApp and saves post drafts to
  `post-draft.txt` — JARVIS drafts, only you press Post (auto-posting is not
  possible and is not faked)
- Honest limits, documented in `android/README.md`: no power-off without
  root, no screen lock from Termux, reminders need the script running
- Tests for the Android pure helpers (`tests/test_android.py`)

## 2.0.0 — 29 Nov 2026

- Professional rebuild: a proper Python package (`jarvis/`) instead of one big file
- Command registry — every skill is a small registered handler; adding a new
  skill means adding one function, no other file changes
- `--text` mode: type commands instead of speaking (no microphone needed,
  and the same path the tests use)
- `--version` and `--config` flags; activity is logged to `jarvis.log`
- New skills: system status (battery, CPU, memory) and public IP address
- Tests for the pure logic (`tests/`, run with `pytest`)
- `pyproject.toml`, MIT licence and this changelog
- Fixed: "what is 45 * 12" used to go to Wikipedia instead of the calculator

## 1.0.0 — 29 Nov 2026

- First version: single-file assistant — time, date, open sites/apps, search,
  play on YouTube, Wikipedia, weather, jokes, calculate, notes, screenshot,
  volume, lock screen, shutdown/restart with voice confirmation
