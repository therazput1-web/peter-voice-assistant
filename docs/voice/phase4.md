# Phase 4 Voice Intelligence — architecture and notes (1 Dec 2026)

Measured results live in `docs/voice/phase4-eval.md` (numbers) and
`evals/reports/voice-phase4-2026-12-01.json` (machine report). This
doc is the how-it-works, the budgets, the defaults, and the
phone checklists. Stream B groundwork this builds on:
`docs/voice/stt-evaluation.md`, `docs/voice/bhojpuri-tts.md`,
`docs/voice/retrain-harness.md`.

## 1. The voice path

```
mic / wav file
  → wake word (OpenWakeWord, models/hey-peter.onnx)
  → second-stage verifier (2 s window, refuses silence)   [V3.1]
  → VAD endpointing (TunedSegmenter)                       [V3.6]
  → STT (sherpa IndicConformer int8, VAD-chunked)          [V3.2]
  → Devanagari-aware routing (peter/hinglish.py)           [3C.16]
  → agent loop (Phase 2/3 tools) or legacy skill fallback
  → streaming TTS (Piper, sentence-by-sentence)             [V3.3]
  → barge-in can stop playback mid-sentence                [V3.4]
```

Entry points: `Assistant.voice_pipeline()` builds the pipeline;
`Assistant.handle_voice(pcm)` runs one turn; `main.py voice talk
<wav> [--play]` runs a turn from a file (16 kHz mono 16-bit WAV,
no silent resampling); `main.py voice status` prints backends,
budgets and the honesty notes; `main.py voice retrain` runs the
harness on clip folders. Every turn is timed per stage
(`peter/voice/latency.py`) and traced to `~/.peter/traces.jsonl`
(Phase 1 trace log).

## 2. Latency budgets (`peter/voice/latency.py`)

Two different budgets — do not conflate them (tracker §326):

| Budget | Value | Source | Measured (VM) | Met? |
|---|---|---|---|---|
| response start | ≤ 1,000 ms | 1C.3 | 2,641 / 4,094 ms | **no** (TTS-bound) |
| first audio | ≤ 300 ms | 2E.28 | 533–783 ms warm, 1,647 ms cold | **no** (VM) |

Per-stage engineering budgets: wake 500 ms, endpoint decision
200 ms, STT decode 500 ms, agent (local) 2,000 ms, TTS first chunk
300 ms. `check_voice_budgets()` reports `ok` / `missed` /
`no_audio` per stage; a turn with no audio never reports a fake
"1 ms" first-audio win.

Slow-turn acknowledgements (PETER 6.0 Phase 6) do **not** satisfy
1C.3 (Phase 7 decision, 9 Dec 2026): 1C.3 still measures
end-of-speech → first audio of the real reply, so a turn whose
reply starts at 3,000 ms still reads MISSED even though the user
heard "Checking…" at ~700 ms. That user-heard-something time is
recorded separately as `first_audible_ms` in the turn's stages —
informational only, no budget — so neither number hides the other.

## 3. STT — defaults and candidates (`peter/voice/stt.py`)

- **Default:** sherpa-onnx + IndicConformer Hindi int8
  (`~/.peter/models/indicconformer-hi-int8/`, 198 MB), VAD-chunked
  (`transcribe_segments`), WER 0.00 on the 5-phrase eval, RTF 0.098.
- **Fallback:** Vosk small-hi (`~/.peter/vosk-model-small-hi-0.22/`,
  44 MB), WER 0.05. A pre-existing bug was fixed in Phase 4: Vosk
  used to be chosen for *any* language (an English-configured
  assistant got Hindi STT); the fallback now only fires when the
  Vosk model matches the requested language.
- **Candidate (not default):** SraVaani streaming CTC
  (`~/.peter/models/sravaani-streaming/`, 659 MB). WER 0.667
  chunked, script-mixed output, first partial needs ≥ 1.5 s of
  audio and then every ~1.2 s. Select with `PETER_STT_ENGINE=sravaani`
  for experiments only.
- Config: `stt_engine` (`auto` default; `auto`/`sherpa`/`vosk`/
  `sravaani`), env `PETER_STT_ENGINE`.

## 4. Endpointing — measured defaults (`peter/voice/endpointing.py`)

`EndpointConfig`: aggressiveness 2, silence_after_speech 1.2 s,
hangover 300 ms, min-speech 300 ms, ambient_multiple 4.0,
energy_floor 500, ambient_ms 200. The tuned segmenter forgives
gaps inside speech (hangover) so a 0.8 s pause does not cut a
sentence, and rejects 100 ms noise blips. Same total end latency
as the old 1.5 s default — robustness, not speed.

## 5. What shipped, item by item

- **V3.1 / 3C.13 wake word:** harness wired in
  (`main.py voice retrain`, thresholds TPR ≥ 0.90 / FAR ≤ 0.05 /
  "peter pan" < 0.50); second-stage verifier wired into
  `wait_for_wake_word` (config `wake_verify`, default on). The
  shipped model **fails** the bars (eval §1) — retrain blocked on
  the user's recordings (B3).
- **V3.2 / 3C.14 on-device STT:** sherpa default, Vosk fallback,
  SraVaani candidate with the gated chunked recipe. whisper.cpp
  not adopted (Stream B evidence).
- **V3.3 streaming STT + natural TTS:** `StreamingSpeaker`
  (sentence-by-sentence, `first_audio_ms`), TTS warmup while
  waiting for the wake word, per-stage budgets. Budgets not met
  on this VM — see eval §§4–5.
- **V3.4 / 3C.15 barge-in:** `BargeInController` — sustained
  speech (≥ 400 ms) stops playback cleanly via the shared
  `speech.STOP_SPEAKING` flag; post-interruption audio becomes
  the new query. Tested with fakes; live-mic behaviour needs
  the phone checklist below.
- **V3.5 / 3C.16 noise + endpointing:** tuned endpointing (§4);
  sherpa holds WER ≤ 0.20 at 5–20 dB white noise, Vosk degrades
  to 0.53 at 5 dB. Real traffic/crowd numbers still missing.
- **V3.6 / 3C.17 multilingual:** Hindi (full), English (partial),
  Bhojpuri (partial — Hindi acoustic model, labelled fallback),
  Marathi/Tamil/Bengali groundwork only (registry entries +
  upstream file names + model-card WERs; models not downloaded).
  Devanagari routing fixed in Phase 4: STT transcribes Devanagari
  Hindi, and `peter/hinglish.py` now normalises Devanagari phrases
  and words (mirroring the Roman path) so "समय क्या है" reaches
  the local time skill instead of the on-device LLM.
- **V3.7 / XQ.5 real Bhojpuri TTS:** no verified on-device voice
  (MMS-TTS bho HTTP 401 re-checked 1 Dec 2026). Shipped fallback
  is the Hindi voice, labelled `fallback-hindi-voice` in every
  result (`peter/voice/bhojpuri.py`); a cloud path (Pāṇini) exists
  only behind explicit opt-in + key and makes no network call in
  this phase. Never present Roman-Bhojpuri-via-Hindi as real
  Bhojpuri.
- **3C.13 natural real-time conversation:** voice → agent → spoken
  answer, with per-stage trace latencies; text path unchanged.
- **3C.14 continuation:** `ContinuationSession`, opt-in only
  (`voice_continuation`, default off, env
  `PETER_VOICE_CONTINUATION`), 8 s window, expires.
- **3C.17 context-aware voice:** reuses the Phase 2 context
  (A2.9) — the voice path answers through the same agent loop,
  so conversation context carries over.
- **3C.18 speaker recognition + voice auth:** `peter/voice/auth.py`.
  Voiceprint is a hint only (experimental, threshold 0.70,
  synthetic-voice validation only). `authorize_sensitive()` allows
  a sensitive action **only when a PIN is verified**; the voice
  score is recorded and changes nothing (G12/G13 enforced in
  code: voice alone NEVER authorises financial or highly sensitive
  actions).
- **3C.19 background noise cancellation:** no denoiser is claimed.
  What exists is endpointing tuning + the STT engine's own
  robustness (eval §3). A real denoiser (RNNoise etc.) is future
  work, not shipped.
- **3C.20 low-latency streaming STT/TTS:** streaming speaker +
  budgets + warmup; budgets measured, not met on this VM.

## 6. Phone checklists (the user's job — real device, real voice)

**Re-measure on the phone before any ship decision:**

1. **Wake word, real voice:** record the retrain set per
   `docs/hotword-retrain-checklist.md` (his voice, ≥ 20 positives
   + ≥ 20 negatives, incl. "peter pan" confusables), run
   `main.py voice retrain`, check TPR ≥ 0.90 / FAR ≤ 0.05 /
   "peter pan" < 0.50. Until then the shipped model stays
   DO NOT SHIP.
2. **STT, real voice:** the same 5 Hindi phrases spoken by him,
   plus Hinglish code-mixing and longer utterances; compare sherpa
   vs Vosk WER on the phone.
3. **Noise, real:** traffic (roadside) and crowd (market) recordings
   at a few distances; STT WER per condition, both engines.
4. **Latency, phone:** warm-turn first-audio and response-start
   on the A15 (ARM NEON, quiet CPU) — the 300 ms / 1 s budgets may
   behave very differently there. Record per-stage times from the
   trace log (`~/.peter/traces.jsonl`).
5. **Barge-in, live mic:** interrupt a long reply mid-sentence;
   confirm playback stops cleanly and the new query is handled
   (no double reply, no lost audio).
6. **Bhojpuri:** re-check MMS-TTS bho availability (it was HTTP 401
   on 1 Dec 2026); if it opens, verify a real Bhojpuri voice
   end-to-end before calling V3.7 done.
7. **SraVaani, if revisited:** first-partial latency in live use
   (≈ 1.5 s of audio + decode) and whether its script mixing is
   acceptable for any real use — currently not recommended.

## 7. Limitations (platform-specific, rule 11)

- Everything measured here is VM-only (no AVX2, loaded CPU).
  Phone numbers will differ — probably better for TTS latency,
  unknown for STT.
- Wake-word model is TTS-trained; it false-triggers on
  "Peter Pan" (0.83) and on ordinary commands (0.92 on
  "Set a timer"). Do not rely on it alone; the verifier helps
  only against silence/short windows.
- SraVaani's chunked recipe can abort the process if the
  lookahead invariant is ever broken — the gating is in
  `peter/voice/stt.py`; do not bypass it.
- Piper first audio misses 300 ms on this VM even warm; the
  warmup hides the load, not the synthesis cost.
- Voiceprint is experimental; voice alone authorises nothing.
- Models live in `~/.peter/models/` (never in the repo);
  sherpa 198 MB + SraVaani 659 MB + Vosk 44 MB + Piper 63 MB.
  Voice-mode startup loads the STT + TTS models (~500 MB RAM,
  ~4 s on this VM) — the price of the warmup.

## 8. PETER 4.1, P4 voice slice — speaking rate, SSML, denoiser, Bhojpuri (1 Dec 2026)

Work by the P4 voices worker; tests `tests/test_p4_voices.py`
(24 tests) and `tests/test_p4_denoise.py` (13 tests), all passing.

**Speaking rate (item 106).** Piper exposes no "rate" knob; the
installed piper-tts passes speed as
`SynthesisConfig(length_scale=...)` ("< 1 is faster, > 1 is
slower"). Peter now stores `speech_rate` in voice profiles
(1.0 = normal, clamped to [0.5, 2.0]) and passes
`length_scale = 1/rate`. Measured on the hi_IN voice,
"Namaste, aap kaise hain" (22,050 Hz): rate 1.5 -> 30,464
frames, 1.0 -> 39,936, 0.67 -> 58,112. Wired through
`PiperSpeaker` (constructor + per-call override) and
`StreamingSpeaker.speak_streaming/speak`.

**Accents (item 106).** `piper_tts.list_available_voices()` lists
only voice files actually installed. On 1 Dec 2026 that is
exactly one voice: `hi_IN-pratham-medium` — Hindi (India).
`en_US-lessac-medium` and `en_GB-alan-medium` are named in
`VOICE_NAMES` as download candidates; their files are NOT
installed, so no American/British accent exists to select, and
`add_profile` / `PiperSpeaker(voice_id=...)` reject them with
the installed list. Any other accent needs a voice file first.

**SSML / prosody (item 96).** Verified against the installed
piper-tts: Piper does NOT honour SSML — its phonemiser speaks
the tags as words ("break time", "prosody rate slow",
"emphasis level strong"). So `piper_tts.parse_ssml` handles
tags before Piper sees the text: `<prosody rate="...">` is
honoured per segment (x-slow 1.6 / slow 1.3 / medium 1.0 /
fast 0.8 / x-fast 0.65 as length_scale; `150%` -> 0.667;
`2s`/`500ms` breaks insert real silence, capped at 5 s);
`<emphasis>` is stripped and logged as NOT honoured (Piper
has no emphasis control); unknown tags are stripped and
logged. Measured: `<break time="2s"/>` adds 2,058 ms of frames;
prosody-slow audio is >1.3x prosody-fast; an `<emphasis>`-tagged
sentence is within 25% of the plain words' length (tags add no
spoken words). No second TTS engine was added — Piper is still
the only engine; "natural TTS beyond Piper" remains partial.

**Noise cancellation (item 104).** New `peter/voice/denoise.py`:
spectral subtraction over STFT frames (periodic Hann, 512/256,
reflect-padded to fix an edge blow-up found by measurement),
numpy only, no new dependency. Measured on deterministic test
audio (three sine tones + seeded white noise, 16 kHz, 2 s):
noise-profile mode +8.13 dB @ 5 dB, +8.05 dB @ 10 dB,
+7.63 dB @ 20 dB (5.00 -> 13.13, 10.00 -> 18.05,
20.00 -> 27.63); blind per-frame-median mode +8.68 / +8.64 /
+8.29 dB on the same audio. White-noise-measured only — real
traffic/crowd audio is still unmeasured (items 100-101), and
non-stationary noise is outside what spectral subtraction does.

**Bhojpuri TTS (item 95) — research only, still MISSING.**
`facebook/mms-tts-bho` re-checked 1 Dec 2026: still HTTP 401.
No Piper `bho` voice exists. New downloadable leads, all
unverified (never downloaded, never listened to):
`Harshil748/VoiceAPI-Models` VITS checkpoints `bho_male` /
`bho_female` (most concrete; per-file sizes unchecked, repo
carries an HF "suspicious files" flag); `Vpedux-Vardan/
bhojpuri-f5-tts-v2` (1.35 GB F5-TTS, GPU-class);
`gentleman101/bhojpuri-f5-tts` (IndicF5 LoRA, author states no
native-speaker listening eval yet); `SYSPIN/tts-hifigan-
BhojpuriMale` (vocoder only); `vikash06/bhojpuri_tts`
(SpeechT5, training in progress); `twomuchlabs/sarvavox-
bhojpuri-v1` (docs only, no weights). Full notes in
`peter/voice/bhojpuri.py` (`BHOJPURI_RESEARCH_2026_12_01`).
The fallback stays labelled `fallback-hindi-voice`; nothing
was relabelled as genuine.
