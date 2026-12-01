# Peter — Website Draft (Phase 8, item 1G.4 / E7.4)

> **Status of this document:** DRAFT copy for a future website. It is not a
> live site. Every feature claim below is grounded in the repo as of
> **PETER 4.0.0 (Phases 0–8 complete)** — see `docs/CHANGELOG.md`,
> `docs/v40-tracker.md`, `PETER_4_ROADMAP.md` and `README.md`. No benchmark
> numbers, user counts, or dates are claimed here beyond what those
> sources state. Sample user in examples: **Alex** (fictional).
>
> **Still the user's job:** publishing the site and recording the demo
> video (1G.4). This draft only updates the grounding to 4.0.0.

---

## Hero

# Peter

### Think intelligently. Remember context. Plan independently. Execute safely. Verify everything.

Peter is a free, open-source, local-first voice assistant for Windows
laptops and Android phones. Speak a command — Peter listens and acts.
Your profile, memories, expenses and notes live on your device, never
uploaded.

**[Get Peter](#install)** · **[Read the docs](#faq)** ·
[GitHub](https://github.com/therazput1-web/peter-voice-assistant)

*Current version: 4.0.0 (Phases 0–8 complete).*

---

## Features — available now (4.0.0)

### Voice in, voice out

Speak, or type with `--text` if you have no microphone. Say
"Hey Peter" with the optional wake word (off by default), or just run
Peter and talk. Continuous listening uses on-device voice-activity
detection.

### Three languages

English, Hindi and Bhojpuri (`--lang en` / `--lang hi` / `--lang bho`).
Replies, commands and jokes all switch language. Bhojpuri replies are
Roman script read by the Hindi voice — there is no native Bhojpuri
voice yet (see [Honest limits](#honest-limits)).

### 124 laptop commands, 132 on the phone

Time, date, weather, Wikipedia, jokes, calculator, notes, screenshots,
volume, lock, system status, timers, alarms, news, converters, quiz,
expenses, study mode, deadlines, habits, diary, reminders, train/PNR
status, Gmail, YouTube stats and Telegram. Full list:
[`docs/commands.md`](commands.md) (laptop) and
[`android/README.md`](../android/README.md) (phone).

### It remembers — on your device

Say "remember that my favourite colour is blue" and Peter stores it in
a local SQLite database (`~/.peter/profile/peter.db`). Ask "what do you
remember about me?" to hear it back. Memories have a source,
confidence, categories and duplicate detection, and can be listed,
exported, imported, edited and deleted from the command line
(`python main.py memory list | export | import | delete | edit`).

### Your own notes, searchable — the second brain

Put `.txt`, `.md` or `.pdf` files in `~/peter-files/` and ask "what do
my notes say about DBMS?" Peter searches them locally (SQLite FTS5)
and answers from your files, quoting the source file. Your private
file `my_info_private.json` is never indexed.

### On-device AI brain

Free-form questions Peter cannot answer another way go to a small model
running on your device (Qwen2.5-1.5B, a one-time ~1 GB download; a
~380 MB 0.5B model is the low-RAM fallback). The model never invents
personal facts: a grounding check in code refuses unknown personal
questions with an honest "I don't know". Measured on a 60-prompt
harness: 43/60 correct, **0 invented personal facts**.
Optional Gemini fallback exists, off by default, only with your own key.

### Guarded actions, not blind ones

Six tools (timer, alarm, expense, weather, notes, today's expenses)
can be called by the model in one turn — measured 18/18 value-exact
(100%) before shipping. A consequential action is only proposed, and
runs only when you confirm on the next turn with
`yes <4-digit code>`. A bare "yes" never confirms. Confirmations are
nonce-based and replay-proof, and a replayed confirmation cannot
double-execute an expense or reminder.

### Quiz mode — 900 questions

18 question banks × 50 questions (DBMS, Networks, Python, Java, Web
Technology, Computer Architecture, Discrete Mathematics, Software
Engineering, C Programming, Environmental Science, Communication
Skills, Business Maths & Statistics, Digital Electronics, Cyber
Security Fundamentals, Cloud Computing, Artificial Intelligence, OS,
Data Structures). Say "quiz me on DBMS".

### Phone power (Android / Termux)

Calls, SMS read and reply, flashlight, volume, battery, link safety
checks (SAFE / SHAK / KHATRA — Peter never opens the link), a basic
static APK malware scan, photo OCR, emergency SOS, home-screen
shortcut, Termux:Boot auto-start, and a native Kotlin app that talks
to Peter over the local dashboard. UPI opens a prefilled payment link
in your UPI app — you pay with your own UPI PIN inside the app.
Peter never touches the PIN.

### Local web dashboard

`python main.py --dashboard` serves a status page on 127.0.0.1 only.
`POST /command` needs the per-install token in
`~/.peter/dashboard_token`. The dashboard refuses unauthenticated
commands by default (fail-closed), supports ephemeral tokens and
`--token-rotate`, and optional TLS for LAN use.

### Works offline, too

`--offline` recognises speech on-device with Vosk (needs a one-time
model download). Without a model Peter says so plainly and uses online
recognition instead — offline mode is never faked.

### Laptop–phone sync, by a file you move yourself

`python main.py sync export` / `sync import` moves memory and
reminders as a file you carry yourself (USB, or send it to yourself).
Nothing is uploaded.

### Tested, not just claimed

Full test suite: **1,763 passed + 9 skipped** (4.0.0, 1 Dec 2026). Offline evals:
200 prompts, 140/140 scored (1.0 accuracy), report in `evals/reports/`.
Every turn is traced (query → route → confidence → args → grounding →
latency) to `~/.peter/traces.jsonl` and replayable with
`python main.py trace replay <id>`.

---

## Shipped in 4.0.0

These were the planned Phase 2–8 features in `docs/v40-tracker.md`.
They are **shipped in 4.0.0** (Phases 0–8 complete, 1 Dec 2026) — the
"In progress" / "Planned" labels below are the original Phase 1 labels,
kept for the record; the current status of each item is in
`docs/v40-tracker.md` (milestone M10).

- **Real agent loop** — plan → act → observe → retry, with a step
  budget, timeouts and task cancellation (tracker 1B.1 / 2C.15).
  *In progress.*
- **Function calling, 6 → 30+ tools** (tracker 1B.2). The 8-tool
  configuration measured 78% and does **not** ship yet. *In progress.*
- **Vector-search long-term memory** — preferences, conversations,
  projects and decisions, beyond keyword search (tracker 1B.3).
  *In progress.*
- **Universal AI brain** — automatic routing between the local model
  and an optional cloud model, with cloud only on your explicit opt-in
  and your own key (tracker 1B.4 / 3A.1). *In progress.*
- **Context understanding** — follow-ups such as "call him" or "delete
  that expense" resolving to the right person or item (tracker 1B.5).
  *In progress.*
- **Real Hinglish / code-mixing understanding** (tracker 1B.6).
  *In progress.*
- **Multi-agent system** — 10 specialised agents (Personal Assistant,
  Research, Coding, Cybersecurity, Browser, File Management,
  Productivity, Android Control, System Administration, Planning)
  sharing controlled memory (tracker 3A.4 / AD.1). *Planned.*
- **Plugin system and marketplace** (tracker 1G.1 / 3H.58). Scaffolding
  (manifest, loader, sandbox, testing harness) exists in the working
  copy — see [`docs/plugins/developer-guide.md`](plugins/developer-guide.md)
  — but there is **no marketplace yet** and plugins are **not signed or
  verified**. *In progress.*
- **Streaming voice, barge-in and sub-second responses** (tracker 1C.3,
  1C.4). *Planned.*
- **Real-device testing and a public benchmark** (tracker 1D.4, 1F.1,
  1F.2). No benchmark numbers exist yet and none are claimed here.
  *Planned.*

---

## Install

### Windows laptop

**Option A — one-click installer (recommended).** Build it once on
Windows — `python installer\windows\build_installer.py` — and run the
produced `Peter-Setup-4.0.0.exe`. It bundles the PyAudio wheel and
installs the rest with pip. Details:
[`installer/windows/README.md`](../installer/windows/README.md).
*Note: the installer script is prepared; the first real build must run
on a Windows machine and has not been built or tested yet.*

**Option B — manual.**

1. Install **Python 3.11 or 3.12** from
   https://www.python.org/downloads/ (tick "Add Python to PATH").
   Python 3.13+ is supported with a patch — see
   [`docs/version-support.md`](version-support.md).
2. Download this repo (GitHub → Code → Download ZIP, or
   `git clone https://github.com/therazput1-web/peter-voice-assistant.git`).
3. Install the libraries (inside the folder):
   `pip install -r requirements.txt`
   `PyAudio` is the microphone library — plain `pip install pyaudio`
   often fails on Windows, which is why the installer bundles the
   wheel. `webrtcvad` is skipped on purpose (needs Microsoft C++
   Build Tools); Peter falls back to RMS loudness detection without it.
4. Run Peter: `python main.py` (voice mode) or
   `python main.py --text` (type commands instead; no mic needed).

Or install with pipx (entry point `peter`): `pipx install
peter-assistant` — see `pyproject.toml`.

### Android phone (Termux)

1. Install **Termux and Termux:API from F-Droid — not the Play Store**
   (the Play Store build is old and broken).
2. In Termux: `termux-setup-storage`, then
   `pkg install python termux-api flac` and
   `pip install -r android/requirements.txt`.
3. Get the code (`git clone` or download the ZIP) and run
   `cd peter-voice-assistant/android && python peter_android.py`.
   Try `python peter_android.py --text` first — no mic needed.
4. Full phone guide: [`android/README.md`](../android/README.md).

The native Kotlin app in `android-app/` is a thin client that talks to
Peter over the local dashboard (`--dashboard` first). It is delivered
as a sideloaded APK file, not through a store, and has **not been
verified on a real phone yet**.

### First run — make Peter yours

```
python main.py setup
```

The wizard asks your name, reply language (English / Hindi /
Bhojpuri), default city for weather, and what Peter should call
itself, then creates your local profile in `~/.peter/profile/`
(`config.json` + `knowledge.json`). If you skip the name, Peter calls
you "friend" until you set one. Full first-run guide:
[`docs/getting-started.md`](getting-started.md).

---

## FAQ

**Is Peter free?**
Yes. MIT licensed. No account, no subscription, no paid tier.

**Does Peter send my voice or data to a server?**
No. Your profile, memories, expenses and notes live on your device.
See [Privacy](#privacy) below.

**What does Peter need the internet for?**
Only the services behind the commands you ask for: Google speech
recognition, Wikipedia, weather, Google News RSS, DuckDuckGo and
similar. Voice recognition needs internet unless offline mode
(`--offline` with a downloaded Vosk model) is on.

**Can Peter work fully offline?**
Partly. Offline speech recognition works with a Vosk model, and the
on-device LLM answers without the internet. Anything that needs the
web (weather, news, Wikipedia) still needs a connection.

**Which languages does Peter speak?**
English, Hindi and Bhojpuri. Bhojpuri replies are Roman script read by
the Hindi voice — a native Bhojpuri voice does not exist yet.

**Does Peter work on my phone?**
Yes, in Termux, and through the Kotlin app as a thin client. The APK
has not been verified on a real phone yet — that testing is Phase 5
work.

**Can Peter post to social media, call, or pay for me?**
No — and it does not pretend to. It drafts posts and opens the app for
you to press Post; it opens the dialler and you press Call; it opens a
prefilled UPI link and you pay with your own UPI PIN inside the UPI
app. Peter never handles the UPI PIN and never auto-sends money.

**Can Peter call the police / send an SOS?**
On the phone, "emergency" / "SOS" sends a real SMS with your live GPS
location to a saved emergency contact. It is deliberately **not**
PIN-gated — asking for a PIN in an emergency would defeat its purpose.

**What if Peter misunderstands me?**
It suggests the closest known command ("did you mean …?"), and
unrecognised commands escalate through a three-step recovery
(hint → examples → alternative). Speak slower and closer to the mic;
`--text` mode is a good way to check a command works.

**How do I update Peter?**
There is no auto-update check yet (tracker 2F.34, planned). For now,
download a fresh copy of the repo and reinstall the dependencies; on
the phone, copy the fresh code over and reinstall the APK if a new one
is provided. See [`docs/getting-started.md`](getting-started.md).

**How do I report a bug or contribute?**
See [`CONTRIBUTING.md`](../CONTRIBUTING.md). Issue templates and
good-first-issue labels are planned (tracker 2G.38) and not in place
yet. The roadmap is public: [`PETER_4_ROADMAP.md`](../PETER_4_ROADMAP.md).

**Is there a benchmark comparing Peter with Google Assistant, Siri or
ChatGPT Voice?**
Not yet. A reproducible public benchmark is planned (tracker 1F.1 /
1F.2). This site makes no comparison claims until that benchmark exists.

---

## Privacy

Peter is local-first by design.

- **Your data stays on your device.** Profile, memories, expenses,
  deadlines, habits, alarms, contacts, diary entries and notes live in
  `~/.peter/profile/` (including the SQLite store `peter.db`) and are
  never uploaded. The laptop–phone sync moves a file **you** carry
  yourself; nothing is uploaded anywhere.
- **Your voice is not sent anywhere by Peter itself.** The only
  internet calls are the services behind the commands you ask for
  (Google speech recognition, Wikipedia, weather, Google News RSS,
  DuckDuckGo and similar). With `--offline` and a downloaded Vosk
  model, speech recognition runs on-device.
- **Cloud AI is opt-in only.** Gemini answers only when you turn it on
  (`--gemini` / "gemini on") and only with your own key, stored only on
  your device. The on-device LLM is the default AI brain.
- **Peter never invents facts about you.** Unknown personal questions
  get an honest "I don't know", enforced by a grounding check in code.
- **Content from SMS, email, websites and documents is treated as
  untrusted data, never as instructions.** Hidden instructions in a
  message are wrapped and detected, and never executed as commands.
- **Sensitive actions need more than a voice.** Consequential actions
  need a nonce confirmation (`yes <4-digit code>`); a bare "yes" never
  confirms. A salted PIN (Argon2id, 5-minute unlock session) guards
  sensitive actions, and voice recognition alone never authorises
  financial or highly sensitive actions. Peter never asks for, stores,
  types or handles your UPI PIN.
- **The dashboard is locked down.** It binds 127.0.0.1 only, refuses
  unauthenticated commands by default, uses a per-install token, and
  supports token rotation and optional TLS for LAN use.
- **What Peter keeps about you, you can inspect.** The privacy
  dashboard shows counts (never contents) of what is stored, and
  `python main.py memory list | export | import | delete` manages
  stored memories. "Delete everything you know about me" is
  double-confirmed and wipes local data (but never documents you wrote
  yourself, such as `notes.txt` / `timetable.json`).
- **Nothing personal is in the repo.** The repo ships only placeholder
  templates (`knowledge.example.json`, `config.example.json`). Your
  real profile, keys and private files are gitignored and never pushed.
  **Honest caveat:** values pushed in releases up to v3.8.0 still exist
  in the repo's git history — sanitising the current files does not
  rewrite history.
- **Keys and credentials are local files.** API keys and app passwords
  (Gemini, train, YouTube, Gmail app password, Telegram token) live in
  local-only files on your device, protected by file permissions. There
  is no encrypted secret store yet — that is planned Phase 2 work
  (tracker G11 / S5.13).

---

## Honest limits

Peter documents its limits rather than hiding them (see
[`docs/architecture.md`](architecture.md), "Known limits").

- The APK has **not** been verified on a real phone yet.
- The 8-tool function-calling configuration measured 78% and does
  **not** ship; only the 6-tool configuration (100%) ships.
- The bank-SMS autopilot is a code path only, off by default, with **no
  call site wiring it in yet** — turning it on does nothing until the
  phone wiring is done.
- Fall detection is a **prototype on synthetic samples only**, never a
  safety claim.
- The hotword model was trained on TTS voices, not yours; it
  false-triggers on "peter pan". Real-voice retraining needs your voice
  samples.
- The voice check for sensitive actions is **experimental** — the PIN
  remains the real protection.
- Bhojpuri has no native TTS voice (Hindi voice reads Roman Bhojpuri).
- The malware scan is a basic static check of APK files, **not** a full
  antivirus. Real protection is Google Play Protect plus installing
  only from the Play Store.
- Train/PNR status needs a provider API key, and live data may be
  delayed. Gmail needs an app password (never your normal password)
  and the live login is unverified. YouTube stats need an API key.
- A 7B phone model is not viable on 6 GB RAM — the 1.5B model (~1 GB)
  is the recommendation.
- The one-click Windows installer has not been built or tested on
  Windows yet; the first real build must run on a Windows machine.
- Old git history (up to v3.8.0) still contains personal values from
  before the repo was sanitised.

---

*Peter — free and open source under the MIT licence.
Source: https://github.com/therazput1-web/peter-voice-assistant —
Roadmap: [`PETER_4_ROADMAP.md`](../PETER_4_ROADMAP.md) —
Changelog: [`docs/CHANGELOG.md`](CHANGELOG.md).*
