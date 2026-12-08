# Voice-assistant landscape 2026 — research + gap analysis

> **Status — PETER 6.0 Phase 5, workstream 3, 8 Dec 2026.**
> Research only, plus three small implemented gaps (§5). Nothing here
> is a measured Peter result except where a repo report is cited.
> Every external claim names its source and the date it was read;
> figures from a source are labelled **reported**, never presented as
> Peter measurements. Where a claim could not be verified from its
> source it is marked **not verified**. No competitor performance
> number appears anywhere: the device-based comparison stays BLOCKED
> (roadmap §6(j); `docs/benchmarks/comparison-protocol.md`).

## 1. What was researched, and when

Research date: **8 Dec 2026**. Scope: what is new in voice
assistants since PETER 6.0 Phase 1 (Nov 2026), covering the 2026
landscape broadly — small on-device models, TTS/STT options,
agentic voice patterns, benchmarks, and notable assistant releases.
Sources are the pages returned by web search on 8 Dec 2026, plus one
page fetched in full (AssemblyAI's open-source TTS guide, crawled
8 Dec 2026 00:40 UTC). Search-result snippets were used for the
rest; no figure below was invented, and no release date is stated
without a source that states it.

### 1.1 Small on-device LLMs

| Model | Reported size (4-bit) | Licence | Source |
|---|---|---|---|
| Qwen3-0.6B | ~400 MB | Apache-2.0 | [dev.to roundup](https://dev.to/jaipalsingh/15-best-lightweight-language-models-worth-running-in-2026-297g) |
| Qwen3-1.7B | ~1.2 GB | Apache-2.0 | same |
| Qwen3-4B | ~2.6 GB | Apache-2.0 | same (Peter already knows this one) |
| Qwen3.5-0.8B / 2B / 4B / 9B | 1.0 / 2.7 / 3.4 / 6.6 GB (Ollama downloads) | Apache-2.0 | [thetoollib ranking](https://www.thetoollib.com/rankings/best-small-language-models/) — released Feb 2026; 262K context; image input |
| Gemma 3n E2B | ~3 GB | Google open (Gemma) | dev.to roundup — ~5B total, ~2B active via per-layer embeddings; text+image+audio; released May 2025 |
| Gemma 4 E2B / E4B | size not stated by source | Google open (Gemma) | thetoollib — Google's current phone-first models, Mar 2026; text, image and audio input; runs offline in the free AI Edge Gallery app; MMLU-Pro 60.0 (E2B) / 69.4 (E4B) **per Google's model card (vendor-reported)** |
| SmolLM3-3B | ~2 GB | Apache-2.0 | dev.to roundup — fully transparent training (11T tokens, pipeline open-sourced) |
| Phi-4-mini (3.8B) | ~2.5 GB | MIT | dev.to roundup — strongest reasoning per size; 128K context; a flash-reasoning variant claims 10x throughput (vendor claim, **not verified**) |
| Ministral 3 (3B/8B/14B) | 3B runs on 4 GB VRAM per vendor | Apache-2.0 | [quidproquo.cc](https://www.quidproquo.cc/posts/ai/2026-03-31-mobile-small-models-en/) — Mistral 3 family, Dec 2025 |
| LFM2 (350M–2.6B) | ~0.3–1.6 GB | Apache-2.0 | [freakyjolly.com](https://freakyjolly.com/run-llm-on-phone/) — built for phone CPUs |

Fit rule of thumb from the same sources: a 6 GB phone runs 1–2B
models comfortably; 3–4B is the practical ceiling. Peter's current
selector (`peter/model_selector.py`) knows Qwen2.5-0.5B/1.5B/3B,
Qwen3-4B/8B and Gemma 2B — the 2026 models above are **not** in it.
Qwen3-4B on this VM is BLOCKED on host RAM for AgentDojo (needs
~2.4–3.4 GiB RSS; host is ~1 GiB short — Phase 3), which is a host
limit, not a model verdict.

### 1.2 Text-to-speech

| Model | Size / licence | Why it matters | Source |
|---|---|---|---|
| Kokoro-82M | 82M params, ~327 MB; Apache-2.0 code + weights | Smallest permissive TTS; **8 languages incl. Hindi** (54 voices); CPU-friendly; segment-by-segment streaming | [AssemblyAI TTS guide](https://www.assemblyai.com/blog/free-open-source-text-to-speech) — page fetched 8 Dec 2026; Hindi confirmed in the fetched text |
| Qwen3-TTS 0.6B/1.7B | Apache-2.0; 10 languages; 3-second voice clone; streaming, "as low as 97 ms" first packet per README | Best permissive cloning option in 2026; released 22 Jan 2026 | AssemblyAI TTS guide (fetched) |
| Piper | Per-voice models; **engine now GPL-3.0-or-later** (OHF-Voice/piper1-gpl, active, last commit 11 Nov 2026); original rhasspy/piper repo archived | Peter's current TTS engine. The licence change matters for distribution: the old repo was MIT. Voice models carry their own dataset licences; Piper grants none. | AssemblyAI TTS guide (fetched) |
| Chatterbox (Resemble AI) | MIT; 110M Nano / 350M Turbo / 500M Multilingual V3 (23 langs) | **Retired Aug 2026** — no updates or support; do not build on it | AssemblyAI TTS guide (fetched) |
| Coqui TTS / XTTS-v2 | XTTS-v2 weights under Coqui Public Model Licence (non-commercial) | Original coqui-ai/TTS repo dead since Feb 2024; Idiap fork active (Oct 2026) but the weights licence still blocks commercial use | AssemblyAI TTS guide (fetched) |
| MOSS-TTS family | Apache-2.0; 8B v1.5 (31 langs), Nano ~100M (CPU streaming), Realtime variant | Nano is a CPU-streaming candidate; 8B is GPU-only | AssemblyAI TTS guide (fetched) |
| Dia / Dia2 (Nari Labs) | Apache-2.0; 1.6B / 1B / 2B; English only | Two-speaker dialogue; no commits since Nov 2025 | AssemblyAI TTS guide (fetched) |
| Pocket TTS / Phonon (Kyutai) | 100M params; ~6x real-time on MacBook Air M4 (vendor claim, **not verified**); 7 languages | Small CPU TTS with cloning; languages are European only — no Hindi | [webdiga.com](https://webdiga.com/local-text-to-speech-models/) |

Peter's TTS today is Piper (Hindi) + a verified-but-unlistened
Bhojpuri VITS pair (Phase 3; listening check still BLOCKED). Kokoro
is the most interesting 2026 candidate for Peter: Apache-2.0,
Hindi included, 82M params. It is **not** adopted here — adopting
it needs a new dependency, a Hindi listening test, and a phone-RAM
check, none of which this workstream did. See gap G-T2.

### 1.3 Speech-to-text

| Model | Size / licence | Why it matters | Source |
|---|---|---|---|
| Whisper large-v3 / turbo | 1.54B / 0.81B; Apache-2.0/MIT; 99 languages | Still the most versatile open STT; vanilla is slow, no native streaming, hallucinates on silence | [AssemblyAI STT guide](https://www.assemblyai.com/blog/top-open-source-stt-options-for-voice-applications) |
| faster-whisper | CTranslate2 reimplementation; up to 4x faster, lower memory | Best default for a self-hosted transcription server | AssemblyAI STT guide; [diyai.io](https://diyai.io/ai-tools/speech-to-text/offline-speech-to-text/) |
| whisper.cpp | C/C++; v1.8.3 (Jan 2026) | Strongest portable CPU option | [youcanvibecode.com](https://youcanvibecode.com/guides/offline-tts/stt-guide) |
| NVIDIA Parakeet TDT 0.6B v3 | 0.6B; CC-BY-4.0; 25 European languages, auto language detection | Fastest self-hostable batch STT (3,380x real-time claimed at batch 128 — vendor/secondary figure, **not verified**); chunked streaming in NeMo | AssemblyAI STT guide; youcanvibecode.com |
| NVIDIA Canary-Qwen 2.5B | English only; GPU-built | English-accuracy leader among open models on public leaderboards (per AssemblyAI) | AssemblyAI STT guide |
| Qwen3-ASR 0.6B | 52 languages and dialects incl. 22 Chinese dialects; offline + streaming | Most interesting multilingual challenger; younger deployment ecosystem | AssemblyAI STT guide; diyai.io |
| Moonshine | Edge-optimised; streaming on phones/browsers/low-power hardware | Designed for live voice interfaces; lower WER than Whisper large-v3 claimed at 43x speed (secondary figure, **not verified**) | AssemblyAI STT guide; youcanvibecode.com |

Peter's STT today is Vosk (small Hindi model; full model opt-in,
Phase 4) + Sherpa IndicConformer. None of the models above covers
Hindi/Bhojpuri/Tamil better than Vosk on Peter's measured sets
without new dependencies and new WER measurements — see gaps G-S1
and G-S2. Parakeet/Canary cover European languages only, so they do
not help Peter's Hindi-first users at all.

### 1.4 The big assistants in 2026

| Assistant | 2026 state | Source |
|---|---|---|
| Alexa+ | US general availability 4 Feb 2026; $19.99/month, free for Prime; agentic multi-step actions (OpenTable, groceries); runs on Nova + Claude via Bedrock; 600M-device installed base (Amazon claim, Feb 2025) | [basicsof.ai](https://basicsof.ai/article/voice-assistants); [danielshanklin.com](https://danielshanklin.com/stateofvoiceassistants/reports/2026-07.html) |
| Siri AI | Rebuilt on Google Gemini models (Apple–Google multi-year deal, ~$1B/yr per Bloomberg estimate, **unconfirmed by either company**); unveiled WWDC 8 Jun 2026, public beta 13–14 Jul 2026 (iOS 27); standalone Siri app with chat history | danielshanklin.com; [memeburn.com](https://memeburn.com/best-ai-voice-assistant/) |
| Gemini for Home | Replaces Google Assistant on speakers (Assistant retired on speakers; $99.99 speaker 25 Jun 2026); Gemini Live real-time voice, sub-second latency per Google | basicsof.ai; danielshanklin.com |
| GPT-Live (OpenAI) | Full-duplex — listens and speaks simultaneously, no turn-taking — 8 Jul 2026, all tiers incl. Free, worldwide by 10 Jul 2026; 900M ChatGPT weekly active users (Feb 2026, per source) | danielshanklin.com |

The common direction is unmistakable: every major assistant is now
an LLM brain with multi-turn context, interruption handling, and
multi-step agentic actions — and almost all of it runs in the cloud,
which is the opposite of Peter's offline-first, privacy-first
design. Peter's differentiator is unchanged: local, no account, no
subscription, PIN-gated sensitive actions. That is the gap table's
lens: Peter does not need to copy the cloud assistants; it needs the
parts of their interaction model that work offline.

### 1.5 Agentic voice patterns (open stack, 2026)

* **Full-duplex speech-to-speech:** Kyutai Moshi (7B + Mimi codec,
  ~200 ms practical latency on an L4 GPU per README; PyTorch needs
  a 24 GB GPU) is the open-weights reference; OpenAI's GPT-Live is
  the closed reference. Peter has barge-in (stop mid-reply,
  `peter/voice/bargein.py`) but not true full-duplex — see §7.
* **Pipeline frameworks:** Pipecat (Daily, BSD 2-Clause) and LiveKit
  Agents (Apache-2.0) are the 2026 standard way to compose
  STT → LLM → TTS with backpressure, interruption and metrics.
  Peter's `peter/voice/pipeline.py` is its own equivalent, written
  for its offline stack; adopting Pipecat/LiveKit would add a heavy
  dependency and a WebRTC transport Peter does not need.
* **Semantic turn detection:** Pipecat Smart Turn v3.2 — 8 MB, CPU,
  23 languages, BSD 2-Clause — decides end-of-turn from meaning,
  not just silence. Peter's endpointing is silence-based
  (`peter/voice/endpointing.py`). See gap G-P2.
* **Dual-LLM acknowledgement:** a fast cheap model says "checking…"
  immediately while the slow reasoning model works, masking
  reasoning latency. Peter has no acknowledgement at all — the user
  hears silence until the reply is ready. Implemented here, cheap
  half only: `peter/voice/acknowledge.py` (§5).
* **Voice-first brevity:** long answers are spoken as a short lead
  with detail on screen. Peter speaks the whole reply. Implemented
  here: `peter/voice/spoken_reply.py` (§5).
* **Time-to-first-audio as the headline latency metric:** the 2026
  stack measures TTFAT (end-of-speech → first audio sample).
  Peter already measures this (1C.3: 1,000 ms response start;
  2E.28: 300 ms first audio; `peter/voice/latency.py`) — no gap.

### 1.6 Benchmarks for voice assistants (2026)

| Benchmark | What it measures | Status for Peter |
|---|---|---|
| VoiceBench (Chen et al., TACL 2026) | 6,783 synthetic + real spoken instructions, 8 tasks; general knowledge, instruction-following, safety; accent, reverberation, mispronunciation variation | **Not run.** The journal version is 2026 (doi:10.1162/TACL.a.628). Peter's cascade (STT → text LLM) is the architecture VoiceBench found most robust (Whisper + LLaMA-3.1-8B cascade lost only 2.37 points text→spoken vs 25 points for end-to-end DiVA — arXiv v3 figures, **reported, not Peter's**). Running it needs the dataset + a harness; a future workstream, not this one. |
| AIR-Bench (arXiv 2402.07729, ACL 2024) | 19 foundation tasks (~19k single-choice) + 2k chat QA over speech, sound, music, mixed audio; LLM-judge scoring | **Not run.** Targets large audio-language models; Peter is a cascade, so the foundation track is only partly applicable. |
| tau-Voice (Ray et al., arXiv 2026) | 278 airline/retail/telecom tasks for full-duplex voice agents | **Not run.** Headline reported result: GPT-5 text agent 85% task success vs voice agents 31–51% clean audio, 26–38% with noise/accents (**reported, not Peter's**). The gap between text and voice agents is the field's central 2026 finding — and the reason Peter's deterministic/local path matters. |
| AgentDojo | Prompt-injection robustness for agents | **BLOCKED, no score** — host RAM ~1 GiB short of Qwen3-4B (Phase 3). Peter's internal injection eval is 25/25 but must never be presented as AgentDojo. |
| GAIA / WebArena / OSWorld / AndroidWorld | General agent capability | **BLOCKED** — HF token / container / KVM / emulator (roadmap §1). |

## 2. Gap table — Peter vs the 2026 landscape

Feasibility is judged under Peter's standing constraints:
offline-first, a 6 GB RAM phone (Galaxy A15), privacy-first (no
data leaves the device without opt-in), PIN-gated sensitive
actions, no new heavy dependency without a product decision.

| Gap | Peter's current state (verified in-repo) | Feasibility | Priority |
|---|---|---|---|
| G-L1: 2026 small-model catalog missing from the selector | `peter/model_selector.py` knows Qwen2.5-0.5B/1.5B/3B, Qwen3-4B/8B, Gemma 2B. Qwen3.5, Gemma 4, SmolLM3, Phi-4-mini, Ministral 3, LFM2 absent. | **Feasible — implemented as data.** `peter/model_catalog_2026.py` (§5): reported sizes/licences/sources + `fits_phone()` / `recommend()` for the 6 GB phone. Wiring into `model_selector.py` is a coordinator decision (proposed diff §6). | High (cheap, informs every future model decision) |
| G-L2: long replies spoken in full | No spoken-reply shaping exists (grep 8 Dec 2026: no `for_speech`/`speakable`/`shorten` in `peter/voice/` or `peter/speech.py`). The whole reply is synthesised and spoken. | **Feasible — implemented.** `peter/voice/spoken_reply.py` (§5): strip markdown/URLs/code, whole-sentence lead up to a word budget, "details on screen" note. Pure text, stdlib only. Wiring into the pipeline is a coordinator decision (proposed diff §6). | High |
| G-L3: silence while a slow reply is computed | No acknowledgement: the user hears nothing until the reply is ready, and an LLM reply usually misses the 1,000 ms response-start budget. | **Feasible — implemented (cheap half).** `peter/voice/acknowledge.py` (§5): fixed phrases (en/hi/bho), 30 s cooldown, never repeats verbatim. No model, no network. Wiring into the pipeline is a coordinator decision (proposed diff §6). | High |
| G-P1: streaming TTS / first-audio latency | **Already covered.** `peter/voice/tts.py` (`StreamingSpeaker`, sentence-by-sentence) + first-chunk cache in `peter/voice/latency.py` + 300 ms first-audio budget (2E.28). | Done — no gap. | — |
| G-P2: semantic end-of-turn detection | Endpointing is silence-based (`peter/voice/endpointing.py`). Smart Turn v3.2 (8 MB, CPU, 23 languages) is the 2026 pattern. | **Possible future, not attempted.** Needs onnxruntime + an 8 MB model download + a Hindi/Hinglish turn-taking evaluation. Small enough to fit the phone, but a new dependency and a new eval — a product decision, not a silent addition. | Medium |
| G-T1: Bhojpuri TTS verified voice | Bhojpuri VITS pair verified synthesising (Phase 3); **no fluent speaker has listened** — `real_bhojpuri_voice` stays False. | **Blocked on a person**, not code (user recruits a fluent speaker). | Medium |
| G-T2: Kokoro-82M as a second TTS engine | Not evaluated in-repo. Apache-2.0, 82M, Hindi included (verified in fetched source), CPU-friendly. | **Candidate, not attempted.** Needs `kokoro` + `espeak-ng` (new deps), a Hindi listening test, and a phone-RAM check. Do not adopt on paper alone. | Medium |
| G-T3: Piper licence change (MIT → GPL-3.0) | Peter ships Piper under the old assumption. The engine moved to GPL-3.0-or-later (OHF-Voice/piper1-gpl, active Nov 2026); voices carry their own dataset licences. | **Needs a licence review, not code.** Flagged here for the coordinator/user: confirm what GPL-3.0 means for Peter's distribution (MIT-licensed repo embedding a GPL engine) and which voice licences Peter's Hindi voice carries. | Medium |
| G-S1: STT beyond Vosk for Hindi/Bhojpuri/Tamil | Vosk small Hindi (default) + full-model opt-in (Phase 4: full WER 0.017 vs small 0.067 on 15 Hindi phrases; Bhojpuri worse on full, 0.480 vs 0.391). Tamil: no safe path (Phase 4). | **No safe improvement on this stack.** Parakeet/Canary are European-languages only; Qwen3-ASR 0.6B is multilingual but unmeasured for Hindi/Bhojpuri and a new heavy dependency; Moonshine is English-focused. Any switch needs a new WER measurement on Peter's own audio sets first. | Low (do not chase) |
| G-S2: faster-whisper / whisper.cpp as laptop STT | Not in Peter. Faster-whisper is the 2026 default for self-hosted transcription; whisper.cpp is the portable CPU option. | **Possible future, laptop-only.** Both are new dependencies (CTranslate2 / C++ build) and neither is phone-shippable in Termux without work. A laptop opt-in like the Vosk-full model would be the shape — needs a WER + latency measurement first. | Low |
| G-M1: full-duplex speech-to-speech (Moshi-style) | Peter is a cascade (STT → text → TTS) with barge-in. Moshi needs a 24 GB GPU for PyTorch; MLX is Apple-silicon only. | **Not feasible on this stack** (§7). | — |
| G-M2: newer LLM on the phone (Qwen3.5 / Gemma 4) | Selector knows Qwen3-4B; Qwen3.5/Gemma 4 absent. Gemma 4 E2B/E4B hear audio natively. | **Feasible as a download option, not attempted.** Catalogued in `peter/model_catalog_2026.py`; actually running one needs a download, a RAM/speed measurement on the A15, and a tool-call-format check (AgentDojo needs `<function=...>` output). The Qwen3-4B RAM block on this VM is a host limit. | Medium |
| G-B1: VoiceBench / tau-Voice not run | Peter's voice evaluation is its own benchmark (tuning 1,139 prompts; held-out 150/176 = 85.23% FINAL) plus WER sets. No external voice benchmark has been run. | **Possible future.** Needs dataset access + a harness + hours of runtime; tau-Voice needs a full-duplex agent Peter does not have. VoiceBench's spoken-instruction set is the better fit. | Medium |
| G-A1: proactivity / agentic multi-step | Peter has multi-step autonomy (40/40 internal set) and proactive nudges (`docs/proactive.md`); Alexa+ is the cloud reference for agentic actions. | **Mostly covered.** The remaining gap is measurement, not features: no external multi-step benchmark (GAIA blocked on HF token). | Low |

## 3. What Peter already does that the 2026 landscape validates

* **Cascade, not end-to-end.** VoiceBench's reported result (cascade
  loses ~2 points text→spoken; end-to-end loses ~25) validates
  Peter's STT → text LLM → TTS architecture. Peter should not chase
  end-to-end speech models.
* **Local-first privacy.** Every 2026 cloud assistant sends voice to
  a vendor cloud; Peter's offline-first design is the
  differentiator, not a deficiency. Do not trade it for a cloud
  feature.
* **PIN gates on sensitive actions.** None of the 2026 consumer
  assistants documents a local PIN gate for actions like Peter's;
  this is a genuine Peter strength to keep.
* **Streaming TTS + first-audio budgets.** Peter already implements
  the 2026 latency pattern (sentence streaming, first-chunk cache,
  300 ms budget) — the gaps in §2 are shaping and acknowledgement,
  not plumbing.
* **Deterministic local skills.** The tau-Voice reported gap (text
  85% vs voice 31–51%) is the field's problem; Peter's
  deterministic path (arithmetic, dates, tool calls without the LLM)
  is exactly the mitigation, and its tuning set is at 94.81% on the
  frozen 405 (Phase 4).

## 4. "Not feasible here" — gaps that cannot be closed on this stack

* **Full-duplex speech-to-speech (Moshi, GPT-Live style).** Moshi
  needs a 24 GB GPU (PyTorch) or Apple silicon (MLX); Peter's phone
  has 6 GB RAM and no GPU path, and the VM has ~1 GiB free. The
  honest substitute is what Peter already has: barge-in + fast
  first audio + (now) acknowledgements.
* **Cloud-scale agentic actions (Alexa+ style).** Booking, ordering
  and cross-service actions need vendor accounts, payments and cloud
  services. Peter has no accounts, no payment rails, and a standing
  rule against sharing credentials — out of scope by design.
* **A real AgentDojo score on this host.** Host RAM is ~1 GiB short
  of Qwen3-4B alone (Phase 3 measurement). Needs an 8+ GiB machine
  or a paid API key (and then the score is that model's, not Peter's
  on-device model).
* **24 h soak.** Needs an uninterrupted host; this VM restarts
  frequently (Phase 4: restart ~05:09 IST during the phase).
* **Voice-clone TTS (Qwen3-TTS, Orpheus, Dia).** Cloning from a few
  seconds of audio is a misuse risk (impersonation) and a new heavy
  dependency; Peter's voice is a fixed Piper voice by design. Not
  adopted, and not recommended without a user decision and a
  consent story.
* **Chatterbox as a TTS option.** Retired Aug 2026 — do not build on
  it, even though older guides still recommend it.

## 5. Implemented gaps (this workstream)

All in **new files only**; no forbidden file was edited
(`evals/benchmarks/prompts.json`, `peter/deterministic.py`,
`peter/router.py`, `peter/vad.py`, `peter/speech.py`,
`peter/voice/endpointing.py`, `requirements.txt`,
`requirements.lock` untouched). No new dependency. No PIN or
confirmation gate touched — none of the three modules performs an
action.

| Module | What it does | Tests |
|---|---|---|
| `peter/voice/spoken_reply.py` | `strip_for_speech()` (markdown/code/URLs/emoji → plain speakable text, incl. Devanagari danda handling) and `shape_for_speech()` (whole-sentence lead up to a word budget, default 60; "details on screen" note in en/hi/bho when truncated; never invents words — the spoken form is always a prefix of the stripped reply). | `tests/test_p60_phase5_landscape.py` (15 tests) |
| `peter/voice/acknowledge.py` | `pick_acknowledgement()` — short fixed phrases ("Checking…", "Ek minute…", "Dekhat bani…") for slow turns; 30 s cooldown; never repeats verbatim; `None` when silence is better. The cheap half of the 2026 dual-LLM acknowledgement pattern. | same file (6 tests) |
| `peter/model_catalog_2026.py` | 2026 small-model table (13 rows: Qwen3-0.6B/1.7B/4B, Qwen3.5-0.8B/2B/4B, Gemma 3n E2B, Gemma 4 E2B/E4B, SmolLM3-3B, Phi-4-mini, Ministral 3-3B, LFM2-1.2B) with reported sizes, licences, notes and source URLs, verified 8 Dec 2026; `fits_phone()` (size + 1 GB runtime allowance ≤ RAM) and `recommend()` (largest/smallest fitting). All sizes are **reported**, not Peter measurements. | same file (8 tests) |

Verification (8 Dec 2026): new tests **29 passed** in isolation;
neighbours **162 passed + 1 skipped**
(`test_p4_voices`, `test_voice_pipeline`, `tests/voice/test_voice_pipeline`,
`test_multilingual`, `test_model_selector_hardware`) plus
`test_phase7_model_selector` 6 passed and `test_function_calling_v50`
143 passed; ruff clean (CI scope, new files); mypy 0 errors on the
3 new modules; registry **77 tools**, function-calling **34** —
unchanged. Full suite not run here (coordinator runs it centrally).

## 6. Proposed diffs for files this workstream may not edit

For the coordinator to apply (or reject). None is applied here.

### 6.1 `peter/model_selector.py` — consult the 2026 catalog

In the model-listing/selection path, after the existing
`KNOWN_MODELS` lookup, consult `peter/model_catalog_2026.py`:
for a phone RAM value, `recommend(ram_gb)` gives the largest
fitting 2026 model; `fits_phone(model, ram_gb)` admits or rejects
a candidate before download. The catalog must stay advisory —
never auto-download a model, never change a default — until a
model is measured on the A15 (RAM, tokens/s, tool-call format).

### 6.2 `peter/voice/pipeline.py` — wire spoken shaping + acknowledgement

* In the reply path, before speaking: `shaped =
  shape_for_speech(reply, lang=lang)`; speak `shaped.spoken` and
  keep `shaped.full` as the text reply. When `shaped.truncated`
  is False the behaviour is byte-identical to today.
* When the reply is expected to miss the 1,000 ms response-start
  budget (LLM path), call `pick_acknowledgement(lang, ...)` once
  and speak the phrase immediately, before the reply is ready.
  Track `last_ack` / `last_ack_at` on the pipeline instance so the
  30 s cooldown is honoured across turns. Never acknowledge a fast
  local-skill reply.

### 6.3 `docs/model-selection.md` — record the catalog

Add a short section pointing at `peter/model_catalog_2026.py` and
this document, noting that all catalog sizes are reported (not
measured) and that no 2026 model has been run on Peter yet.

## 7. Sources

All read 8 Dec 2026. "Fetched" means the page text was read in
full; otherwise the claim comes from the search result's snippet
and is labelled as reported by that source.

* Small models: https://dev.to/jaipalsingh/15-best-lightweight-language-models-worth-running-in-2026-297g
* Small models ranking: https://www.thetoollib.com/rankings/best-small-language-models/
* Phone models + constraints: https://www.quidproquo.cc/posts/ai/2026-03-31-mobile-small-models-en/
* Phone LLM guide: https://freakyjolly.com/run-llm-on-phone/
* TTS guide (**fetched**): https://www.assemblyai.com/blog/free-open-source-text-to-speech
* TTS roundups: https://ondalabs.app/blog/best-open-source-tts-models, https://www.bitdoze.com/best-open-source-tts/, https://webdiga.com/local-text-to-speech-models/
* STT guide: https://www.assemblyai.com/blog/top-open-source-stt-options-for-voice-applications
* Offline STT: https://diyai.io/ai-tools/speech-to-text/offline-speech-to-text/, https://youcanvibecode.com/guides/offline-tts/stt-guide, https://www.irurueta.com/ai/hugging-face/speech-models.html
* Assistants 2026: https://danielshanklin.com/stateofvoiceassistants/reports/2026-07.html, https://basicsof.ai/article/voice-assistants, https://memeburn.com/best-ai-voice-assistant/, https://groovetechnology.com/blog/artificial-intelligence/ai-voice-assistant/
* Open realtime stack: https://llmbook.icsgen-ai.org/part-8-conversational-ai-with-llms/module-39-voice-realtime-multimodal/section-39.5.html, https://www.aivoicebase.com/blog/open-source-models-for-voice-agents
* Benchmarks: https://arxiv.org/html/2402.07729v2/ (AIR-Bench), https://www.edgechat.ai/air-bench, https://voxbooster.com/blog/speech-language-model-spoken-qa-benchmark-statistics-2026/ (VoiceBench + tau-Voice figures as reported there)
* Peter's own state: `PETER_60_ROADMAP.md` §§1, 7, 8; `docs/comparison.md`; `docs/multilingual.md` §11; `peter/model_selector.py`; `peter/voice/{tts,latency,bargein,pipeline,endpointing}.py`.
