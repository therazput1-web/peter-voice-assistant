# Beta Recruitment Pack — PETER 6.0 Phase 2, item (b)

> **Status — PREPARED, NOT RECRUITING. 2 Dec 2026.**
>
> This pack is ready to use. **No one has been recruited yet: 0 beta
> users.** Recruitment itself is the user's job — nothing in this
> document has been sent, posted, or shared anywhere, and every
> shareable draft below is marked **DRAFT, NOT POSTED**.
>
> **No fake users, no fake feedback, no fake testimonials, no usage
> numbers.** The feedback store is honestly empty today
> (`python main.py beta summary` prints `0 total` — that zero is a
> fact, not a failure; see `docs/beta-process.md`). The first real
> reports will come from real people, and only then does the fix loop
> start.
>
> **How this pack matches the real machinery:** the feedback store
> (`peter/beta.py`, `beta_feedback` table in `peter.db`), the failure
> tracker (`failures` table), the CLI (`main.py beta …` /
> `main.py failures …`), and the dashboard (`GET /beta`,
> `POST /beta/feedback`) are all shipped. The process they plug into
> is `docs/beta-process.md` — read that before recruiting, because
> it is the contract for what happens to a report after it lands.
> Related: `docs/community-launch-drafts.md` (launch posts) and
> `docs/comparison.md` (honest comparison — use it when a tester
> asks "how is this different from Siri/Alexa?").

## 1. What Peter is — the honest version (use this wording anywhere)

Peter is a **free, open-source, local-first voice assistant** for a
Windows laptop or an Android phone (Termux). Version 5.0.0, MIT
licence. Repo:
<https://github.com/therazput1-web/peter-voice-assistant>

- **What it does:** voice or typed commands for time, weather, news,
  timers, alarms, reminders, expenses, deadlines, notes, local
  memory ("remember that…"), quizzes and study mode, file search in
  `~/peter-files/`, and an on-device LLM (Qwen2.5-1.5B) for open
  questions. English, Hindi and Bhojpuri commands.
- **What makes it different:** your data stays on your device
  (`~/.peter/`, one SQLite store). No account, no subscription, no
  uploads. Cloud AI (Gemini) is opt-in only, with your own key.
  Sensitive actions need a PIN and a one-time 4-digit confirmation
  code — a bare "yes" never confirms anything.
- **Measured, not claimed:** on Peter's own prompt sets, run in the
  VM in text mode — original 205 prompts 205/205 (100%), expanded
  tuning set 694/853 (81.4%), held-out 176 prompts 150/176 =
  85.23%. Full test suite 4,248 passed, 2 failed (known Vosk
  environment failures), 14 skipped. Reports are in the repo
  (`docs/benchmarks/`, `evals/reports/`).
- **What it is NOT — say this to every tester, before they install:**
  - The Android APK has **never been verified on a real phone**.
  - The "Hey Peter" wake word **false-triggers on "peter pan"** and
    was trained on TTS voices, not yours.
  - Bhojpuri has **no native TTS voice** (a Hindi voice reads Roman
    Bhojpuri).
  - The voice check for sensitive actions is **experimental**; the
    PIN is the real protection.
  - The malware scan is a basic static check, **not** a full
    antivirus.
  - Reminders/alarms on the phone fire **only while Peter is
    running**; close Termux and the reminder is lost.
  - It cannot switch the phone off, lock the screen, post to social
    media, or pay by itself. It never handles a UPI PIN.
  - It is not a smart-home controller and not a ChatGPT replacement:
    the on-device model is small (1.5B), and open conversation is
    its weakest area.
- **Who the beta is for:** people willing to install from GitHub,
  run the setup wizard, use Peter for a few days, and report what
  breaks — in plain words, including "I couldn't install it".
  Install problems are the most valuable reports, not the least.

## 2. Invite messages

Send one of these as-is. Do not add promises, superlatives, or
features Peter does not have. Replace `[your name]` with the sender's
real name; do not invent a team, a company, or a user count.

### 2a. Hinglish invite

> Hi, main [your name] — main ek open-source voice assistant, **Peter**,
> bana raha hoon (laptop + Android, free, MIT licence). Aapka data
> aapke device par hi rehta hai — koi account nahi, koi upload nahi.
>
> Mujhe **beta testers** chahiye: jo install karke 3–4 din use karein
> aur batayein kya toota, kya samajh nahi aaya, kya missing hai.
> Install mein dikkat aaye to woh bhi report hai — sabse useful wahi
> hoti hai.
>
> Sach baat pehle: Android app abhi tak kisi real phone par verify
> nahi hua hai, "Hey Peter" kabhi-kabhi "peter pan" par bhi trigger
> ho jaata hai, aur Bhojpuri ke liye abhi koi native voice nahi hai.
> Ye ek beta hai — polished product nahi.
>
> Interested ho to repo yahan hai:
> https://github.com/therazput1-web/peter-voice-assistant
> Setup ke steps `docs/getting-started.md` mein hain, aur feedback
> kaise dena hai, woh is pack ke section 3 mein. Koi fee nahi, koi
> data nahi maanga jaata.

### 2b. English invite

> Hi, I'm [your name]. I'm building **Peter**, a free, open-source,
> local-first voice assistant for Windows laptops and Android phones
> (MIT licence). Your data stays on your device — no account, no
> subscription, no uploads.
>
> I'm looking for **beta testers**: people willing to install it from
> GitHub, use it for 3–4 days, and tell me what breaks, what's
> confusing, and what's missing. If the install itself fails, that
> counts — it's the most useful report of all.
>
> Honest caveats first: the Android app has never been verified on a
> real phone, the "Hey Peter" wake word sometimes false-triggers on
> "peter pan", and there is no native Bhojpuri TTS voice yet. This is
> a beta, not a polished product.
>
> Repo: https://github.com/therazput1-web/peter-voice-assistant
> Setup steps are in `docs/getting-started.md`; how to send feedback
> is in section 3 of the beta pack (`docs/beta-recruitment-pack.md`).
> No fee, and I don't ask for your data.

## 3. Instructions for beta users (send this with the invite)

### 3.1 Install

**Windows (laptop):**

1. Install Python 3.11 or 3.12 from <https://www.python.org/downloads/>
   (tick "Add Python to PATH"). Python 3.13+ works with a patch — see
   `docs/version-support.md` in the repo.
2. Download the repo (GitHub → Code → Download ZIP) or clone it:
   `git clone https://github.com/therazput1-web/peter-voice-assistant.git`
3. Inside the folder, install dependencies:
   `pip install -r requirements.txt`
   - If this fails at `webrtcvad-wheels`, delete that line from your
     local copy of `requirements.txt` and run the install again.
     Peter falls back to loudness detection without it — this is
     expected, not a bug in your setup. (It installs from a binary
     wheel, so it should not need build tools.)
4. Run Peter: `python main.py` (voice mode) or
   `python main.py --text` (type commands; no microphone needed).
   **Try `--text` first** — it removes microphone problems from the
   test.

**Android (Termux):**

1. Install **Termux and Termux:API from F-Droid** (not the Play
   Store — mixed sources do not talk to each other).
2. In Termux: `termux-setup-storage`, then
   `pkg install python termux-api flac` (the `flac` step is required
   — without it every voice command fails), then
   `pip install -r android/requirements.txt`.
3. Get the code into Termux and run:
   `cd peter-voice-assistant/android && python peter_android.py`
   (or `python peter_android.py --text` for text mode).
4. Full phone guide: `android/README.md` in the repo.

**The Kotlin APK** (in `android-app/`) is a thin client over the
local dashboard and is delivered as a sideloaded file, not from a
store. **It has not been verified on a real phone.** If you test it,
say so explicitly in your feedback — that report matters most.

### 3.2 First run — the setup wizard (about 30 seconds)

Run `python main.py setup`. It asks four things (press Enter to skip
anything optional):

1. Your name (if skipped, Peter calls you "friend").
2. Reply language: `en`, `hi` (Hindi) or `bho` (Bhojpuri).
3. Your default city for weather (optional).
4. What Peter should call itself (default "Peter").

It writes your profile to `~/.peter/profile/` (`config.json` and
`knowledge.json`). Nothing about any other user is ever the default.
Run `python main.py setup` again any time to change it.

Try these first commands (voice or `--text` mode):

| Try this | What should happen |
|---|---|
| "What is the time?" | Peter speaks the current time |
| "Weather in Delhi" | Current weather (no API key needed) |
| "Tell me a joke" | A programming joke |
| "Calculate 45 * 12" | 540 |
| "Set a timer for 5 minutes" | Timer; Peter speaks when it finishes |
| "Remember that my favourite colour is blue" | Stored locally |
| "What do you remember about me?" | Recalls what you taught it |
| "Take a note buy milk tomorrow" | Saves a note |
| "Quiz me on DBMS" | Quiz questions, one by one, with a score |
| "What can you do?" | Lists every skill with an example |

Try the guarded confirmation once: say "kharcha 100 chai" (records a
₹100 expense). Peter proposes it and shows a 4-digit code. Saying
just "yes" does **not** confirm it — say `yes <the 4-digit code>`.
Then say "aaj ka kharcha" for today's total. This is how every
consequential action works.

### 3.3 How to send feedback (two ways — use whichever is easier)

**Option A — from the command line (works everywhere):**

```
python main.py beta submit bug "The timer voice is too quiet"
python main.py beta submit feature "Add a weekly expense summary"
python main.py beta submit praise "The Hindi replies feel natural"
python main.py beta submit other "Install failed at webrtcvad-wheels on Windows 11"
```

Categories are `bug`, `feature`, `praise`, or `other`. The reply
confirms the row number. Your text is stored verbatim in
`peter.db` on **your** machine — nothing is uploaded. To send it to
the maintainer, copy the text of your report (or the output of
`python main.py beta list`) and send it to the person who invited
you, or open an issue on the repo.

**Option B — from the local dashboard:**

1. Start Peter with the dashboard: `python main.py --dashboard`.
2. Open the dashboard in your browser (it serves on 127.0.0.1 only)
   and take the token from `~/.peter/dashboard_token` (first start
   prints it once).
3. Open the **Beta** page (`/beta`) to see the summary and open
   failures, and submit feedback from there (token-gated).

Feedback is **text, not voice**, on purpose — saying it aloud would
risk transcription changing the report.

### 3.4 What to report (a good report has these four things)

1. **What you did** — the exact command or step ("I ran
   `python main.py --text` and typed 'set a timer for 5 minutes'").
2. **What happened** — verbatim, including error text ("it said
   'No microphone found'").
3. **What you expected** — one line.
4. **Your setup** — Windows or Android/Termux, Python version,
   voice or text mode. (Install failures: paste the last 20 lines of
   the error.)

Also report: anything confusing in the wizard, any reply that felt
wrong or invented a fact about you, any time Peter did something
consequential without showing a confirmation code, and anything that
crashed. "It worked fine" is also a useful report — say which
commands you tried.

**Privacy note for testers:** everything Peter stores lives in
`~/.peter/` on your device. Your private details go only in a
local `my_info_private.json` that is never uploaded or pushed.
`python main.py memory list` shows what Peter remembers;
`python main.py memory delete <id>` removes one item, and "delete
everything you know about me" wipes local data (double-confirmed).
The privacy dashboard shows **counts only, never contents**.

### 3.5 Leaving the beta

Stop using it, delete the repo folder and `~/.peter/` if you want
your local data gone, and tell the maintainer you're out — one line
is enough. No account to cancel, no subscription to end.

## 4. Ready-to-share post drafts (DRAFT — NOT POSTED)

Each draft below is **unposted**. Post only after the user decides to
recruit, and only the exact text approved. Do not add claims, numbers,
or testimonials that are not in section 1.

### 4a. X / Twitter post — DRAFT, NOT POSTED

> Building in the open: Peter is a free, open-source, local-first
> voice assistant (Windows + Android, MIT). Your data stays on your
> device — no account, no cloud by default.
>
> Looking for beta testers who'll install it from GitHub and tell me
> what breaks. Honest caveats in the repo — APK unverified on real
> phones, wake word still false-triggers.
>
> github.com/therazput1-web/peter-voice-assistant

(Short version, under 280 characters, if the above is too long:)

> Beta testers wanted: Peter, a free open-source local-first voice
> assistant (Windows/Android). Data stays on your device. Install
> from GitHub, break it, tell me what failed.
> github.com/therazput1-web/peter-voice-assistant

### 4b. WhatsApp forward — DRAFT, NOT SENT

> Beta testers chahiye — Peter, ek free open-source voice assistant
> (laptop + Android). Aapka data aapke phone/laptop par hi rehta hai,
> koi account nahi, koi upload nahi.
>
> Kaam: GitHub se install karo, 3–4 din use karo, aur jo toote ya
> samajh na aaye woh batao. Install fail ho to woh bhi report hai.
>
> Sach: Android app abhi real phone par verify nahi hua, "Hey Peter"
> kabhi-kabhi galat trigger hota hai. Beta hai, polished product
> nahi.
>
> Repo: https://github.com/therazput1-web/peter-voice-assistant

### 4c. LinkedIn post — DRAFT, NOT POSTED

> I'm building Peter, a free and open-source voice assistant for
> Windows and Android — local-first by design. Your data stays on
> your device: no account, no subscription, no uploads. Cloud AI is
> opt-in only, with your own key.
>
> I'm looking for beta testers: install it from GitHub, use it for a
> few days, and report what breaks — including install failures,
> which are the most useful reports of all.
>
> Being upfront about the limits: the Android app hasn't been
> verified on a real phone yet, the wake word still false-triggers,
> and there's no native Bhojpuri TTS voice. Measured results on the
> project's own prompt sets (205/205 original, 150/176 held-out)
> are in the repo — not marketing claims.
>
> Repo: https://github.com/therazput1-web/peter-voice-assistant
>
> If you test it, thank you. If you break it, even better — tell me
> how.

## 5. Notes for the recruiter (the user — read before sending anything)

- **Target:** 50–100 beta users (tracker 1F.3). Start small: 5–10
  people you know, fix what they find, then widen. A flood of
  install-failure reports you cannot triage helps nobody.
- **Who to ask first:** people with a Windows laptop or an Android
  phone with Termux patience — not people expecting a finished app.
  The invite says this plainly; do not soften it when forwarding.
- **What not to promise:** no timeline, no feature ("coming soon"
  means nothing until it ships), no reward, no "it works on phones"
  — the APK is unverified, and saying otherwise would be false.
- **When a report lands:** follow `docs/beta-process.md` — triage
  weekly (`main.py beta list`, `main.py failures list`), reproduce
  on the same kind of machine, fix with a regression test that cites
  the feedback id, close it, and tell the reporter (if they left
  contact) which version fixed it. Group duplicates under the first
  report; never delete them — they are the frequency signal.
- **What not to do:** never invent a tester, a report, a
  testimonial, or a user count to make the program look active. An
  empty store with `0 total` is honest; a filled one with invented
  rows is fraud, and it would poison the failure tracker the whole
  program relies on.
- **Recruitment is your action.** No agent sends these invites or
  posts these drafts. When you decide to start, send the invite in
  §2 yourself (or tell the agent exactly who to send it to and
  through which channel), and approve the exact post text before
  anything goes out.
- **Keep this pack current:** if a limit in §1 is fixed (e.g. the
  APK gets verified on a real phone), update §1, §2 and §4 together
  — a stale caveat is as bad as a missing one.
