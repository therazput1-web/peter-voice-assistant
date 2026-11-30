# Peter v3.6.0 — Study: How to Make Peter the World's Best Voice Assistant

**Date:** 30 Nov 2026 (overnight mission, Phase 1 — Study)
**Author:** Research agent (no code written, no repo files changed except this one)
**Scope:** Peter v3.5.0 as it exists today → a prioritised, buildable roadmap for v3.6.0 and beyond.

## How this study was done — and what is honest vs inferred

- **Ground truth (verified by reading the repo):** `CHANGELOG.md` (full, esp. 3.5.0), `README.md`,
  `android/README.md`, `android-app/README.md`, `peter/llm.py`, `peter/secondbrain.py`,
  `peter/dashboard.py`, plus skims of `peter/assistant.py`, `peter/speech.py`, `peter/hotword.py`,
  `peter/offline.py`, `peter/voiceprint.py`, `peter/sync.py`, `peter/conversation.py`,
  `android/peter_android.py` (structure), `android-app/.../MainActivity.kt`,
  `PeterClient.kt`, `requirements.txt`, `main.py`. Line counts and test counts below come from
  those files. Anything marked **(repo)** is read from the repo.
- **Web research (verified by opening/searching):** targeted `browser.search` queries across all
  eight assigned areas; two pages opened in full and quoted from:
  openWakeWord's GitHub README and Google's ML Kit Text Recognition v2 docs. Everything else is
  sourced from search-result text — the snippets were read, the underlying pages were **not**
  opened in full. Where a claim rests only on a search snippet (especially vendor/community
  benchmarks and prices), it is flagged **(snippet only)** or **(unverified)**. No spec, price or
  capability in this document was invented; where a source could not be read, that is stated.
- **Inference is labelled as such.** Benchmark numbers from other people's phones are *not*
  Peter's numbers — they are ranges to test against on Alex's actual phone.

---

## 1. Ground truth: what Peter is today (v3.5.0, 30 Nov 2026)

### 1.1 The product in one paragraph

Peter is a personal voice assistant for one user, Alex Sharma (BCA student, Example City International
University, from Bihar), in three forms that share one brain: a **Windows laptop** Python app
(`main.py` + `peter/` package, ~7,500 lines), a **Termux phone** script
(`android/peter_android.py`, 9,820 lines, self-contained), and a **native Kotlin APK v1**
(`android-app/`, `com.peter.voiceassistant`) that is only a face — it talks to Peter over
`POST /command` on `http://127.0.0.1:8765`. 516 tests pass + 3 skipped (repo). Private repo
`therazput1-web/peter-voice-assistant`. Everything is local-first by design: memory, notes,
expenses, habits, deadlines, voiceprint and keys live in local-only files; nothing is
auto-uploaded. Sync is a file the user moves himself.

### 1.2 The pipeline as it actually runs (repo)

**Laptop:** mic → Google SpeechRecognition (`en-IN`, `hi-IN` fallback) or Vosk offline →
webrtcvad segmenting → `Assistant.handle()` → skill registry / taught memory / DuckDuckGo /
on-device LLM / Gemini (opt-in, last) → pyttsx3 / Piper / espeak / gTTS (background thread).

**Phone (Termux):** `termux-microphone-record` → Google recognition (needs internet) or Vosk →
same routing (duplicated logic in the single phone script) → `termux-tts-speak` (background
thread) with espeak-ng / gTTS fallbacks.

**APK v1:** tap mic → Android `SpeechRecognizer` (cloud unless an on-device pack is installed)
→ `POST /command` → reply shown in chat + Android TTS. No wake word, no background listening,
no notifications, no offline STT. Peter must be running with `--dashboard` or the app says
"Not connected". Connection status is polled every 10 s.

### 1.3 What already works well (do not break these)

- **Routing order is principled:** deterministic skills first → taught memory → DuckDuckGo →
  on-device LLM → Gemini (opt-in, last). Local is always preferred over cloud. Keep this.
- **Honesty is a feature:** missing models/keys are reported, never faked; every version's
  CHANGELOG lists honest limits. This is rare and is Peter's strongest differentiator.
- **Three languages:** English + Hindi + Bhojpuri (Roman) reply parity is test-enforced
  (`test_strings.py`). Hindi TTS via Piper `hi_IN-pratham-medium` is validated in-VM.
- **Safety defaults are right:** UPI PIN never touched; SOS deliberately not PIN-gated; SMS
  bodies never logged; PIN is the real protection and the voice check fails closed.
- **Second brain is real:** SQLite FTS5 (BM25) over `~/peter-files/` + notes + taught memory +
  quiz banks, 600-char chunks, `my_info_private.json` never indexed. Extractive fallback works
  without any model.
- **Test culture:** 516 tests, fake-backend injection (`llama_cls`, fake Vosk, mocked HTTP)
  makes most logic VM-testable. This is what makes Bucket A possible.

### 1.4 The v3.5.0 gaps, restated precisely (repo)

| # | Gap | Exact state (repo) |
|---|---|---|
| G1 | Real LLM inference unverified | `llama-cpp-python` has no prebuilt wheel in this VM; source build could not complete. No real answer has ever been produced by Peter's LLM path anywhere. Termux compile unproven. |
| G2 | APK never run on a real phone | Built with the plain-tools pipeline (`aapt2`+`kotlinc`+`d8`+`zipalign`+`apksigner`), verified only by `aapt2 dump badging` / `apksigner verify`. Never installed, never launched. |
| G3 | Hotword model is TTS-trained | Trained on synthetic gTTS/Piper voices. Held-out TTS: TPR 1.00, FAR 0.08 @ 0.7. **"peter pan" scores 0.99** — it will wake Peter. Real-voice accuracy unvalidated. Retrain path exists (`scripts/train_hotword.py` + phone recording script) but unused. |
| G4 | Voice check is experimental | WeSpeaker `voxceleb_resnet34_LM`, threshold 0.70. Same-voice synthetic clips 0.948; *different-locale* synthetic voices scored up to 0.824 — the margin is small. Real-voice accuracy unvalidated. PIN remains the real protection. |
| G5 | Gmail login unverified | IMAP + app password, headers only, tested with fake IMAP only. Live login never attempted. |
| G6 | Train status needs a key | All free no-key sources tested live 30 Nov 2026 and all fail (etrain.info 404, confirmtkt 404, railwayapi no-key unreachable, ixigo 403). RailwayAPI key required. |
| G7 | Bhojpuri has no native TTS voice | Roman Bhojpuri read by the Hindi voice. Intelligible, not native. |
| G8 | No background listening / notifications in the APK | v1 is tap-to-talk only, foreground only. No wake word, no foreground service, no AlarmManager, no notifications. |
| G9 | No laptop–phone second-brain sync | Sync moves memory/reminders/expenses/deadlines/habits/alarms by a hand-carried file. The second-brain index (`~/.peter/secondbrain.db`) and `~/peter-files/` are **not** synced. |
| G10 | Reminders/alarms die with the process | All reminders, alarms, nudges and Pomodoros fire only while Peter is running, on both devices. Nothing survives a restart except via Termux:Boot (which restarts listening, not the timers). |
| G11 | LLM is single-turn and skill-gated | `LocalLLM.ask()` takes one prompt, no conversation history, no retrieved notes (second brain is a *separate* skill, only reached by saying "mere notes me…"). And the LLM is only reached for inputs `is_question()` returns true for — a non-question unmatched command never reaches it. |
| G12 | No streaming, no barge-in | LLM answers are generated whole (`max_tokens=256`) then spoken whole. TTS is sentence-chunked with a stop flag (partial barge-in), but the mic is not monitored while speaking. |
| G13 | No latency instrumentation | No per-stage timing anywhere (STT → route → LLM → TTS). Nobody knows where Peter's seconds go. |
| G14 | Dashboard has no authentication | `POST /command` on 127.0.0.1 accepts any local caller with no token. On Android, localhost is per-device — *any app on the phone* can reach it. |
| G15 | Quiz matcher quirk | Loose matcher accepts a single letter appearing inside the correct answer text (e.g. "b" matches "database…"). Documented in tests, not fixed. |
| G16 | Phone script is a 9,820-line monolith | `peter_android.py` duplicates laptop logic by hand. Every laptop improvement must be re-implemented on the phone (and vice versa). This is the biggest structural drag on velocity. |

### 1.5 The phone Peter must run on (verified via search)

Samsung **Galaxy A15 5G**: MediaTek Dimensity 6100+ (2× Cortex-A76 @ 2.2 GHz + 6× Cortex-A55
@ 2.0 GHz), Mali-G57 MC2 GPU, **6 or 8 GB RAM** (variant-dependent — Alex's exact variant is
unconfirmed; assume 6 GB for budgets), 128/256 GB storage, 5,000 mAh battery, Android 14
(One UI; Android 15 update reported May 2025).
Sources: 91mobiles, Croma, Smartprix spec pages (search results).

**What this means:** this is a *budget mid-range* phone, not a flagship. Any on-device AI plan
must fit in ~2 GB free RAM while answering, on two fast cores, with a 5,000 mAh battery. It
is **not** on any Gemini Nano / AICore device list (see §2.2) — do not plan on OS-provided AI.

---

## 2. Research findings

### 2.1 What makes world-class voice assistants great

**The pipeline is the product.** Every serious assistant is the same five stages: wake-word
detect → speech recognition → understanding → fulfilment → speech synthesis — and the whole
loop "typically completes in under a second on a good connection" for simple commands
(search result: blog.vizovex.com). When it feels slow, "the bottleneck is almost always
network latency or a third-party service" — not recognition. **Implication for Peter:** the
biggest latency wins are *removing network round trips* (offline STT, on-device LLM) and
*starting to speak early* (streaming TTS), not a smarter model.

**Latency targets (published guidance, snippet only):** intent recognition >85% good / >95%
excellent; response time <2 s good / <1 s excellent; error recovery 60%+ good / >85%
excellent (dev.to comparison). Treat these as Peter's scoreboard (see §4).

**The LLM era changed three things and left the rest alone** (UX encyclopedia, ux.detroit3d.com):
1. Rigid intent grammars → free-form understanding; users can phrase anything, interrupt
   (barge-in is now table stakes), and steer mid-answer.
2. Streaming TTS masks model latency — acknowledge fast, then continue.
3. What did *not* change: working memory. Spoken answers must stay short; LLM verbosity is
   "the new over-long prompt". Push detail to a screen when one exists (Peter's APK chat list
   and dashboard are exactly that screen — use them).
4. Higher stakes: models hallucinate confidently, so **confirmation-by-stakes matters more** —
   explicit confirmation with a readback before any consequential act (money, messages,
   purchases). Peter already does this for UPI >₹1000 and PIN gates; extend the pattern to
   every consequential action.

**Conversation design rules that apply directly to Peter:**
- At most ~3 options per spoken turn; put the most likely option *last* (recency effect).
- Error handling = rapid reprompt escalation: 1st failure brief hint, 2nd guidance/examples,
  3rd offer an alternative channel. Peter today says "I didn't understand" (+ "did you mean?"
  once) and stops. That is a one-step escalation where the best do three.
- Discoverability: the blank-slate problem — teach capabilities *in context*. Peter has
  "what can you do" but never volunteers it; the APK never shows it.

**What the big three actually do that Peter does not:**
- **Google (Gemini replacing Assistant, 2025–26):** free-form LLM conversation, multi-turn
  context carried across turns, on-device handling of common commands, Gemini Nano on
  flagships. Peter's LLM has no multi-turn memory at all (G11).
- **Siri (iOS 15+):** on-device speech recognition on A12+ chips; on-device processing as the
  privacy default. Peter's default STT still needs the internet (Google), offline is opt-in
  and model-download-gated.
- **Alexa / Alexa+ (Feb 2025):** agentic LLM skills, routines (multi-step automations),
  multi-room, 100,000+ skills ecosystem. Peter has routines only in the weakest sense
  ("good morning" reads a fixed list) and no multi-step automation at all.
- **All three:** always-on wake word with dedicated low-power detection, reminders/alarms
  that survive reboots, proactive suggestions, and deep OS integration. Peter has none of
  these on the phone outside Termux (G8, G10).

**Open-source state of the art (2026):** Mycroft AI is dead — repo archived 8 Sep 2024,
company stopped development early 2023. The living continuation is **OpenVoiceOS** (Apache-2.0,
small community) and **Neon AI**. The most active open project is **Home Assistant Assist**:
fully local pipeline — openWakeWord → Whisper (or Speech-to-Phrase, <1 s on Pi 4 for
command-only STT) → Ollama/llama.cpp LLM → Piper TTS — over the Wyoming protocol, with
streaming TTS cutting response time ~9.5× (5.3 s → 0.56 s) in Voice Chapter 10 (June 2025).
Piper itself was **archived 6 Oct 2025** (read-only; development continues under OHF-Voice) —
Peter's Piper dependency still works but is now unmaintained upstream; watch for a successor
or a sherpa-onnx TTS path. Home Assistant 2026.8 added first-party llama.cpp and LiteLLM
conversation integrations. **The lesson:** the winning open architecture is *modular
pipeline + local LLM + streaming TTS*, which is exactly Peter's shape — Peter is architecturally
close to the state of the art and behind mainly on *always-on behaviour, streaming, and
verification*, not on concept.
Sources: pleeply.vercel.app comparison; getjarvis.eu Mycroft-alternative page;
insiderllm.com HA guide; kunalganglani.com Ollama voice guide; privacysmarthome.com HA 2026.8.

### 2.2 On-device LLM on Android + laptop

**The good news: Peter's model choice was right.** Qwen2.5-1.5B-Instruct is consistently the
strongest sub-2B model in independent comparisons: FP32 MMLU 54.65 vs Llama 3.2 1B's 46.06
(Qualcomm AIMET recipe page); in a RAG-style evaluation, Qwen2.5-1.5B mean score 0.753 vs
Llama 3.2 1B 0.716 and Gemma 3 1B 0.746 (PMC table); Qwen2.5-1.5B scores ~63% GSM8K and
~30% HumanEval, and in a CPU tool-calling benchmark Qwen2.5-1.5B had 95.7% JSON parse rate
vs Llama 3.2 1B's 65.2% (AscentCore). **Keep Qwen2.5-1.5B as the default.** The one caveat:
Qwen2.5's 152k vocabulary costs embedding memory, but at 1.5B Q4_K_M (~1.0 GB) that is
affordable on this phone.

**Speed on a phone like Alex's (snippet-only benchmarks, other people's devices):**
- Snapdragon 7 Gen 3, Termux, CPU: Qwen2.5-1.5B Q4_K_M **~14.2 tok/s**; Llama 3.2 1B ~14.0.
  GPU (Turnip/Vulkan) was *slower* (~3.6 tok/s) — CPU fights GPU for the memory bus.
  (github.com/sanatani-hackers/llama.cpp-termux)
- Pixel 5 (older, 8 GB RAM), llama.cpp: Qwen2.5-1.5B **7.53 tok/s burst, 5.43 tok/s
  sustained** over a 2,048-token run, with a 28% thermal tax after ~2 minutes
  (rootmyandroid.com, measured 11 Nov 2026).
- Dimensity 8350 Ultra, CPU only: Qwen2.5-1.5B ~15 tok/s. Old low-end phone (2–4 GB):
  Qwen2.5-1.5B Q2_K/Q3_K ~4–7 tok/s (nkaushik.in).
- **Inference for the A15:** its Dimensity 6100+ (2× A76) is weaker than a Snapdragon 7 Gen 3
  and roughly comparable to a Pixel 5-class CPU. Expect **~4–8 tok/s sustained** on the A15 —
  *must be measured on the real phone* (Bucket B2). At 6 tok/s, a 60-token spoken reply takes
  10 s to generate. That is why **streaming + first-sentence TTS is not optional**: with
  streaming, the user hears the first sentence after ~2–3 s even if the full answer takes 10 s.
- The PyPI package `termux-llamacpp` claims prebuilt Android binaries and "38 tok/s" —
  **(unverified, treat marketing claims with suspicion;** the 38 tok/s figure is far above
  every independent measurement above and was not reproduced here). Do not base plans on it;
  test it as one candidate in B2, not as the plan.

**llama.cpp on Termux — the practical facts:** llama.cpp supports Android/aarch64; the
standard path is compiling from source in Termux (`cmake`, `clang`), which is slow but
documented by multiple independent guides. `llama-cpp-python` has no prebuilt wheel for
Android, so pip compiles it. **Alternative that avoids the compile entirely:** ship/use the
prebuilt `llama-cli` / `llama-server` binaries (llama.cpp releases publish Android builds)
and talk to them over localhost HTTP — Peter's `LocalLLM` would gain a second backend
("llama-server HTTP") alongside the Python binding. This is a design decision for the build
phase, not this study: either route is defensible; the HTTP route is easier to verify in the
VM (see A1) and easier to keep alive as a background process on the phone.

**MediaPipe LLM Inference API (the APK-native alternative):** Google's supported path for
in-app on-device LLM. Runs Gemma 2B/3 2B (INT4 ~1 GB) or Phi-3 mini, GPU delegate (OpenCL /
OpenGL ES 3.1) with CPU fallback, streaming token callbacks, LoRA support. On a 4 GB device,
INT4 is the only practical tier and context must be budgeted (Gemma-3 2B KV cache ≈ 104 KB
per token; 2,048 tokens ≈ 208 MB — threatening on a 4 GB device). Needs the model converted
to `.task`/`.bin` format, not raw GGUF. **Verdict:** the right choice if the APK grows its own
in-app brain (v2+), because it is a maintained Gradle dependency with streaming built in.
It is *not* a reason to abandon llama.cpp on the laptop/Termux side — the two can coexist
(APK uses MediaPipe for its own brain; Termux/Python keeps llama.cpp). Do not run both at
once on the phone: pick one brain per session or RAM will lose.
Sources: blog.michaelsam94.com; dev.to Gemma-3 MediaPipe walkthrough; mvpfactory.io.

**Gemini Nano / AICore is NOT an option for this phone.** AICore device lists (multiple
sources, Nov 2026) cover Pixel 8/9/10/11, Galaxy S24/S25/S26, OnePlus 13/15, Xiaomi 15 and
other 2025–26 flagships. The Galaxy A15 is absent from every list, and one source states
flatly "Samsung Galaxy, OnePlus, Xiaomi… are not supported" for the older AICore path while
newer lists add only flagships. **Do not plan on Gemini Nano.** Also note AICore inference is
foreground-only (`BACKGROUND_USE_BLOCKED`) — even on supported phones it could not power a
background assistant.

**Ollama on Android:** Ollama is a server, not an Android app; on a phone it would run inside
Termux the same way llama.cpp does, with more overhead. No advantage over llama.cpp for
Peter. Keep Ollama as a *laptop* convenience only, if ever.

**How to make Peter's LLM faster and smarter (ranked by evidence):**
1. **Streaming generation + speak-first-sentence** — biggest perceived-latency win; HA's
   streaming TTS cut perceived response ~9.5×.
2. **Prompt discipline:** Peter's current system prompt is good (brief, 2–3 sentences,
   same-language, never invent facts). Keep it; add (a) conversation history (last ~6 turns,
   already stored in `ConversationContext` but never passed to the LLM), (b) retrieved
   second-brain notes as grounding, (c) the date/time and Alex's profile facts. Cap
   `max_tokens` lower for voice (120–150, not 256) — shorter answers are faster *and* better
   voice UX.
3. **Function/tool calling:** Qwen2.5-Instruct natively supports tool calling (ChatML tool
   format) and scored 95.7% JSON parse in the cited benchmark — but that was on a server CPU
   with a clean schema, not on a phone. Small models are good at *deciding whether* to call a
   tool and bad at complex schemas. Design: 3–5 tools max, tiny schemas, JSON-only output,
   strict allowlist, and **never let the LLM directly execute a consequential action** — it
   returns a proposed action; Peter's existing code (with PIN/confirmation) executes it.
   Newer options to *evaluate* (not adopt blindly): Qwen3-1.7B (reported ≈ Qwen2.5-3B quality
   at half the size; Qwen3-0.6B tied first at 0.880 agent score in one CPU tool-calling study
   with <3.7 s latency — snippet only, single-study claim) and FunctionGemma 270M (fastest in
   that study, 476 ms — a specialist function-calling model, not a chat model). **Do not
   switch models on benchmark headlines; A/B them in the VM (A1/A2).**
4. **Quantisation:** Q4_K_M is the right default (best quality/size at 1.5B). Q3_K_M or Q2_K
   would be faster on a weak phone but measurably dumber; only consider for the 6 GB variant
   if 1.5B Q4 proves too slow on-device. Q5_K_M is slower for little gain in voice use.
5. **Context:** `n_ctx=2048` is fine for voice; do not raise it on the phone (KV cache costs
   RAM). Keep prompt + history + notes inside ~1,200 tokens so generation stays short.
6. **Threads:** `n_threads = cpu_count` is currently used; on the A15 that includes 6 slow
   A55 cores. Test `n_threads=2` (fast cores only) vs 4 vs 8 on the real phone — more threads
   on little cores can *hurt* llama.cpp on big.LITTLE.
7. **Keep the model loaded between questions** (it already is, once loaded) and **do not
   unload on battery saver** — reloading costs seconds and RAM churn; instead, cap tokens.

### 2.3 Offline STT on Android — can the APK understand speech fully offline?

**Yes, with a size/accuracy trade-off. The honest table (from search results):**

| Engine / model | Size | Hindi accuracy (WER %, lower better) | Notes |
|---|---|---|---|
| Vosk small Hindi (+Indian English) | ~40 MB per language; 139 MB combined in one benchmark | Monsoon Hindi 35.75; FLEURS Hindi 18.07 | Streaming, real-time on CPU, Apache-2.0. Peter already uses this (Termux). Weak on noisy audio and rare words. |
| Whisper.cpp tiny / base | tiny ~74 MB, base ~141 MB | Whisper-small: Monsoon Hindi 128.25 (bad — note: that row is the *multilingual* small model on a Hindi set, not the fine-tuned one); whisper-tiny-hinglish-v2: 70.60 Monsoon | More accurate on noise, but **not natively streaming** (chunked/pseudo-streaming); base is the realistic phone ceiling. |
| **Shruti** (Udgam Labs, Oct 2026) | **29.5 MB** (4-bit), 55M params | **Monsoon Hindi 20.46; FLEURS 19.92; Hinglish (MUCS) 35.21** — best Hinglish in its table, 0 invented words on 100 silent clips | Hindi/English/Hinglish in one model; ~1 s/sentence on a 2021 Galaxy F62, 80 MB memory; Cactus engine, Android supported. **New and notable — verify before adopting.** |
| sherpa-onnx Zipformer (streaming) | English small 46 MB; multilingual 8-language 341 MB; Nemotron 3.5 (28 langs incl. Hindi) 684 MB | Not quoted here for Hindi | True streaming (<100 ms first word), ONNX Runtime, Android AAR available, Apache-2.0. **No Hindi-only Zipformer size was verified in this study** — check the model zoo before choosing. |
| Android `SpeechRecognizer` + `EXTRA_PREFER_OFFLINE` | 0 (system) | Varies by device/pack | Patchy before Android 13; it is a Google system component whose "truly local?" answer cannot be proven — one project dropped it for exactly that reason. Not Peter's privacy story. |

Sources: huggingface.co/udgamlabs/Shruti (model card + benchmark table); crawpress.com
on-device STT comparison; projectech.in offline multilingual guide; urjalabs.in NativeLM
Whisper write-up; wmkeyboard.pages.dev Sherpa model table.

**Recommendation:** keep Vosk as the Termux offline path (it works, it is small, it is already
integrated). For the **APK**, the right target is a streaming engine — sherpa-onnx Zipformer
or Shruti via its Cactus engine — because the APK needs *streaming* partial results to feel
fast, and Vosk's Android story is a JNI integration with no official AAR. **Do not promise
offline STT in the APK until one of these is integrated and measured on the A15.** A cheap
interim step that is real: in the APK, set `EXTRA_PREFER_OFFLINE` and report honestly when
recognition fell back to the cloud — but do not call that "offline mode".

**Hindi reality check:** Peter's user speaks Hinglish (Roman Hindi + English mixed). The
benchmark table shows Hinglish is the *hardest* case for every model (Shruti 35.21 WER on
MUCS Hinglish is the best in its table; Vosk 61.14; Whisper variants 43–88). Peter's current
trick — recognise in `hi-IN` then `en-IN`, map Devanagari back to Roman Hindi — is a
reasonable workaround, but expect mishearing of mixed sentences to remain Peter's #1
accuracy problem. The fix is not a bigger model; it is (a) a Hinglish-first model (Shruti is
the first credible small one), and (b) error recovery that assumes mishearing ("did you
mean?" + reprompt escalation), which is Bucket A work.

### 2.4 In-app wake word — can the APK listen for "Hey Peter" itself?

**Yes — via ONNX Runtime, not via the openWakeWord Python library.** Verified by opening
the openWakeWord repo: it is **Python-only** (pip install, `onnxruntime`/`tflite-runtime`),
models are ONNX, audio is 16 kHz 16-bit PCM in **80 ms frames**, scores 0–1. There is no
official Android SDK. The architecture is three files: `melspectrogram.onnx` (~150 KB) +
`embedding_model.onnx` (~1.5 MB, shared Google speech-embedding backbone) + one small
classifier per wake word (`hey-peter.onnx`, ~50 KB). Community Android projects do exactly
this: load the three ONNX files with ONNX Runtime Android, feed mic PCM, threshold the
score — one project measured ~18 ms inference per 80 ms frame, 5–7% steady CPU, ~32 MB
memory on a budget MediaTek phone (react-native-openwakeword README, snippet only). That is
affordable on the A15. **Peter's existing `hey-peter.onnx` classifier is directly reusable
in the APK** — the training investment carries over.

**The alternative — Picovoice Porcupine:** commercial-grade, tiny footprint, first-class
Android SDK, custom `.ppn` keywords generated in seconds in their console. But: it needs an
AccessKey at runtime, and sources conflict on the free tier — one comparison says "free,
unlimited recognition, up to 3 devices", while a 2026 project ADR says free-tier access is
"no longer self-serve" and now requires an enterprise-trial request through sales. **(Conflict
unresolved — verify on console.picovoice.ai before choosing.)** Porcupine is the fallback if
the ONNX Runtime path proves too heavy; it is not the default, because it adds an account,
a key, and a vendor dependency to a privacy-first assistant.

**What "good" looks like (openWakeWord's own targets, verified from its README):**
false-reject <5%, false-accept <0.5/hour, threshold tuned per deployment (default 0.5 for
their models; Peter uses 0.7). Peter's shipped model is *nowhere near* proven against that
bar on real voice — it was validated on TTS voices only, with a known "peter pan" false
trigger at 0.99. **The single most important wake-word work is not code — it is data:**
10 real-voice samples from Alex + negative samples ("peter pan", "peter parker", "Peter,
can you…", TV audio) and a measured TPR/FAR on held-out real clips. The training scripts
already exist; the data does not.

**Battery reality:** always-on listening needs a foreground service with a persistent
notification (Android 8+), and even an efficient detector costs battery. Home Assistant's
satellites solve this with a dedicated $59 puck; a phone solves it by *not* listening 24/7.
Design decision: wake word in the APK should be **opt-in, with a visible indicator, and
auto-off on low battery** — Peter's battery-saver already turns the wake word off; extend
that to the APK.

### 2.5 On-device vision / camera

**What is practical on the A15 today (verified):**
- **ML Kit Text Recognition v2 (opened and read):** on-device, supports **Devanagari**,
  Latin, Chinese, Japanese, Korean; returns blocks/lines/elements with bounding boxes and
  confidence; real-time capable. This is a strict upgrade over Peter's Tesseract path on the
  phone (which needs a Termux install and only reads the latest photo). ML Kit's recognisers
  are per-script; the practical pattern (from a 2026 offline-scanner write-up) is to run
  Latin + Devanagari and keep the fuller result.
- **ML Kit Document Scanner:** camera UI + edge detection + crop/perspective fix in one
  intent — but it is delivered through Play Services and needs a first-run module download.
  Warm it during onboarding or it silently degrades.
- **ML Kit Image Labeling / Object Detection:** on-device, labels what is in a photo
  ("dog, chair, whiteboard"). This is *labelling*, not *understanding* — "a whiteboard with
  writing" is not "the DBMS assignment due Friday". Do not oversell it.
- **ML Kit GenAI Image Description (Gemini Nano):** not on the A15 (see §2.2). Ignore.
- **On-device VLM (seeing + understanding):** models like Gemma 3n, SmolVLM or Moondream
  exist and run on phones, but a 2B+ vision model + KV cache on a 6 GB budget phone alongside
  an LLM is not realistic for Peter v3.6. The honest interim: **OCR (ML Kit/Tesseract) +
  LLM summarisation** — "read the board, then tell me what it says and what it means" — which
  is fully buildable from parts Peter already has. True scene description ("describe what is
  in front of me") is a **watch item**: revisit when a <1 GB on-device VLM is proven on
  Dimensity-class hardware, or via opt-in cloud Gemini (keys bucket).
- **Laptop:** Tesseract is already validated in-VM (reads a generated image exactly). The
  laptop gap is *camera* access — Peter has no "look at my screen / camera" path at all.
  A cheap, high-value laptop step: screenshot → OCR → answer ("what is on my screen?") using
  the existing screenshot + OCR skills. No new model needed.

### 2.6 Routine learning, proactive behaviour, money autopilot, safety net

**Routine learning — what is practical and private:** Peter already logs every command to
`history.json` and already has timetable + deadlines + nudges. The missing piece is *learning*:
count, per hour-of-day and day-of-week, which commands Alex actually runs, and proactively
offer the top ones ("You usually check the weather at 7 am — shall I read it?"). This is
counting, not ML; it runs on-device in minutes, needs no model, and is fully VM-testable on
synthetic history (Bucket A9). The privacy rule: patterns stay in a local file, the user can
see them ("what have you learned about my routine?") and delete them ("forget my routine").
Never learn from SMS bodies, message content, or anything the user did not ask Peter to do.
**What the best do that Peter should copy:** Alexa Routines (user-defined multi-step
automations) — Peter should add *user-defined routines* ("when I say 'good night', do X, Y,
Z") before it adds *inferred* routines. Defined routines are predictable and testable;
inferred ones surprise people.

**Proactive behaviour — the platform constraint that decides everything:** on Android, work
that must happen when the app is not open needs **AlarmManager** (exact wall-clock timing,
`setExactAndAllowWhileIdle`, needs `SCHEDULE_EXACT_ALARM` on Android 12+, user-revocable)
or **WorkManager** (durable, survives reboot, but *not* exact — deferred to maintenance
windows under Doze) or a **foreground service** (persistent notification, survives while
running, needs a declared type on Android 14+). There is no way around this from Termux:
Android kills background Termux, which is why Peter's reminders die when Termux closes
(G10). **Conclusion: all reliable proactive behaviour on the phone must live in the APK,
not in Termux.** Termux Peter stays the *interactive* brain; the APK owns time.

**Money autopilot — bank-SMS expense parsing:** this is a *proven, mainstream* pattern in
India, not an experiment. Ind Pocket (50+ Indian banks), Khata, Expensio (20+ banks/UPI apps)
and Expense Keeper all do the same thing: read bank/UPI SMS on-device, regex out amount +
merchant + account + date, categorise, and (in the good ones) **ask the user to review and
approve before saving**. None of them asks for a bank password or net-banking login; all keep
data on-device. Peter already has the hard parts: `termux-sms-inbox` access, an expenses store
(`expenses.json`), and a review-before-save ethos. The build is a pure-regex parser over
known Indian bank SMS formats (sender IDs like `HDFCBK`, `SBIBNK`, `ICICIB`; patterns like
"Rs.500 debited", "UPI/…/…"), with three hard rules: (1) **only** financial sender IDs —
never personal chats, never OTPs; (2) every parsed transaction waits for approval before it
enters `expenses.json`; (3) full SMS text is never logged, never sent to any LLM, never
leaves the device. **What Peter must never do:** auto-pay, auto-transfer, read OTPs aloud or
act on them, or send financial data to Gemini/cloud. A UPI autopay feature is explicitly
out of scope — no app can submit a UPI PIN, and Peter must never ask for one.

**Safety net — what is practical on Android:**
- **Live location sharing:** an extension of the existing SOS — periodic location SMS (or a
  maps link) to the saved emergency contact while travelling, started and stopped by voice,
  with a visible notification. Needs foreground location permission; background ("all the
  time") location is a restricted Play permission needing written justification + manual
  review — since Peter is sideloaded, not Play-distributed, this is a *policy* note for later,
  not a blocker now. But the *design* must still be opt-in per trip, never always-on.
- **Fall detection:** technically feasible with accelerometer + gyroscope in a foreground
  service (community implementations use free-fall <~2 m/s² followed by an impact spike of
  ~35–65 G, then a stillness check and a countdown the user can cancel — **community
  numbers, unverified**). It is a *safety-critical* feature: false negatives are dangerous
  and false positives are frightening. **Do not ship it as "fall detection" until it has
  been tested on real falls (simulated, by Alex, with a countdown he can cancel) and the
  failure modes are documented.** A safer v1: a *manual* "I fell / help" voice trigger + the
  existing SOS, and a *check-in* timer ("if I don't check in by 9 pm, text Mom").
- **Low-battery alerts:** Peter already suggests battery saver below 20%. The APK should add
  a notification at 20% and 10% ("Peter will stop listening below 10% unless charging") and
  an optional "text Mom when my battery is low" — small, real, safe.

### 2.7 Security / privacy best practices

The field has converged on five rules, and Peter already follows four of them — the study's
job is to name the fifth and close it:
1. **Local-first by default.** On-device processing for wake word, STT, intent and memory;
   cloud only when the user opts in and only for that request. (Peter: yes, except default STT
   is Google cloud — the offline path exists but is opt-in. Consider making the *first-run*
   question explicit: "Should Peter work offline when possible? It needs a 40 MB download.")
2. **Data minimisation + purpose limitation.** Collect only what the feature needs; use it
   only for that feature. (Peter: yes — headers-only Gmail, no SMS bodies in logs, no
   screen contents sent anywhere.)
3. **No audio retention.** Never store raw voice; never send samples for "improvement"
   without opt-in. (Peter: yes — no audio is stored except hotword/voiceprint *enrolment
   samples the user explicitly records, and even those should be deleted after enrolment.
   **Check:** are enrolment WAVs deleted after the embedding is computed? If not, add that.)
4. **Fail closed + confirm by stakes.** Sensitive actions need PIN/confirmation; a missing
   model means *refuse*, never auto-allow. (Peter: yes — voiceprint fails closed, SOS is the
   deliberate exception.)
5. **Authenticate local interfaces.** ← **Peter's gap (G14).** A localhost HTTP endpoint with
   no auth is reachable by any app on the device. Add a per-install secret token (generated
   once, stored in a local-only file, sent as a header by the APK) and reject unauthenticated
   calls. Also add a request-size cap (already exists: 64 KB body / 1,000 chars) and rate
   limiting (a handful of requests per second is plenty for a voice assistant; anything more
   is abuse).
- **Secrets hygiene (already good, keep enforcing):** keys/tokens/app-passwords in local-only
  files, never in the repo, never logged; `.gitignore` audit as a test (A14). On the APK side,
  graduate to EncryptedSharedPreferences / Android Keystore for tokens instead of plain files
  when the APK stores its own secrets.
- **Permissions discipline:** grant incrementally, per feature, with a plain-language reason
  at the moment of use — never all permissions at install. Peter's READMEs already document
  this; the APK must implement it (runtime permission requests, not install-time).
- **Transparency:** Peter should be able to answer "what data do you keep about me?" and
  "delete everything you know about me" — the second is a *deletion* feature, not just a
  privacy policy. Both are cheap to build (a local inventory + a wipe command) and are
  exactly what a "world's best" *personal* assistant should offer. (Note: "delete everything"
  must ask for confirmation twice and must never delete the repo code itself.)
- **Voice-spoofing honesty:** a voiceprint is *not* a password. Peter already says this. Keep
  saying it, and never let marketing copy ("voice lock") imply otherwise.

### 2.8 The v3.5.0 gaps — what the research changes about them

- **G1 (LLM unverified):** the research gives a *cheaper* verification path than the one
  assumed in v3.5.0. Instead of fighting `llama-cpp-python`'s source build in the VM, use a
  **prebuilt llama.cpp release binary** (`llama-cli`) for Linux x86_64 + the Qwen2.5-1.5B
  GGUF (~1 GB download) and run real prompts in the VM. That verifies the *model + prompts*,
  even though it does not verify the *Python binding*. The Python binding is then verified
  on the laptop/phone (B2), not in the VM. See A1.
- **G2 (APK untested):** nothing in the research changes this — it is a phone task (B1).
  But the research adds a *pre-phone* step: an automated APK smoke suite in the VM
  (manifest/permissions/activities lint + `aapt2 dump badging` + dex class listing) so the
  phone test starts from a known-good artefact.
- **G3 (hotword):** the research confirms the fix is *data, not architecture*. The ONNX
  three-file design is sound and APK-reusable. Priority: record real samples (B3); in the VM,
  build the *negative-mining harness* (A12) so the retrain is measurable the day the samples
  arrive.
- **G4 (voiceprint):** no research changes the conclusion — the margin on synthetic voices is
  small and real-voice validation is the only way to know. Keep PIN as the real protection;
  consider *raising* the threshold after real-voice measurement, and consider a
  challenge-response ("say: 'my voice is my password'") as a liveness check — but note that
  a recorded phrase defeats a fixed challenge, so do not oversell it.
- **G7 (Bhojpuri voice):** the research found a real lead and a real dead end. **Lead:**
  Svara-TTS v1 (kenpath) is a 3B Orpheus-based TTS model with explicit **Bhojpuri male and
  female voices** among 38 voices / 19 Indian languages — but the published port is **MLX
  (Apple Silicon) only**, ~3.5 GB at 8-bit, and there is no verified Android/ONNX path.
  **Dead end (for now):** no small on-device Bhojpuri TTS (Piper has no Bhojpuri voice;
  sherpa-onnx TTS voices are Piper/VITS-based). Cloud Bhojpuri voices exist (Murf, Crisp,
  assorted TTS sites) but they are paid/API-key services. **Verdict: Bhojpuri native voice
  stays in Bucket C** — do not burn v3.6 on it. The cheap interim win is *better Roman
  Bhojpuri phrasing* (the Hindi voice reads what it is given; natural Bhojpuri words read
  better than transliterated Hindi) — a strings-file improvement, Bucket A.
- **G8/G10 (background):** the research settles the architecture question — **the APK must
  own time**. Termux cannot be fixed into reliability. This is the single biggest strategic
  decision of v3.6: APK v2 is a *foreground-service app with AlarmManager*, not a prettier
  chat window.
- **G9 (sync):** the research adds a concrete option to evaluate — a **local-Wi-Fi sync**
  (laptop and phone on the same network, one HTTP POST of the encrypted sync file, no cloud)
  or **Syncthing** (a well-known local sync tool) — but both need Alex's explicit choice, so
  sync stays a Bucket C *decision*, with the file-move path kept as the safe default.
- **G16 (phone monolith):** the research does not solve this directly, but it sets the
  direction: the phone's future is the APK (Kotlin) + a *thin* Termux bridge, not a second
  10,000-line Python copy. Any new phone feature in v3.6 should be built in the APK first
  unless it genuinely needs Termux (e.g. llama.cpp, which the APK cannot easily host).

---

## 3. What "world's best" means — measurable targets

Vague ambition is not a roadmap. These are the numbers v3.6 should be judged against.
Every one is measurable with the harnesses in Bucket A or the phone checklist in Bucket B.

| Dimension | World-class bar (from §2.1) | Peter today (repo/measured) | v3.6 target |
|---|---|---|---|
| Simple-command latency (voice → first spoken word) | <1 s excellent, <2 s good | Unmeasured (no instrumentation) | Measure it (A6); <2 s for local skills on laptop; <3 s on phone |
| LLM first-token / first spoken sentence | Streaming: first words in ~2–3 s | Unmeasured; whole-answer generation, then speak | Stream (A5); first sentence spoken ≤3 s on laptop |
| LLM full-answer time (60 tokens, phone) | — | Unmeasured; expect 8–15 s at 4–8 tok/s | Report honestly per device; never fake speed |
| Intent accuracy (top-1, scripted set) | >85% good, >95% excellent | Unmeasured | ≥90% on a 100-phrase Hindi/English/Hinglish set (A2) |
| Error recovery | 60%+ good, >85% excellent | One-step ("did you mean?") | Three-step escalation (A7) |
| Wake word (real voice) | False-reject <5%, false-accept <0.5/hour | TTS-only: TPR 1.00, FAR 0.08; "peter pan" 0.99 | Real-voice TPR/FAR measured (B3); "peter pan" rejected |
| Offline coverage | Core commands work with no internet | STT offline (Vosk, opt-in); skills needing web fail honestly | Core skills (time, timer, notes, expenses, quiz) work offline; APK offline STT integrated (B5/B6) |
| Reminders/alarms | Survive reboot, fire on time | Die with the process | APK AlarmManager: survive reboot (B6) |
| Privacy | Local-first, no audio retention, deletable | Strong, except dashboard unauthenticated (G14) | Token auth (A8); "what do you keep / delete everything" (A9) |
| Verification | Every claim measured | 516 tests, but 8 gaps unverified | Zero unverified claims in the v3.6 CHANGELOG |

---

## 4. Architecture recommendation for v3.6 and beyond

**Keep one brain, give the APK the clock.** The three-form structure stays, but
responsibilities shift:

- **Laptop (Python):** the full brain — LLM, second brain, skills, dashboard. This is where
  AI quality is built and measured (Bucket A). It is also the *reference implementation*:
  every skill is built and tested here first.
- **Termux (Python):** the interactive phone brain — same skills, same LLM path, but
  *explicitly* foreground-only. Stop pretending it can do background work. Its job is to be
  the LLM/STT engine the APK calls while the user is talking to it.
- **APK (Kotlin):** the phone's *face and clock*. v2 owns: wake word (ONNX Runtime),
  streaming STT (sherpa-onnx/Shruti — to be chosen in B), foreground service, AlarmManager
  reminders/alarms, notifications, bank-SMS parsing, ML Kit vision, and the chat UI. It calls
  Termux Peter over `POST /command` (now token-authenticated) for skills and LLM answers, and
  degrades gracefully to built-in intents when Termux is not running. **Do not** put a second
  LLM inside the APK while Termux's llama.cpp is unproven — one brain at a time.
- **Second brain:** becomes the *shared memory* — the retrieval layer the LLM always
  consults (A3), synced between devices by a file the user moves (until Alex chooses a
  sync transport).

**What not to build (explicit):** a smart-home ecosystem (no devices); a Play Store release
(policy review for SMS/location is a project of its own — revisit after v3.6); a cloud
backend or user accounts (contradicts the privacy story); an auto-pay/UPI autopilot
(impossible and unsafe); a "voice lock" that replaces the PIN (voiceprint is a layer, not a
lock); a bigger model on the phone (7B does not fit this phone — the 1.5B *is* the big model
here).

---

## 5. Prioritised roadmap

Ranking principle: **verify first, then build the thing that removes the most user-visible
pain per hour of work.** Verification items (A1, A6) come first because every later decision
(model choice, streaming, phone budgets) depends on their numbers.

### Bucket A — BUILD NOW (real, testable, verifiable in this Linux VM)

#### A1. Run the on-device LLM for real in the VM (closes G1 — the #1 gap)
- **What:** download a prebuilt llama.cpp release binary for Linux x86_64 (`llama-cli`,
  from github.com/ggml-org/llama.cpp releases) + the Qwen2.5-1.5B-Instruct Q4_K_M GGUF
  (~1.0 GB, URL already in `peter/llm.py`) into a scratch dir (NOT the repo). Run a fixed
  prompt set (English, Roman Hindi, Bhojpuri; factual, opinion, "about Alex", second-brain
  grounding) and record: time-to-first-token, tok/s, full-answer time, and the raw answers.
  Also run the same prompts against Qwen3-1.7B-Instruct Q4_K_M and Qwen2.5-0.5B for the A/B
  decision — do not switch models on benchmark headlines.
- **How to test:** a script `scripts/bench_llm.py` (new, VM-only) that takes a model path and
  a prompts file, shells out to `llama-cli`, and writes a timestamped JSON report
  (`docs/llm-bench-<date>.json`, not committed unless the build agent decides). Pass = real
  answers produced, timings recorded, and a written model recommendation (stay on Qwen2.5-1.5B
  vs move to Qwen3-1.7B) with reasons. If the 1 GB download or the binary fails in this VM,
  record the exact failure and fall back to the fake-backend harness (A2) — do not claim
  verification that did not happen. Also attempt `pip install llama-cpp-python` once and
  record the outcome; if it builds, run `peter/llm.py` end-to-end through it.
- **Why first:** every LLM decision downstream (streaming, function calling, phone budgets)
  depends on knowing what the model actually does.

#### A2. LLM answer-quality harness (scripted, repeatable)
- **What:** a fixed evaluation set (~60 prompts: 20 English, 20 Roman Hindi, 10 Bhojpuri,
  10 "about Alex" trap questions where the right answer is "I don't know" or a
  `knowledge.json` fact). Score each answer: correct / harmless-wrong / hallucination /
  invented-personal-fact (automatic fail). Run it against the fake backend in CI *and*
  against the real backend from A1.
- **How to test:** `tests/test_llm_quality.py` with the prompt set as data
  (`tests/data/llm_eval_prompts.json`); fake-backend run must pass in `pytest`; real-backend
  run is a script (`scripts/eval_llm.py`) that prints a score table. Pass = fake run green
  + real run scored and recorded, with the invented-fact count at zero.

#### A3. Wire the second brain + conversation history into the LLM (closes G11)
- **What:** in `Assistant._ask_llm` / `LocalLLM.ask`, before asking the model: (1) retrieve
  top-3 second-brain chunks for the question and prepend them as grounding ("Answer using
  ONLY these notes…", the prompt already exists in `secondbrain.answer` — reuse it); (2)
  prepend the last ~6 conversation turns (already stored in `ConversationContext`, never
  passed today). Make the LLM reachable for *non-question* unmatched input too when no skill
  matches and no "did you mean?" suggestion is confident — currently `is_question()` gates
  it. Keep the order: skills → memory → second brain → DuckDuckGo → LLM → Gemini.
- **How to test:** unit tests with the fake LLM asserting the built prompt contains the
  retrieved note text and the previous turn; a text-mode end-to-end test
  ("mere notes me DBMS kya hai" → grounded answer; follow-up "aur batao" → coherent
  continuation). Pass = `pytest tests/test_v36a.py` green; no new network calls.

#### A4. Structured function calling (small, allowlisted, guarded)
- **What:** give the LLM 3–5 tools with tiny JSON schemas (`get_weather`, `search_notes`,
  `add_reminder`, `get_expenses_today`, `answer_from_notes` — final list to be fixed by the
  build agent from the skill registry). The LLM returns *only* a JSON tool call; Peter's
  code validates it against the allowlist, executes it through the existing skill code, and
  **asks for confirmation before any consequential action**. The LLM never executes anything
  directly. Temperature 0.0–0.3 for tool calls (deterministic), separate from chat (0.7).
- **How to test:** fake-backend tests: valid call → executed; malformed JSON → falls back to
  chat; unknown tool → refused; consequential tool → confirmation asked, not executed.
  Real-backend check in the A1 harness (does Qwen2.5-1.5B emit valid JSON for these schemas?
  If not reliably, *do not ship it* — report the failure rate and keep the skill registry as
  the only router). Pass = fake tests green + real-backend JSON-validity rate recorded.

#### A5. Streaming generation + speak-the-first-sentence
- **What:** add a streaming path to `LocalLLM` (token callback / incremental generation via
  the llama.cpp binding's streaming support; for the HTTP `llama-server` route, its SSE
  stream). `Assistant` speaks the first complete sentence as soon as it arrives while
  generation continues, then speaks the rest. Cap voice answers at ~120–150 tokens.
  Fallback: if streaming is unavailable, current whole-answer behaviour.
- **How to test:** fake streaming backend (yields tokens with delays) asserting the first
  sentence is spoken before generation finishes (assert on call order/timing in the test
  double, not on wall-clock); text-mode end-to-end with a fake backend. Pass = tests green
  + a measured perceived-latency note in the study/CHANGELOG (fake-backend numbers labelled
  as such).

#### A6. Latency instrumentation + budgets
- **What:** a tiny timing module: record per-stage milliseconds (STT, routing, skill/LLM,
  TTS-start) for every command into `peter.log` (one line per command) and a
  `python main.py --benchmark` text-mode harness that runs a fixed command list and prints a
  timing table. Add the budgets from §3 as constants so regressions are visible.
- **How to test:** unit tests asserting timing records are written and the benchmark harness
  runs offline (all network skills stubbed); run it in the VM and record the baseline table
  in the v3.6 notes. Pass = harness runs, baseline recorded, no test needs a mic/network.

#### A7. Three-step error recovery + voice-brevity discipline
- **What:** replace the single "did you mean?" with escalation: (1) brief hint + best
  suggestion; (2) on a second failure, examples of what Peter *can* do in that area;
  (3) offer an alternative (type it / "what can you do" / open the dashboard). Track
  consecutive failures per session (resets on success). Separately: strip markdown, cap LLM
  spoken replies to ~3 sentences (truncate + "should I tell you more?"), and never speak a
  URL.
- **How to test:** text-mode scripted tests: fail once → hint; fail twice → examples; fail
  thrice → alternative offered; success resets the counter. Pass = tests green in English +
  Hindi.

#### A8. Authenticate the dashboard `POST /command` (closes G14)
- **What:** on first dashboard start, generate a random per-install token (e.g. 32 bytes
  hex) into a local-only file (`~/.peter/dashboard_token`, mode 0600, gitignored); require
  it as an `X-Peter-Token` header on `POST /command`; reject missing/wrong tokens with 401
  and log the attempt (no token value in the log). The APK sends the header (it can read the
  file only if Peter shares it — define the handoff: Peter prints the token once at startup
  for the user to paste into the APK's server settings, or the APK reads it from a shared
  local file on the same device; the build agent picks the simpler secure option). Add a
  simple rate limit (e.g. 10 requests/second per client — far above voice use, far below
  abuse). Keep `GET /` public (it is only a status page).
- **How to test:** existing `test_v35b.py` style tests + new: no token → 401; wrong token →
  401; right token → 200; oversized body → 413 (already exists); burst of 50 rapid requests
  → limited. Pass = tests green.

#### A9. Routine learning v1 + "what do you keep / delete everything"
- **What:** (a) a `routine.py` module that reads `history.json`, counts commands by
  hour-of-day × day-of-week, and returns the top-3 patterns with counts ("You usually ask
  for the weather at 7 am"). Expose as "what have you learned about my routine?" (shows the
  patterns) and "forget my routine" (deletes the patterns file). Opt-in: learning is off
  until Alex says "learn my routine". Never learn from SMS/message content — history only.
  (b) "what data do you keep about me?" — lists the local-only files and what each holds;
  "delete everything you know about me" — double-confirmed wipe of memory/history/patterns/
  expenses/habits (never code, never the repo). (c) Bhojpuri strings polish: rephrase the
  Roman-Bhojpuri replies in natural Bhojpuri words (not transliterated Hindi) — a
  strings-file edit, reviewed by Alex.
- **How to test:** synthetic `history.json` fixtures → expected top patterns; wipe command
  on a temp dir → files gone, code untouched; "what do you keep" lists the real files.
  Pass = tests green.

#### A10. Bank-SMS parser (pure logic, fixtures only)
- **What:** a `peter/sms_expenses.py` pure module: given an SMS dict
  (`{sender, body, date}`), decide if it is a financial alert (allowlisted sender-ID
  patterns for major Indian banks/UPI apps + amount regex `Rs.? ?[\d,]+\.?\d*` +
  debit/credit/UPI keywords), extract amount, merchant/payee, account-last-4, type
  (debit/credit), and a suggested category (Swiggy/Zomato→Food, Uber/Ola→Transport, etc.,
  user-correctable). **Hard rules in code:** never parse OTPs (bodies containing "OTP" are
  rejected outright); never parse personal senders; never log the full body; output is a
  *pending* transaction that needs approval before entering `expenses.json`.
- **How to test:** fixture file of ~40 synthetic SMS (HDFC, SBI, ICICI, Axis, Kotak, GPay,
  PhonePe, Paytm formats + OTPs + personal messages + edge cases like "Rs.1,00,000" and
  "INR 500.00"); assert correct extraction and that OTPs/personal messages are rejected.
  Pass = fixture suite green. **No real SMS is needed or wanted in the VM.**

#### A11. Second-brain robustness (Devanagari + formats)
- **What:** (a) verify FTS5 tokenises Devanagari correctly — write a test with Devanagari
  notes ("डेटाबेस क्या है") and assert search finds them; fix the tokenizer/stopwords if not
  (FTS5 `unicode61` handles Devanagari; the `_STOPWORDS` list is Roman-only, so Devanagari
  stopwords need adding). (b) Add `.docx` reading (stdlib `zipfile` + XML, no new dependency)
  and graceful handling of scanned/image PDFs (report "no text — scanned image" instead of
  empty). (c) Add a `peter-files/README` note telling Alex what to put in the folder.
- **How to test:** fixtures (Devanagari .txt/.md, a .docx built in the test, a text PDF, a
  blank PDF) → build index → assert search results and honest skip messages. Pass = tests
  green.

#### A12. Hotword negative-mining harness (prepares the real fix, G3)
- **What:** a `scripts/eval_hotword.py` harness that, given the existing `hey-peter.onnx`
  model and folders of WAV clips, reports TPR on positives and FAR on negatives — with a
  *built-in negative set* generated in the VM (gTTS/Piper: "peter pan", "peter parker",
  "Peter, can you…", "hey peter" in different accents, TV-style background speech, silence).
  Also add a "second-stage verifier" design note: after a wake, require the *next* 2 seconds
  to contain speech (VAD) before fully waking — kills most false triggers from names on TV.
- **How to test:** run the harness on the shipped model in the VM; record TPR/FAR on the
  synthetic sets (expect "peter pan" to still false-trigger — that is the baseline, not a
  failure). Pass = harness runs, baseline numbers recorded, and the retrain checklist
  (exact clips to record on the phone) written into `docs/` for B3.

#### A13. Privacy hardening + audit tests
- **What:** (a) a test that greps the repo for accidental secret patterns (keys, tokens,
  real phone numbers/PNRs) in tracked files; (b) a log-scrub test: run a scripted session
  including a password-strength check, an SMS read and a UPI command, then assert
  `peter.log`/`history.json` contain no password, no SMS body, no UPI PIN; (c) set local-only
  files to mode 0600 on creation (memory, voiceprint, keys, sync file) and test it; (d)
  delete enrolment WAVs after the voiceprint/hotword embedding is computed (check whether
  this already happens — if not, add it).
- **How to test:** `tests/test_privacy.py`, all assertions on temp dirs. Pass = green.

#### A14. APK smoke suite in the VM (prepares B1)
- **What:** a script that runs `aapt2 dump badging`, `apksigner verify`, lists dex classes,
  and asserts the manifest declares exactly the intended permissions/activities (no
  surprise permissions) for the current APK. Run it as part of the build pipeline so every
  APK the phone receives is pre-checked.
- **How to test:** run against the existing v1 APK artefact; pass = all assertions green
  and the report saved.

#### A15. Quiz banks + "did you mean" fix (small, high-certainty)
- **What:** fix the quiz matcher quirk (G15): a single letter only counts when it is a
  standalone answer ("b" alone), not when it appears inside the answer text. Add quiz banks
  for the remaining standard BCA III-Sem subjects (e.g. Operating Systems, Data Structures —
  final list from the standard syllabus, 10 questions each, same format). Fix the stale
  CHANGELOG test-count note if still present.
- **How to test:** existing quiz tests + new cases ("b" vs "database…" rejected; "b" alone
  accepted); new banks load and validate. Pass = full suite green.

### Bucket B — NEEDS HIS PHONE (buildable in code now, verifiable only on the device)

Ranked by value. Each item states what to build now and exactly what to check on the phone.

#### B1. Install and run APK v1 on the Galaxy A15 (closes G2) — FIRST phone task
- **Build now:** the A14 smoke suite; a one-page phone checklist (`docs/phone-test-v1.md`):
  install from WhatsApp/file manager → allow install-from-source → grant mic → start Termux
  Peter `--dashboard` → tap mic, speak in Hindi and English → check chat + TTS reply →
  type a command → switch language → kill Termux Peter → confirm "Not connected" → restart.
- **Verify on phone:** every checklist box ticked by Alex (or by the build agent from his
  report), with timings noted. Any crash or "not connected" loop is a v3.6 blocker, not a
  footnote.

#### B2. First real on-device LLM answer on the phone (closes G1 on the device)
- **Build now:** the A1 benchmark script adapted for Termux; a Termux install script that
  tries, in order: (1) `pip install llama-cpp-python` (source build, charger plugged in),
  (2) prebuilt `llama-cli`/`llama-server` Android binary + HTTP backend in `LocalLLM`
  (new, small). Record which route worked.
- **Verify on phone:** first real answer to a question Peter cannot answer otherwise; measure
  tok/s, time-to-first-token, RAM used (`free -m` before/during), and battery drop over 10
  questions; decide 1.5B vs 0.5B vs Qwen3-0.6B/1.7B for *this* phone. If the 1.5B is too
  slow (<4 tok/s sustained), the 0.5B becomes the phone default and the 1.5B stays
  laptop-only — that is a legitimate outcome, not a failure.

#### B3. Real-voice hotword validation + retrain (closes G3)
- **Build now:** A12 harness; the phone recording script already exists
  (`android/scripts/record_hotword_samples.sh`).
- **Verify on phone:** Alex records ~10 "Hey Peter" samples in a quiet room *and* 5 in a
  noisy room; record negatives ("peter pan", "peter parker", a minute of TV/news audio).
  Retrain with `scripts/train_hotword.py`, measure TPR/FAR on held-out real clips, and ship
  the new model only if TPR ≥0.9 and FAR ≤0.05 on real voice *and* "peter pan" scores <0.5.
  Until then, keep the shipped model and document the false trigger.

#### B4. Voiceprint real-voice validation (closes G4, partially)
- **Build now:** nothing new — enrolment/verification already exist.
- **Verify on phone:** enrol Alex's voice (3 samples), verify with his voice (5 attempts),
  then impostor-test with another speaker (a family member/friend, 5 attempts). Record
  scores; set the threshold from the *measured* gap, not from 0.70. If the gap is <0.15,
  say so plainly and keep the PIN as the only real gate (voice check becomes advisory).

#### B5. Offline STT first run on the phone (Vosk, then the APK engine)
- **Build now:** keep Vosk path as is (Termux).
- **Verify on phone:** download `vosk-model-small-hi-0.22` (~40 MB), run `--offline`, and
  score 20 scripted Hinglish commands against Google STT on the same phrases. Record WER
  informally (right/wrong per phrase is enough). If Vosk Hindi is too weak for Hinglish,
  evaluate Shruti (29.5 MB) as the replacement — do not adopt it without this measurement.

#### B6. APK v2 — the phone owns time (closes G8, G10) — the biggest phone build
- **Build now (code, VM-checkable):** foreground service with persistent notification
  ("Peter is listening"); `AlarmManager.setExactAndAllowWhileIdle` for alarms/reminders
  (needs `SCHEDULE_EXACT_ALARM`, user-revocable — handle revocation gracefully);
  `BOOT_COMPLETED` receiver to re-register alarms; notification channel for reminders,
  nudges and low-battery alerts; ONNX Runtime wake-word service (see §2.4) behind an
  opt-in toggle with a visible mic indicator and auto-off on battery saver; bank-SMS
  receiver feeding the A10 parser into a review screen (never auto-saving).
- **Verify on phone:** set a reminder, kill the app, confirm it still fires; reboot, confirm
  alarms survive; leave wake word on for an hour, measure battery drop; trigger an SMS
  expense and approve it from the review screen. **This is the v3.6 headline feature — it
  is what makes Peter feel like a real assistant instead of a demo.**

#### B7. ML Kit vision in the APK (closes the vision gap, §2.5)
- **Build now (code):** ML Kit Text Recognition v2 (Latin + Devanagari, keep the fuller
  result) wired to "is photo me kya likha hai" via the APK camera/gallery; image labelling
  for "what is in this photo?"; document-scanner intent for notes/receipts (warm the module
  at onboarding). Feed OCR text into the second brain ("add this to my notes").
- **Verify on phone:** photograph a Hindi textbook page, a handwritten note, and a whiteboard;
  check the spoken text is correct and the note lands in the second brain. Note where
  handwriting fails — do not claim it works if it does not.

#### B8. Bank-SMS autopilot live (extends A10)
- **Build now:** the A10 parser + APK review screen.
- **Verify on phone:** Alex grants READ_SMS, makes a small real UPI payment, and confirms
  the parsed expense appears for approval with the right amount/merchant. Check: OTPs never
  appear; personal SMS never appear; nothing is auto-saved.

#### B9. Safety net live tests
- **Build now:** live-location sharing (opt-in per trip, foreground service, periodic maps
  link by SMS to the emergency contact); low-battery notifications; a *manual* "I fell"
  trigger + check-in timer ("if I don't check in by 9 pm, text Mom").
- **Verify on phone:** SOS to his own number with his consent (already built — test it once,
  deliberately); location sharing on a real trip; low-battery alert at 20%. **Fall detection
  stays a prototype** until simulated-fall tests with a cancel countdown pass — do not ship
  it as a safety claim before that.

#### B10. Live logins — Gmail, train, YouTube (closes G5, G6)
- **Build now:** nothing new — all three are implemented; only verification is missing.
- **Verify on phone:** Gmail app password → "mere kitne email aaye" returns a real count;
  RailwayAPI free key → "meri train kahan hai" returns a real status for his 18 Dec train;
  YouTube API key → subscriber count matches the channel. Each is a 10-minute task for
  Alex; batch them into one "keys evening" with a checklist.

#### B11. Battery + boot behaviour on the real phone
- **Build now:** Termux:Boot script already exists; add battery logging (hourly
  `termux-battery-status` samples to a local file) so drain can be measured, not guessed.
- **Verify on phone:** overnight drain with (a) Peter off, (b) Peter listening, (c) wake word
  on. Report the three numbers. If wake-word-on drain is >10%/night, default it to
  off-when-unplugged.

#### B12. Piper voice + Bhojpuri voice on the real phone
- **Build now:** nothing new.
- **Verify on phone:** first Piper run ("piper voice" → does it sound natural? does it lag?);
  Alex judges the Roman-Bhojpuri replies — if the Hindi voice mangles them, apply the A9
  rephrasing and re-test. Native Bhojpuri voice stays Bucket C.

### Bucket C — NEEDS KEYS / ACCOUNTS, OR LATER (blocked on something he must provide)

Ranked by value. Nothing here should block v3.6.

#### C1. The "keys evening" — one batch, ~30 minutes of Alex's time
RailwayAPI free key (train status); YouTube Data API v3 key (channel stats); Gmail app
password (needs 2-Step Verification on first); a *separate* Telegram bot token from BotFather
(never @alex_bot); optional Gemini API key (free tier, AI Studio). Each is already
implemented and documented in the READMEs — this is purely Alex's time + his accounts.
**Do not** ask for these one at a time across weeks; batch them.

#### C2. Bhojpuri native voice
No practical on-device option exists today (see §2.8/G7). Options, in order: (1) wait for a
small Bhojpuri TTS (watch Svara-TTS for a non-MLX port, and sherpa-onnx for a Bhojpuri
voice); (2) a paid cloud Bhojpuri voice (Murf/Crisp — needs an account + key + per-use cost,
and it would send text to a cloud service, which needs Alex's explicit opt-in); (3) record
Alex's own voice and fine-tune — out of scope for v3.6. **Recommendation: revisit in
v3.7, not v3.6.**

#### C3. True scene understanding (on-device VLM)
"Describe what is in front of me" needs a vision-language model. On-device candidates
(Gemma 3n, SmolVLM, Moondream) are unproven on Dimensity-6100-class hardware at 6 GB RAM.
Interim (already possible): OCR + LLM summary (B7). Later: evaluate a <1 GB VLM in the VM
first (same pattern as A1), or use opt-in cloud Gemini vision (needs his key, sends an image
to Google — explicit opt-in per photo, never automatic).

#### C4. Laptop–phone auto-sync transport
The hand-carried file works and is private. Auto-sync needs a transport Alex chooses:
local-Wi-Fi sync (same network, encrypted file POST, no cloud) or Syncthing. Both need his
decision and a setup session. Until he chooses, keep the file. **Never** silently add a
cloud sync.

#### C5. Porcupine AccessKey (only if the ONNX wake-word path fails)
If ONNX Runtime in the APK proves too heavy or unreliable, Porcupine is the fallback — but
its free tier status is contradictory across sources (see §2.4) and it needs a Picovoice
account + AccessKey. Verify on the console first; do not build on an assumption.

#### C6. Smart-home control (Home Assistant)
Only if Alex gets smart devices. The pattern is proven (HA Assist + Peter as a voice
front-end), but there is nothing to control today. Do not build it speculatively.

#### C7. Gemini Nano / AICore
Not available on the Galaxy A15 and foreground-only even where available. Revisit only if
he changes phone to a supported flagship.

#### C8. Play Store publishing
A project of its own: Play account, privacy policy, and policy review for SMS + background
location (both restricted permissions needing justification and a demo video). Peter is
sideloaded and works; publishing adds process, not capability. Defer until the APK is
stable and Alex asks for it.

---

## 6. Suggested v3.6 build order (for the build agent)

1. **A1 + A6** (measure first) → 2. **A2 + A3 + A5** (make the LLM genuinely better) →
   3. **A8 + A13** (close the security gaps) → 4. **A7 + A9 + A10 + A11** (UX, routine,
   money parser, second brain) → 5. **A4** (function calling — only if A1 shows the model
   emits valid JSON reliably) → 6. **A12 + A14 + A15** (harnesses + small fixes) →
   7. **Phone batch B1–B5, B10** (verify what exists) → 8. **B6 + B7** (APK v2 — the big
   build, only after the brain is verified) → 9. **B8, B9, B11, B12** (live features).
   Bucket C runs in parallel whenever Alex has 30 minutes.

## 7. Open questions for Alex (do not guess these)

1. Which RAM variant is his Galaxy A15 5G — 6 GB or 8 GB? (Decides the phone LLM budget.)
   **ANSWERED 30 Nov 2026 ~14:46 IST (confirmed by Alex himself): 6 GB RAM.**
   Consequence: Qwen2.5-1.5B (~1 GB) fits; a 7B model and a true
   on-device VLM are not viable on 6 GB. The 1.5B *is* the big model
   here — plan budgets around it.
2. Is he willing to run the wake word with a persistent notification and the battery cost
   that comes with it, or should tap-to-talk stay the default?
3. Bank-SMS parsing: opt in? Which banks/UPI apps does he actually use?
4. Sync: is the hand-carried file fine, or does he want local-Wi-Fi auto-sync?
5. The "keys evening": when can he do the 30 minutes for RailwayAPI + YouTube + Gmail +
   Telegram bot?
6. Timetable: his real Example University BCA III-Sem A timings are still placeholders — the
   briefings and nudges cannot be right until he fills them in.

---

## Sources

Ground truth is the repo itself (`CHANGELOG.md`, `README.md`, `android/README.md`,
`android-app/README.md`, `peter/*.py`, `android-app/.../*.kt`). Web sources below are the
pages whose text was actually read (search-result text unless marked "opened"):

- Voice UX & the LLM era — https://ux.detroit3d.com/platforms/voice.html
- Alexa vs Google Assistant vs Siri, latency targets — https://dev.to/smarthomecentral/voice-assistant-optimization-alexa-vs-google-assistant-vs-siri-for-developers-2685
- How voice assistants work (pipeline, <1 s loop) — https://blog.vizovex.com/6630/how-voice-assistants-work-and-simplify-your-daily-tasks/
- Open-source assistants compared (Mycroft archived, OVOS, HA Assist) — https://pleeply.vercel.app/info/open-source-voice-assistants/ ; https://www.getjarvis.eu/alternatives/mycroft-alternative
- Home Assistant local voice pipeline, streaming TTS 9.5× — https://insiderllm.com/pdfs/home-assistant-local-llm-guide.pdf ; https://www.kunalganglani.com/blog/local-ai-voice-assistant-whisper-piper-ollama ; https://www.privacysmarthome.com/guides/home-assistant-2026-8-local-ai-voice-ready-replace-cloud-2026/
- llama.cpp on Termux, Qwen2.5-1.5B ~14 tok/s (SD 7 Gen 3) — https://github.com/sanatani-hackers/llama.cpp-termux
- Qwen2.5-1.5B measured (Pixel 5: 7.53 burst / 5.43 sustained tok/s) — https://www.rootmyandroid.com/model/qwen2-5-1-5b-instruct/
- Low-RAM Android LLM table — https://nkaushik.in/writing/how-to-run-llm-models-on-old-android-devices-locally/
- termux-llamacpp (prebuilt-binaries claim, unverified) — https://pypi.org/project/termux-llamacpp/1.3.6/
- MediaPipe LLM Inference (Gemma 2B/3, KV-cache math, GPU/CPU) — https://blog.michaelsam94.com/on-device-llm-mediapipe-llm-inference/ ; https://dev.to/software_mvp-factory/wiring-androids-mediapipe-llm-inference-api-to-a-quantized-gemma-3-model-5e6g ; https://mvpfactory.io/blog/wiring-android-s-mediapipe-llm-inference-api-to-compose-streaming-token-output/
- Gemini Nano / AICore device lists (A15 absent) — https://github.com/gwxodn020/react-native-gemini-nano/blob/HEAD/README.md ; https://www.forasoft.com/blog/article/neural-networks-on-android-369 ; https://dev.to/capawesome/how-to-use-gemini-nano-in-a-capacitor-app-5fgf
- Qwen2.5 vs Llama 3.2 benchmarks (MMLU, tool-calling JSON rate) — https://quic.github.io/aimet-pages/releases/latest/tutorials/quantization_recipe.html ; https://ascentcore.com/2026/04/01/small-llm-performance-benchmark/ ; https://pmc.ncbi.nlm.nih.gov/articles/PMC13665979/table/T5/
- Qwen3 small models / tool-calling studies — https://specpicks.com/reviews/local-ai-raspberry-pi-2026-what-runs ; https://aihaberleri.org/en/news/small-llms-reveal-surprising-tool-calling-mastery-on-cpu-benchmark-results ; https://tokenmix.ai/blog/qwen3-1-7b-tiny-model-benchmarks-mobile-2026
- Offline STT comparison (Vosk sizes, Whisper.cpp sizes) — https://crawpress.com/articles/choosing-an-on-device-speech-to-text-model-funasr-whisper-vosk-xiaomi-mimo-and-the-open-asr-field ; https://projectech.in/guides/how-offline-multilingual-voice-assistants-work-student-guide/
- Shruti Hinglish STT (29.5 MB, benchmark table) — https://huggingface.co/udgamlabs/Shruti
- Whisper on-device in an Android app — https://www.urjalabs.in/blog/nativelm-on-device-voice-input/
- sherpa-onnx streaming ASR, model sizes — https://wmkeyboard.pages.dev/tools/sherpa/ ; https://www.blog.brightcoding.dev/2025/09/11/sherpa-onnx-unified-speech-recognition-synthesis-and-audio-processing-for-every-platform
- openWakeWord — **opened**: https://github.com/dscripka/openWakeWord (Python-only, 3-file ONNX architecture, 80 ms frames, <5% false-reject / <0.5 false-accepts per hour targets)
- Wake-word engines compared (Porcupine free-tier conflict, ONNX Runtime on Android) — https://github.com/jonkeda/bodycam/blob/HEAD/.my/plan/m5-smart-features/wake-word-engines.md ; https://github.com/natt1111/toothtrust/blob/HEAD/docs/ADR/0002-wake-word-library-decision.md ; https://github.com/incognitol07/react-native-openwakeword/blob/HEAD/README.md
- ML Kit overview — https://developers.google.com/ml-kit/guides
- ML Kit Text Recognition v2 (Devanagari + Latin, on-device) — **opened**: https://developers.google.com/ml-kit/vision/text-recognition/v2
- ML Kit document scanner / multi-script OCR — https://dev.to/cleardesktools/building-an-offline-document-scanner-for-android-with-ml-kit-and-jetpack-compose-2l76
- Galaxy A15 5G specs — https://www.91mobiles.com/samsung-galaxy-a15-5g-price-in-india ; https://www.smartprix.com/mobiles/samsung-galaxy-a15-5g-ppd104i76pui
- Bank-SMS expense tracking (India) — https://play.google.com/store/apps/details?id=com.indmon.indpocket&hl=en&gl=in ; https://khata.urvin.space/ ; https://expensio.co.in/ ; https://www.expensekeeper.co.in/
- Android background work (AlarmManager vs WorkManager vs foreground service) — https://github.com/ichintansoni/skills-master/blob/HEAD/skills/android/overviews/overviews/choosing-background-work/SKILL.md ; https://readmefeed.com/articles/workmanager-vs-alarmmanager-android-background-execution-guide-b556380d
- Fall detection / background location policy — https://vorsa-mobility.io/docs/android-background-policy/ ; https://www.radar-chat.app/android-limitations.html ; https://community.appinventor.mit.edu/t/free-background-fall-impact-detection-extension/174774
- Privacy best practices (on-device first, no audio retention) — https://desktopbuddy.ai/keeping-personal-assistants-on-device-design-patterns-for-protecting-user-data/ ; https://www.lionscripts.com/blog/vet-voice-controlled-ai-assistants-before-access
- Bhojpuri TTS lead (Svara-TTS, MLX-only) — https://huggingface.co/mlx-community/svara-tts-v1

*Pages not opened in full are cited from their search-result text; benchmark numbers from
other people's devices are ranges to test against, not Peter's numbers.*
