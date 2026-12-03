# Peter vs Other Voice Assistants — Docs-Based Comparison

> **Status — PETER 6.0 Phase 2, item (j), 2 Dec 2026.**
> This is a **docs-based** comparison only. It compares what the
> assistants' public documentation says about them: documented
> features, architecture, privacy, offline capability, extensibility,
> and cost/licence. It contains **no measured performance comparison**
> — no latency, accuracy, or task-success numbers for any competitor,
> and no head-to-head score against Peter. The device-based
> performance comparison stays **BLOCKED** (see §7): it needs the
> user's devices, accounts, a human operator, and his explicit
> go-ahead, per `docs/benchmarks/comparison-protocol.md` §5 and §8.
>
> **Rules followed here** (from `docs/benchmarks/comparison-protocol.md`
> §1): no comparison number is published without a real measured run.
> Every claim about a competitor cites a public source (§8). Every
> claim about Peter cites the repo's own verified reports (§1). Where a
> source is secondary (a third party reporting what a vendor page
> says), that is stated, not hidden.
>
> **The old v3.8.0-vs-4.0.0 table** that used to live in this file is
> preserved unchanged at
> `docs/comparison-v3.8-vs-4.0-historical.md`. It is a historical
> record, not a competitor comparison, and nothing in it is used here.

## 1. Peter's verified state (the baseline for every row below)

All figures below are from the repo's own verified reports — nothing
here is estimated or carried over from an older version.

| Fact | Value | Source |
|---|---|---|
| Version | 5.0.0 (PETER 6.0 program in progress; version stays 5.0.0) | `docs/CHANGELOG.md` (6.0 Phase 1), `pyproject.toml` |
| Licence / cost | MIT, free, no account, no subscription | `LICENSE`, `README.md` |
| Features / tools | 125 features; 77 agent tools; 34 function-calling tools | `PETER_50_IMPLEMENTATION_ROADMAP.md` §0.9 (125/77 baseline); `docs/CHANGELOG.md` 6.0 Phase 1 (77 tools, function-calling 34) |
| Benchmark, original 205-prompt set | **205/205 (100%)**, task success 1.00 | `docs/benchmarks/comparison-protocol.md` §8; report `evals/benchmarks/reports/benchmark-2026-12-02-032551.json` |
| Benchmark, expanded tuning set | **694/853 (81.4%)** of 1,029 prompts | `docs/benchmarks/comparison-protocol.md` §8; report `evals/benchmarks/reports/benchmark-2026-12-02-042245.json` |
| Benchmark, held-out (final, untuned) | **150/176 = 85.23%** | `docs/CHANGELOG.md` 6.0 Phase 1; report `evals/reports/held-out-2026-12-02.json` |
| Offline eval | **138/140** scored | `docs/CHANGELOG.md` 5.0.0 §Section 10; `docs/architecture.md` |
| Test suite | 4,248 passed, 2 failed (known Vosk environment failures), 14 skipped; ruff clean; mypy 0 errors / 267 files | `docs/CHANGELOG.md` 6.0 Phase 1 |
| Offline capability | 12 features work offline; voice input degraded without a mic (text mode fallback); Gemini cloud answers need internet | `docs/offline-capabilities.md` (generated from `peter/degradation.py`) |
| On-device AI | Local LLM (Qwen2.5-1.5B, ~1 GB; 0.5B ~380 MB on low-RAM phones); Gemini only with opt-in + the user's own key | `docs/getting-started.md` §6 |
| Privacy design | Local-first: data in `~/.peter/` (SQLite `peter.db`); no uploads; Argon2id PIN with brute-force lockout (5 failures → 60 s / 5 min / 15 min); prompt-injection defence 25/25; encrypted backups; HMAC-SHA256 plugin signing | `docs/CHANGELOG.md` 6.0 Phase 1; `docs/security-architecture.md`; `docs/plugins/manifest-spec.md` |
| Platforms | Windows laptop (Python), Android via Termux, Kotlin APK thin client | `docs/getting-started.md` |
| Languages | English, Hindi, Bhojpuri (Roman) commands; Hindi TTS via Piper; **no native Bhojpuri TTS voice** | `docs/getting-started.md` §9 |

**Honest limits that apply to every comparison below** (from
`docs/getting-started.md` §9): the APK has **not** been verified on a
real phone; the hotword model false-triggers on "peter pan" and was
trained on TTS voices, not the user's; Bhojpuri has no native TTS
voice; the voice check for sensitive actions is **experimental** and
the PIN remains the real protection; the malware scan is a basic
static check, **not** a full antivirus; reminders/alarms on the phone
fire only while Peter is running; the bank-SMS autopilot is a code
path only, off by default, with no call site; fall detection is a
synthetic-only prototype, never a safety claim. A 7B phone model is
not viable on 6 GB RAM; the 1.5B model is the recommendation.

## 2. The assistants compared

| Assistant | Vendor / status | Why it is in this comparison |
|---|---|---|
| **Gemini** (successor to Google Assistant on mobile) | Google | The default assistant on Android phones since 2026; the direct comparison target for Peter on Android |
| **Siri** | Apple | The default assistant on iPhone; the strongest documented on-device-privacy story among the big vendors |
| **Alexa** | Amazon | The dominant smart-speaker assistant; the largest third-party skill ecosystem |
| **Mycroft / OpenVoiceOS (OVOS)** | Community (Mycroft AI Inc. shut down early 2023) | The closest open-source predecessor to Peter — the cautionary tale and the nearest design relative |
| **Home Assistant Assist** | Open Home Foundation / Nabu Casa | The closest open-source, fully-local voice stack in active development; smart-home focused |
| **ChatGPT Voice (Live)** | OpenAI | The strongest general conversational voice product; the benchmark for "just talk to it" quality |

Google Assistant itself is listed as a *former* product, not a live
competitor: Google is removing it from Android phones and replacing
it with Gemini (see §3.1). Comparing Peter against "Google
Assistant" in 2026 means comparing against Gemini.

## 3. What each competitor's public documentation says

### 3.1 Google — Gemini (replacing Google Assistant)

- **Transition.** Google announced in a March 2025 blog post that
  Gemini would replace Google Assistant on most mobile devices, and
  reporting of Google's rollout puts the removal from compatible
  Android phones, tablets, Wear OS watches, supported earbuds and
  phone-projected Android Auto at **4 September 2026**, rolling out
  over several weeks and irreversible once a device is migrated.
  Smart displays, speakers, TVs, cars with Google built-in and Pixel
  Tablets keep Assistant for now. (Secondary source summarising
  Google's blog post and Gemini Apps Help:
  <https://www.layer3labs.io/comparisons/gemini-vs-google-assistant>.)
- **Architecture.** Cloud-first. On-device Gemini (Gemini Nano)
  exists only on recent flagship hardware; reporting notes that
  anything older runs commands through the cloud. Gemini needs
  Android 10+ and 2 GB RAM minimum on Android. (Same secondary
  source.)
- **Privacy — what leaves the device.** Google's Gemini Apps Privacy
  Notice states that Google collects what you say to Gemini Apps
  (prompts spoken or submitted, tasks asked), what you share (files,
  videos, screens, photos, imported chats, page content), content
  Gemini generates, information about the steps its technologies take
  to do tasks, and information from connected apps, browsers and
  devices. The notice supplements the Google Privacy Policy.
  Source (primary): Google, "Gemini Apps Privacy Hub",
  <https://support.google.com/gemini/answer/13594961?visit_id=639274884184557063-2503262284&p=privacy_help&rd=1>
  (notice last updated 29 June 2026, per that page).
- **Offline capability.** None documented: Gemini is a cloud
  service; voice, understanding and answers require a connection.
  (No offline mode is described in the Privacy Hub or the
  transition reporting above.)
- **Extensibility.** Google **sunset Conversational Actions on
  13 June 2023** — third-party custom conversational experiences for
  Google Assistant "will no longer be available to users or
  developers". App Actions, Smart Home, Media Actions and web-content
  actions were unaffected by that sunset. As of mid-2026 there is no
  documented stable third-party extension path for Gemini comparable
  to the old Actions platform. Source (primary): Google for
  Developers, "Conversational Actions sunset overview",
  <https://developers.google.com/assistant/ca-sunset>.
- **Cost / licence.** Free to use as the device assistant; advanced
  capabilities sit behind Google AI Pro/Ultra subscriptions in some
  regions. Closed source; requires a Google account.

### 3.2 Apple — Siri

- **Features.** System assistant on iPhone/iPad/Mac/Watch/HomePod:
  device control, messages, calls, timers, reminders, smart home
  (HomeKit), on-device personal-context search ("what was that recipe
  Mia sent me"), and — via Apple Intelligence — writing help and
  ChatGPT hand-off for broader world knowledge (the ChatGPT hand-off
  is opt-in per request and Apple states it does not share the
  request with OpenAI without the user's say-so; that hand-off detail
  is Apple's own claim, not independently verified here).
- **Architecture.** Hybrid, on-device first where possible. Apple's
  8 January 2025 statement: "Siri is designed to do as much
  processing as possible right on a user's device"; on capable
  devices the audio of a request "is processed entirely on device
  using the Neural Engine, unless a user chooses to share it with
  Apple". Requests needing larger models go to **Private Cloud
  Compute**, which Apple states does not store the data or make it
  accessible to Apple. Source (primary): Apple, "Our longstanding
  privacy commitment with Siri",
  <https://www.apple.com/newsroom/2025/01/our-longstanding-privacy-commitment-with-siri/>.
- **Privacy — what leaves the device.** Apple states Siri searches
  and requests are **not associated with the Apple Account**; a
  random device identifier (rotating multiple times per hour) is used
  instead. Apple "has never used Siri data to build marketing
  profiles, never made it available for advertising, and never sold
  it to anyone". Audio recordings are not retained unless the user
  opts in to Improve Siri. Some requests (e.g. web search, playing an
  album) are sent to Apple and may be stored to improve Search/Siri
  unless Improve Search is disabled. Source (primary): the Apple
  statement above, and Apple Legal, "Siri, Dictation & Privacy",
  <https://www.apple.com/legal/privacy/data/en/ask-siri-dictation/>.
- **Offline capability.** Partial and documented as such: on-device
  processing covers requests that do not need live data (reading
  unread messages, on-device suggestions); anything needing
  real-time information goes to Apple servers or Private Cloud
  Compute. There is no general offline conversational mode.
- **Extensibility.** Siri Shortcuts and App Intents let apps expose
  actions to Siri; developers build against Apple's frameworks, not
  an open plugin system. Closed ecosystem, Apple review.
- **Cost / licence.** Free, bundled with Apple hardware. Closed
  source; requires an Apple device and (for most features) an Apple
  Account. No Android/Windows version.

### 3.3 Amazon — Alexa

- **Features.** Smart-speaker and app assistant: music, timers,
  reminders, shopping, smart-home control, routines, calling/messaging.
  The largest installed base of voice-controlled smart-home devices.
- **Architecture.** Cloud-first. Amazon's own help page: "When you
  speak to Alexa, a recording of what you asked Alexa is sent to
  Amazon's cloud where we process your request." Wake-word detection
  is on-device; everything after the wake word is processed in the
  cloud. Source (primary): Amazon, "Alexa, Echo Devices, and Your
  Privacy",
  <https://www.amazon.in/gp/help/customer/display.html?nodeId=GVP69FUJ48X9DK8V>.
- **Privacy — what leaves the device.** The audio of every request
  (plus a fraction of a second before the wake word) is streamed to
  Amazon's cloud and transcribed there. Recordings are stored by
  default and are reviewable/deletable (one by one, by date range, by
  device, or all at once); auto-delete after 3 or 18 months is
  available, as is a "don't save recordings" setting (transcripts
  are still kept for 30 days in that mode, per Amazon's page and
  independent reporting of it). A microphone-off button disconnects
  mic power. All data streamed between device and cloud is encrypted.
  Source: the Amazon help page above.
- **Offline capability.** None: without a connection Alexa cannot
  answer, because processing is in the cloud. (No offline mode is
  described on the page cited.)
- **Extensibility.** Alexa Skills (Alexa Skills Kit) — the largest
  third-party voice-skill catalogue of any assistant. Skills run in
  Amazon's cloud, are published through Amazon, and their permissions
  are managed in the Alexa app. Closed platform, Amazon review.
- **Cost / licence.** The service is free; it requires an Echo
  device (or the Alexa app) and an Amazon account. Closed source.

### 3.4 Mycroft / OpenVoiceOS (OVOS)

- **Status — read this first.** Mycroft AI, Inc. — the company
  behind the open-source Mycroft assistant and the Mark I/II smart
  speakers — **ceased development in early 2023** (funding problems
  and a patent lawsuit are both cited) and open-sourced its remaining
  code. The upstream repository is archived/read-only; the last
  commit landed 8 September 2024. The project continues as the
  community fork **OpenVoiceOS (OVOS)**, run by a non-profit
  foundation, and Neon AI took over Mark II software support.
  Sources: Wikipedia, "Mycroft (software)",
  <https://en.wikipedia.org/wiki/Mycroft_(software)>; OVOS core
  README, <https://github.com/OpenVoiceOS/ovos-core/tree/V0.0.8a97>.
- **Features.** Full voice-assistant stack: wake word, STT, intent
  understanding, skill execution, TTS. Smart-speaker oriented (Mark
  II hardware). General-purpose skills, but a smaller skill ecosystem
  than Alexa and no built-in personal-productivity suite comparable
  to Peter's (expenses, deadlines, quizzes, study mode, diary).
- **Architecture.** Open source (Apache-2.0), Linux/Raspberry Pi.
  OVOS-core is "fully modular", unlike the original Mycroft-core,
  and "All Mycroft Skills and Plugins should work normally with
  OVOS-core". The stack **can be configured fully offline**
  (local STT/TTS/NLU), though the original Mycroft default used
  cloud services for parts of the pipeline. Source: OVOS README
  above.
- **Privacy — what leaves the device.** Configurable: with a fully
  local configuration, nothing leaves the device; with cloud
  back-ends enabled, audio/text goes to the chosen provider. There
  is no vendor cloud account and no telemetry by design. (This
  follows from the architecture documented in the OVOS README; no
  central privacy policy exists because there is no central service.)
- **Offline capability.** Yes — fully offline operation is a
  supported configuration, the same design goal Peter has.
- **Extensibility.** Skills (Python) with a manifest-style skill
  format inherited from Mycroft; community skill catalogue. No
  signing/verification infrastructure comparable to Peter's
  HMAC-SHA256 plugin signatures is documented for OVOS skills.
- **Cost / licence.** Free, Apache-2.0. No account. The caution for
  Peter: Mycroft shows that an open-source voice assistant can die
  as a *company* even while its code survives — sustainability
  (maintainers, not just code) is the risk, and Peter today has one
  maintainer and zero external contributors.

### 3.5 Home Assistant Assist

- **Features.** Voice assistant built into Home Assistant, focused
  on **smart-home control**: lights, climate, covers, media,
  automations, and custom sentences. It is not a general personal
  assistant — it has no built-in expenses, deadlines, quiz/study
  mode, diary, or personal memory comparable to Peter's. It can use
  an LLM (local or cloud) as its conversation agent for more open
  requests.
- **Architecture.** Open source; runs on the user's own hardware
  (Home Assistant OS on a Pi, Green, or server). Pipeline: wake
  word (openWakeWord) → STT (Whisper or Speech-to-Phrase) → intent /
  LLM → TTS (Piper), wired together by the **Wyoming protocol**.
  Source (primary): Home Assistant docs, "Set up a fully local voice
  assistant",
  <https://rc.home-assistant.io/voice_control/voice_remote_local_assistant>,
  and "Assist",
  <https://rc.home-assistant.io/voice_control>.
- **Privacy — what leaves the device.** With a fully local pipeline,
  nothing: "Assist can run entirely on your own hardware. Your
  spoken commands never leave your home." A cloud option exists
  (Home Assistant Cloud / Home Assistant Link) for low-powered
  hardware, and LLM conversation agents can be cloud providers —
  both are opt-in. Source: the Home Assistant local-assistant guide
  above.
- **Offline capability.** Yes — fully local is a documented,
  supported configuration, including a "focused local processing"
  mode for low-powered hardware. Source: Home Assistant Voice
  Preview Edition page,
  <https://www.home-Assistant.io/voice-pe>.
- **Extensibility.** Custom sentences, intents, automations, and
  integrations — thousands of them — plus ESPHome voice satellites
  users build themselves. The extension model is home-automation
  shaped, not general-purpose tools. The recommended dedicated
  hardware, Home Assistant Voice Preview Edition, is $69 / €59
  (recommended MSRP, per the page above).
- **Cost / licence.** Free and open source (Apache-2.0 for Home
  Assistant core); the optional Home Assistant Cloud subscription
  exists for remote access and cloud voice. No account needed for a
  local setup.

### 3.6 OpenAI — ChatGPT Voice (Live)

- **Features.** General conversational voice: open-ended dialogue,
  web search, memory, widgets and plugins inside ChatGPT. No native
  device control (no timers/alarms on the phone OS, no SMS/calls,
  no smart home) — it is a conversational agent, not a device
  assistant.
- **Architecture.** Cloud-only. Voice is processed by OpenAI's
  servers (GPT-Live models); there is no on-device mode.
- **Privacy — what leaves the device.** Everything: audio and
  conversation go to OpenAI's servers and are stored per OpenAI's
  data policies (audio kept 30 days, per reporting of OpenAI's help
  pages). This is inherent to the architecture — there is no local
  processing path to opt into.
- **Offline capability.** None.
- **Extensibility.** GPTs / plugins inside ChatGPT, all cloud-side
  and OpenAI-reviewed. No on-device plugin system.
- **Cost / licence.** Free with limits; paid plans buy more voice
  time. Per OpenAI's Help Center (as reported by independent guides
  that quote it — **secondary sources**, the help page itself was not
  fetched for this document): Free gets limited access to the smaller
  GPT-Live-1.1 Quip model; Go and Plus get 3 hours of Live voice per
  rolling 24 hours; Pro ($100/month) gets 15 hours; Pro ($200/month)
  is unlimited subject to abuse guardrails. The older Advanced and
  Standard voice modes retire on **11 December 2026** and users are
  moved to Live automatically. Sources (secondary, quoting OpenAI
  Help Center, checked Nov 2026):
  <https://aiforregulars.com/guides/chatgpt-voice-mode>,
  <https://lmspedia.org/chatgpt-advanced-voice-retirement/>.
  Closed source; requires an OpenAI account.

## 4. Side-by-side table

"Documented" means the vendor's own public documentation says so.
"Not measured" means this document makes no claim either way.

| Dimension | Peter (5.0.0) | Gemini (Google) | Siri (Apple) | Alexa (Amazon) | Mycroft / OVOS | Home Assistant Assist | ChatGPT Voice (Live) |
|---|---|---|---|---|---|---|---|
| Licence | MIT, open source | Closed | Closed | Closed | Apache-2.0, open source | Open source | Closed |
| Cost to the user | Free, no account | Free as device assistant; Pro/Ultra for advanced tiers | Free, bundled with Apple hardware | Free service; needs Echo/app + Amazon account | Free, no account | Free; optional Cloud subscription | Free with limits; Go/Plus/Pro for more hours |
| Account required | No | Google account | Apple Account (most features) | Amazon account | No | No (local) | OpenAI account |
| Architecture | Local-first; local LLM on-device; cloud (Gemini) opt-in only | Cloud-first; on-device only on recent flagships | Hybrid, on-device first where possible; Private Cloud Compute for larger models | Cloud-first; wake word only on-device | Configurable; fully offline possible | Local-first; cloud optional | Cloud-only |
| What leaves the device (default) | Nothing, unless the user opts into Gemini (own key) or a web lookup | Prompts, shared files/screens, generated content, connected-app data (per Gemini Privacy Notice) | As little as possible; some requests go to Apple / PCC; random device ID, not Apple Account | Audio of every request + pre-wake-word fraction, transcribed in Amazon's cloud | Nothing in a fully local config; provider-dependent otherwise | Nothing in a fully local pipeline | Everything (audio + conversation to OpenAI servers) |
| Offline capability | 12 features work offline; local LLM answers offline; weather/news/Gemini need internet | None documented | Partial (on-device requests only) | None | Yes (fully offline config) | Yes (fully local pipeline) | None |
| Wake word | "Hey Peter" (OpenWakeWord; false-triggers on "peter pan") | "Hey Google" | "Hey Siri" | "Alexa" / "Amazon" / "Echo" / "Computer" / "Ziggy" | Configurable | Configurable (openWakeWord) | None (tap to talk) |
| Personal productivity (expenses, deadlines, reminders, diary, notes, quiz/study) | Yes — built in, local | Reminders/tasks via Google apps (cloud) | Reminders, notes via Apple apps | Reminders, lists, routines | Not built in (skills exist) | Not built in (automations instead) | No (conversation only) |
| Smart-home control | No (out of scope; no devices) | Yes (Google Home) | Yes (HomeKit) | Yes (largest device base) | Via skills | Yes — its core purpose | No |
| Device control (calls, SMS, flashlight, apps) | Yes, on Android via Termux (calls/SMS open the app; Peter never dials or pays alone) | Yes, via Android | Yes, via iOS | Limited (calling/messaging on Echo) | Limited | Via Home Assistant entities | No |
| Multilingual / Hinglish | English, Hindi, Bhojpuri commands; Hindi TTS; no native Bhojpuri TTS voice | Many languages; Hinglish not a documented strength | Many languages | Many languages; Hindi supported | Community translations | Many languages, community-driven | Many languages |
| Extensibility / plugins | Plugin system: manifest, loader, sandbox, HMAC-SHA256 signing; **no marketplace; no third-party plugins shipped** | Conversational Actions **sunset 13 Jun 2023**; no stable third-party path documented for Gemini | Shortcuts / App Intents (Apple-reviewed) | Alexa Skills — largest catalogue | Skills (Python), community catalogue | Custom sentences, intents, integrations (thousands) | GPTs / plugins (cloud, OpenAI-reviewed) |
| Verified task benchmark | 205/205 original; 694/853 tuning; held-out 150/176 = 85.23%; offline eval 138/140 (repo reports) | Not measured | Not measured | Not measured | Not measured | Not measured | Not measured |
| Real-device verification | **None yet** — APK never run on a real phone; voice latency budgets unmeasured on hardware | Ships on billions of devices | Ships on billions of devices | Ships on hundreds of millions of devices | Mark II shipped to backers (2022) | Voice Preview Edition shipping ($69) | Ships on all major phones |
| Independent security audit | None (blocked — needs a third party) | Not public | Not public | Not public | None known | None known | Not public |

## 5. Honest findings — where Peter is ahead, behind, and level

### Where Peter is ahead

- **Privacy by default.** Peter and the two open local stacks
  (OVOS, Home Assistant Assist) are the only assistants here whose
  *default* sends nothing off the device. Siri is close on paper
  (on-device first, random identifier, no ad profiles) but it is
  closed source and its guarantees are Apple's word; Peter's are
  verifiable in the code and the data directory. Gemini, Alexa and
  ChatGPT Voice all send request audio/content to a vendor cloud by
  design.
- **Cost and control.** Free, MIT, no account, no subscription, no
  usage clock. ChatGPT Voice rations hours by plan; Gemini gates
  advanced tiers behind Pro/Ultra; Alexa and Siri are free only
  inside their vendors' hardware/account ecosystems.
- **Local AI on modest hardware.** A 1.5B model runs on-device on a
  6 GB phone; the offline capability matrix is generated from the
  live code (`docs/offline-capabilities.md`). OVOS and Home
  Assistant can do this too; the three big vendors cannot (or only
  on flagship hardware).
- **Personal-productivity depth, locally.** Expenses with nonce
  confirmations, deadlines, diary, habit tracker, quiz/study mode,
  local memory with categories and duplicate detection — all stored
  in one SQLite store the user owns. None of the competitors offers
  this combination *without* an account and a cloud.
- **Security posture for a hobby project.** Argon2id PIN with
  brute-force lockout, nonce confirmations, injection defence
  (25/25), encrypted backups, plugin signing, audit log — documented
  and tested, not claimed. The big vendors do not publish an
  equivalent per-user security model because their model is
  account-based.

### Where Peter is behind — stated plainly

- **Conversational quality.** ChatGPT Voice (Live) and Gemini are
  frontier conversational models with web-scale knowledge, natural
  turn-taking, interruption handling and memory across sessions.
  Peter's local 1.5B model is a small model; its held-out 85.23% is
  on Peter's own 176-prompt set, not on a shared benchmark, and
  says nothing about open conversation. This is the single largest
  capability gap, and no honest reading closes it.
- **Smart home.** Peter has no smart-home control at all (out of
  scope; no devices). Alexa, Google Home and Home Assistant are
  years ahead; Siri/HomeKit is ahead. Home Assistant Assist is the
  closest model for what Peter *could* add later, and it is not
  Peter's job today.
- **Polish and real-device proof.** The big three ship on billions
  of devices with tuned wake words, noise handling and battery
  behaviour. Peter's APK has never run on a real phone, the hotword
  false-triggers on "peter pan", Bhojpuri has no native TTS voice,
  and voice latency on hardware is unmeasured. Home Assistant's
  Voice Preview Edition ($69) and even the orphaned Mycroft Mark II
  have shipped hardware; Peter does not.
- **Ecosystem and longevity.** Alexa has the largest skill
  catalogue; Google and Apple have platform review and distribution.
  Peter has a plugin system (manifest, loader, sandbox, signing)
  with **no marketplace and no third-party plugins**. Mycroft is the
  warning: an open-source assistant can lose its company and its
  momentum. Peter today has one maintainer and zero external
  contributors.
- **Languages.** The big vendors support dozens of languages with
  native TTS. Peter supports English/Hindi/Bhojpuri commands with a
  Hindi TTS voice and no native Bhojpuri voice — a real gap for its
  own target users.
- **Convenience.** Peter needs a manual install (Python, Termux,
  model downloads, optional keys); the vendors need only an account
  sign-in. The setup wizard narrows this gap but does not close it.

### Where Peter is level

- **Offline design.** Level with OVOS and Home Assistant Assist
  (fully local is a real, supported configuration). Ahead of Siri
  (partial) and the cloud-only three.
- **Extensibility shape.** Peter's plugin manifest + sandbox +
  signing is a *design* on par with OVOS skills and Home Assistant
  integrations, and ahead of Gemini's current position (no stable
  third-party path since the 2023 sunset). But it is scaffolding
  without a marketplace or any third-party plugin, so in *practice*
  it is behind Alexa and Home Assistant.
- **Honesty of claims.** Peter publishes its failures (failure
  tracker, `docs/beta-process.md`), its blocked items, and its
  exact benchmark reports. The vendors publish marketing. That is a
  process advantage, not a capability one, and it should not be
  presented as if it were.

## 6. What this comparison does NOT say

- It does **not** rank the assistants by quality, accuracy or speed.
  No such ranking exists until a measured run happens (§7).
- It does **not** claim Peter is better overall. On the dimensions
  that most users feel first — conversation quality, smart home,
  polish, language coverage — Peter is behind, and §5 says so.
- It does **not** use any vendor's marketing numbers. Where a
  vendor's own page makes a claim (e.g. Apple's "most private
  digital assistant"), it is reported as the vendor's claim with its
  source, not adopted as a finding.
- Peter's benchmark figures (205/205, 694/853, 150/176, 138/140)
  are **Peter-only, VM, text-mode** results. They measure Peter
  against its own prompt sets. They are not comparable to any
  competitor's numbers, and this document does not compare them.

## 7. What stays BLOCKED — the device-based performance comparison

The performance comparison (same prompts, same scoring, voice-to-
voice, latency, task success, Hinglish handling) is **not done** and
is not attempted here. Per `docs/benchmarks/comparison-protocol.md`
§5 and §8, it needs all of the following, none of which this VM has:

- An Android phone with Gemini (successor to Google Assistant),
  signed in to a Google account.
- An iPhone with Siri, signed in to an Apple account.
- The ChatGPT app (voice mode) on a phone, signed in to an OpenAI
  account — noting whether voice mode required a paid plan at the
  time of the run.
- A human operator to speak the prompts and record replies.
- Peter running on a **real phone** (not the VM text-mode harness),
  so the comparison is voice-to-voice on comparable hardware.
- The user's explicit go-ahead — it uses his devices and accounts,
  and the operator's voice is recorded in the session notes.

The protocol itself is complete (`docs/benchmarks/comparison-
protocol.md`, including the §9 amendments on run-order rotation,
profile-dependent prompt exclusions, text-proxy categories, timeout
and clarification rules, version pinning, and the run sheet). The
24 h soak is also dead (VM restarted ~17:26 UTC on 2 Dec 2026) and
is not restarted by this document. Until a real run produces a real
table with its run sheet, any claim of superiority over Gemini,
Siri or ChatGPT Voice would violate the protocol's §1 and must not
be published. Tracker: 1F.2 / XQ.6 — blocked on measurement.

## 8. Sources

**Peter (repo — verified reports, not web sources):**

- `docs/CHANGELOG.md` — 6.0 Phase 1 (held-out 150/176, tests
  4,248/2/14, PIN lockout, plugin signing) and 5.0.0 (offline eval
  138/140, injection 25/25).
- `docs/benchmarks/comparison-protocol.md` §8 — 205/205 and 694/853
  with report paths; §1, §5 — the no-unmeasured-number rule and the
  blocked device list.
- `docs/offline-capabilities.md` — generated from
  `peter/degradation.py`; 12 features offline.
- `docs/getting-started.md` §6, §9 — optional setups and honest
  limits (APK unverified, hotword false triggers, no Bhojpuri TTS).
- `docs/plugins/manifest-spec.md` — plugin manifest, HMAC-SHA256
  signatures, unsigned plugins installable only from local sources.
- `PETER_50_IMPLEMENTATION_ROADMAP.md` §0.9 — 125 features, 77
  tools baseline.
- `docs/security-architecture.md`, `docs/beta-process.md`.

**Competitors (public sources, read 2 Dec 2026):**

1. Google, "Gemini Apps Privacy Hub" (Privacy Notice, last updated
   29 June 2026) —
   <https://support.google.com/gemini/answer/13594961?visit_id=639274884184557063-2503262284&p=privacy_help&rd=1>
2. Layer3 Labs, "Gemini vs Google Assistant" (secondary — summarises
   Google's March 2025 blog post and Gemini Apps Help on the
   transition; rollout from 4 September 2026) —
   <https://www.layer3labs.io/comparisons/gemini-vs-google-assistant>
3. Google for Developers, "Conversational Actions sunset overview"
   (sunset 13 June 2023) —
   <https://developers.google.com/assistant/ca-sunset>
4. Apple, "Our longstanding privacy commitment with Siri"
   (8 January 2025) —
   <https://www.apple.com/newsroom/2025/01/our-longstanding-privacy-commitment-with-siri/>
5. Apple Legal, "Siri, Dictation & Privacy" —
   <https://www.apple.com/legal/privacy/data/en/ask-siri-dictation/>
6. Amazon, "Alexa, Echo Devices, and Your Privacy" —
   <https://www.amazon.in/gp/help/customer/display.html?nodeId=GVP69FUJ48X9DK8V>
7. Wikipedia, "Mycroft (software)" (Mycroft AI ceased development
   early 2023; OVOS continues) —
   <https://en.wikipedia.org/wiki/Mycroft_(software)>
8. OpenVoiceOS, `ovos-core` README (fully modular; Mycroft skills
   work; Apache-2.0) —
   <https://github.com/OpenVoiceOS/ovos-core/tree/V0.0.8a97>
9. Home Assistant, "Set up a fully local voice assistant" —
   <https://rc.home-assistant.io/voice_control/voice_remote_local_assistant>
10. Home Assistant, "Assist — Talk to your smart home" —
    <https://rc.home-assistant.io/voice_control>
11. Home Assistant, "Voice Preview Edition" ($69 / €59 MSRP; fully
    local option) — <https://www.home-Assistant.io/voice-pe>
12. AI for Regulars, "ChatGPT Voice Mode" (secondary — quotes OpenAI
    Help Center: Live limits by plan, Advanced/Standard retirement
    11 December 2026) —
    <https://aiforregulars.com/guides/chatgpt-voice-mode>
13. LMSpedia, "ChatGPT Advanced Voice Retirement: Dec 11 Checklist"
    (secondary — quotes OpenAI Help Center) —
    <https://lmspedia.org/chatgpt-advanced-voice-retirement/>

**Review note:** competitor pages change. The transition dates
(Assistant → Gemini, ChatGPT voice retirement) are the most
time-sensitive claims here; re-check sources 2, 12 and 13 before
quoting them after December 2026. If a source has moved or changed,
this document must be updated — not silently left stale.
