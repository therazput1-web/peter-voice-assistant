# Peter — Demo Video Script (Phase 8, item 1G.4 / E7.4)

> **Status:** DRAFT script for a 60–90 second demo video. It has **not**
> been recorded. The shot list below still shows capabilities that were
> **implemented and tested in v3.8.1 (Phase 1)** — grounded in
> `docs/CHANGELOG.md`, `README.md`, `docs/commands.md` and
> `android/README.md`. **Phase 8 update:** PETER 4.0.0 is now complete, so
> new shots MAY be added for the agent loop, plugin marketplace, streaming
> voice, backup/restore and the dashboard — but only from the real, tested
> features in `docs/commands.md`; nothing is filmed as if it exists before
> it is built and tested. Sample user in the script: **Alex**
> (fictional). Target total runtime: **~75 seconds**.

## Format

- **Style:** screen recording of a real Peter session (laptop terminal
  in `--text` mode for readability, plus one short voice clip), with
  on-screen captions. No actor, no staged phone footage — the APK has
  not been verified on a real phone, so no phone footage is used.
- **Voiceover:** one calm English voice, plain words, no hype.
  Voiceover lines are the exact lines below.
- **Music:** none required; a quiet bed is optional. No copyrighted music.
- **Captions:** every on-screen text line below appears as a caption,
  exactly as written.

## Shot list

### Shot 1 — Hook (0:00–0:08, ~8 s)

- **Visual:** laptop terminal. Typed: `python main.py --text`.
  Peter prints its greeting. Alex types: `what is the time?`
  Peter answers with the current time.
- **On-screen text:** `Peter — your voice assistant. Free. Local-first. Open source.`
- **Voiceover:** "This is Peter. A voice assistant that runs on your
  laptop and your phone — and keeps your data on your device."

### Shot 2 — Three languages (0:08–0:16, ~8 s)

- **Visual:** same terminal. Alex types `samay kya hai?` — Peter
  answers in Hindi. Then `speak english`, then `what is the time?` —
  Peter answers in English.
- **On-screen text:** `English · Hindi · Bhojpuri`
- **Voiceover:** "English, Hindi, and Bhojpuri. Switch any time."

### Shot 3 — It remembers (0:16–0:26, ~10 s)

- **Visual:** Alex types `remember that my favourite colour is blue`.
  Peter confirms it is saved. Alex types `what do you remember about
  me?` Peter answers: his favourite colour is blue.
- **On-screen text:** `It remembers — on your device. Never uploaded.`
- **Voiceover:** "Teach Peter a fact, and he remembers it — in a
  database on your device, never uploaded anywhere."

### Shot 4 — Everyday commands (0:26–0:36, ~10 s)

- **Visual:** quick cuts, one command each. `weather in Delhi` →
  current weather. `calculate 45 * 12` → `540`. `set a timer for 5
  minutes` → timer set.
- **On-screen text:** `124 commands on the laptop. Weather, calculator, timers, news, notes, quiz.`
- **Voiceover:** "Weather, maths, timers, news, notes — over a hundred
  commands, all local-first."

### Shot 5 — Guarded actions (0:36–0:48, ~12 s)

- **Visual:** Alex types `kharcha 100 chai`. Peter proposes the
  expense and shows a 4-digit confirmation code. Alex types `yes`
  alone — Peter does **not** confirm. Alex types `yes 4821` (the code
  shown) — the expense is recorded. Then `aaj ka kharcha` shows the
  total.
- **On-screen text:** `A bare "yes" never confirms. Only yes + the code.`
- **Voiceover:** "Money moves need more than a yes. Peter proposes the
  action, and only your confirmation code runs it."

### Shot 6 — Your notes, searchable (0:48–0:58, ~10 s)

- **Visual:** a file `notes.txt` in `~/peter-files/` is shown briefly.
  Alex types `what do my notes say about DBMS?` Peter answers from the
  note and names the file it came from.
- **On-screen text:** `Your notes, searchable. Answers quote the file.`
- **Voiceover:** "Ask about your own notes, and Peter answers from
  them — and tells you which file it came from."

### Shot 7 — On-device AI, honest about what it does not know (0:58–1:08, ~10 s)

- **Visual:** Alex types a general question Peter cannot answer from
  commands, e.g. `what is the capital of France?` Peter answers from
  the on-device model, labelled as on-device AI. Then Alex types a
  personal question Peter was never taught, e.g. `what is my brother's
  name?` Peter answers: "I don't know."
- **On-screen text:** `On-device AI. It never invents facts about you.`
- **Voiceover:** "Free-form questions go to a small model on your
  device. And if Peter was never told a fact about you, he says so —
  he never invents one."

### Shot 8 — Close (1:08–1:15, ~7 s)

- **Visual:** terminal shows `python main.py setup` — the wizard
  asking for a name and language. Cut to the Peter logo / repo name on
  screen.
- **On-screen text:** `Think intelligently. Remember context. Plan independently. Execute safely. Verify everything.`
- **Voiceover:** "Peter. Free, open source, and yours.
  Get it on GitHub — link in the description."

## Total runtime

| Section | Time |
|---|---|
| Shot 1 — Hook | 0:00–0:08 |
| Shot 2 — Languages | 0:08–0:16 |
| Shot 3 — Memory | 0:16–0:26 |
| Shot 4 — Commands | 0:26–0:36 |
| Shot 5 — Guarded actions | 0:36–0:48 |
| Shot 6 — Notes search | 0:48–0:58 |
| Shot 7 — On-device AI | 0:58–1:08 |
| Shot 8 — Close | 1:08–1:15 |
| **Total** | **~75 seconds** |

## What this video deliberately does NOT show

These are real limits, recorded in `docs/CHANGELOG.md` and
`docs/architecture.md` — filming them as working features would be a
false claim:

- **No phone footage.** The APK has not been verified on a real phone.
  Phone features (Termux) are real, but this video uses the laptop so
  every frame is verifiable.
- **No agent loop / multi-step planning.** That is Phase 2 (tracker
  1B.1), in progress, not shipped.
- **No plugin marketplace.** Scaffolding exists; there is no
  marketplace and plugins are not signed or verified (tracker 1G.1).
- **No native Bhojpuri voice.** Bhojpuri replies are Roman script read
  by the Hindi voice.
- **No streaming / instant voice.** Response-time targets (1 s response
  start, sub-300 ms first audio) are Phase 4 work, not measured yet.
- **No benchmark comparison** with Google Assistant, Siri or ChatGPT
  Voice. No such benchmark exists yet (tracker 1F.2).
- **No 8-tool function calling.** Only the shipped 6-tool set (18/18
  value-exact) is shown, in Shot 5.
- **No SOS, UPI payment, or bank-SMS autopilot.** SOS sends a real SMS
  and UPI moves real money — neither belongs in a demo. The autopilot
  has no call site yet and turning it on does nothing.

## Recording checklist (before filming)

- [ ] Fresh clone of the repo at v3.8.1; `pip install -r requirements.txt`.
- [ ] Run the wizard once as the fictional user **Alex**; use only
      fictional data in every shot (no real names, numbers, PNRs, keys).
- [ ] Rehearse Shot 5 with a real confirmation code — film the actual
      code Peter prints, not a typed-in one.
- [ ] Shot 7: verify the "I don't know" refusal on camera; do not
      re-record until it refuses, and do not edit in a refusal.
- [ ] Keep the terminal font large enough to read at 1080p.
- [ ] Description links: repo
      (https://github.com/therazput1-web/peter-voice-assistant),
      getting-started guide (`docs/getting-started.md`), changelog
      (`docs/CHANGELOG.md`).
