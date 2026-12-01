# Streaming STT evaluation — sherpa-onnx vs whisper.cpp (PETER 4.0, Phase 4 prep)

**Evaluated 30 Nov 2026, in this VM. All numbers below are measured,
not quoted from model cards — except where a model card is cited as a
model card.** The test set is small (5 phrases) and clean (gTTS Hindi,
16 kHz mono), so treat WER as a smoke signal, not a benchmark. The
speed numbers are specific to this VM and must be re-measured on the
phone before any ship decision.

## Method

- **Test audio:** 5 Hindi phrases recorded with gTTS (`hi`), converted
  to 16 kHz mono WAV with ffmpeg: "समय क्या है", "आज का मौसम कैसा है",
  "मुझे एक टाइमर लगाना है", "कल मेरी परीक्षा है",
  "मेरा होमवर्क याद दिलाना" (1.4–2.5 s each, 10.2 s total).
  Clean TTS audio, no noise, no accent variation, no real voice.
  Real-user accuracy will be worse than this.
- **Metric:** word error rate (WER) against the known phrase, and
  real-time factor (RTF = wall time / audio duration; < 1.0 means
  faster than real time). "First-result latency" is the time from
  audio start to the first partial transcript.
- **VM (the big caveat):** 4 shared vCPUs (1.5 CPU share), ~8 GB RAM,
  **no AVX/AVX2/FMA in `/proc/cpuinfo`** (only up to SSE2), and the
  machine was heavily loaded by parallel work during these runs
  (load average 6–16). Anything CPU-bound measured here is a
  worst case for this VM, not for a modern phone (ARM NEON) or laptop.
- **Versions:** `sherpa-onnx` 2.0.3 (pip), `whisper.cpp` commit
  `b028db2` (built from source, Release, `-march=native`, OpenMP on,
  no BLAS — CMake found no BLAS library).
- **Scratch (not in the repo):** eval scripts, models and audio at
  `~/workspace/peter-voice-scratch/stt-eval/`
  (`eval_sherpa.py`, `eval_sravaani.py`, `eval_sravaani2.py`,
  `eval_whisper.py`, `hindi/*.wav`).

## Results

| Engine + model | Size | Mean WER (n=5) | RTF | Load time | Peak RSS |
|---|---|---|---|---|---|
| sherpa-onnx + IndicConformer Hindi int8-matmul (offline CTC) | 197.7 MB | **0.00** (5/5 exact) | **0.066** | 2.07 s | 338 MB |
| sherpa-onnx + SraVaani streaming CTC (`model-la13.onnx`, int8) | 658.7 MB | 0.637 | 2.48 | 32.9 s | 769 MB |
| whisper.cpp + ggml-tiny | 77.7 MB | 1.08 | 15.2 | — | — |
| whisper.cpp + ggml-small | 487.6 MB | 0.267 | 67.6 | — | — |

### 1. sherpa-onnx + IndicConformer Hindi int8 — best measured option

- Model: `ngiftsun/indicconformer-hi-int8-sherpa`
  (`model.int8-matmul.onnx`, 197.7 MB) — a quantised copy of
  AI4Bharat's IndicConformer Hindi (~120M params, CTC head), MIT
  licensed upstream. Run with `OfflineRecognizer.from_nemo_ctc`,
  2 threads.
- **WER 0.00:** all 5 phrases transcribed exactly, including
  "मुझे एक टाइमर लगाना है". (Clean TTS, n=5 — do not over-read this;
  the model card's own Hindi WER on synthetic dialogues is 16%.)
- **RTF 0.066:** ~0.13 s to decode a ~2 s clip. Even on this weak VM
  it is 15× faster than real time.
- **Load 2.07 s, peak RSS 338 MB.** Fits comfortably in the 6 GB
  phone budget.
- **Limitation: it is NOT streaming.** This is an offline CTC model:
  it decodes a whole utterance at once. For live use it needs a VAD
  plus periodic re-decoding of the current speech segment (the model
  card says exactly this). That is a solved pattern, not a blocker —
  Peter already has a VAD (`peter/vad.py`).

### 2. sherpa-onnx + SraVaani streaming — the streaming candidate, but weaker here

- Model: `mobilebytesensei/betterflow-sravaani-streaming-onnx`
  (`model-la13.onnx`, 658.7 MB int8) — an ONNX export of
  ARTPARK-IISc's SraVaani-0.5-live, built to load in
  `sherpa_onnx.OnlineRecognizer`. Run with
  `OnlineRecognizer.from_nemo_ctc(..., feature_dim=128)`, 2 threads.
- **WER 0.637 on this set** — clearly worse than IndicConformer.
  Failure modes observed: it **mixes Devanagari and Urdu/Arabic
  script** in one sentence ("समय क्या ہے", "कल मेरी परीक्षा है" →
  "کل میری پریشھا ہے"), drops words ("है" missing in p03), and
  doubles consonants ("टाइममर"). The model card warns it
  code-switches (~75–85% own-script share) and reports **WER 29.6%**
  on its own 50-clip Hindi set with its exact recipe — my 63.7% is
  worse, on a different (tiny, gTTS) set and with whole-clip feeding
  instead of its chunked recipe, so the two numbers are not directly
  comparable. Either way, on the evidence here it is not the accuracy
  leader.
- **RTF 2.48** (slower than real time in this VM) and **load
  32.9 s** — both inflated by VM contention, but the load time is
  still a real cost: a 659 MB model takes a long time to page in.
- **Peak RSS 769 MB** (the card reports 1,536 MB; mine was lower —
  different clip lengths/threads). Still the heaviest option.
- **First-result latency: NOT measured.** Feeding audio in 100 ms
  chunks (the way a live mic loop would) failed with
  `GetFrames:225 0 + 121 > 9` — the model's 121-frame window needs
  more audio buffered before the first decode. Whole-clip feeding
  worked, so the accuracy/RTF numbers above are real, but the
  streaming partial-latency behaviour is **unmeasured** and needs a
  proper chunked evaluation (larger first chunk, then 100 ms steps)
  in Phase 4.

### 3. whisper.cpp + ggml-tiny — unusable for Hindi

- **WER 1.08:** worse than guessing. It transliterates to Roman
  ("Samay kya hai", "Mooji 1 timer lagana hai") or hallucinates
  English ("today's topic is a matter of concern."). Tiny cannot do
  Hindi, full stop.
- **RTF 15.2** (20–44 s wall per ~2 s clip) — 15× slower than real
  time even for the smallest model, on this AVX-less, loaded VM.
- Verdict: do not use tiny for Hindi.

### 4. whisper.cpp + ggml-small — accurate-ish, unusable speed here

- **WER 0.267:** the best whisper result — 2/5 phrases exact, the
  rest near-misses ("समें क्या है", "अजका मोसम कैसा है",
  "मुझे एक तामर लगाना है"). Genuinely usable accuracy for short
  commands, on clean audio.
- **RTF 67.6:** 120–152 s wall per ~2 s clip. That is not a typo:
  whisper.cpp on this VM (no AVX2, load average 8–16 from parallel
  work) is ~60× slower than real time. The model is 487.6 MB and the
  binary built fine — the bottleneck is the CPU, not the build.
  (For scale: a single re-run of one tiny clip took 1m47s wall with
  only 27 s of CPU time — most of the wall time was waiting for a
  scheduled CPU.)
- Verdict: **cannot recommend on this evidence.** The accuracy is
  real, but nothing that takes 2 minutes to transcribe 2 seconds of
  speech can be a voice assistant. Re-measure on the phone (ARM NEON)
  or a quiet laptop before reconsidering — the VM numbers say nothing
  about phone speed.

## Recommendation for Phase 4

1. **Default path: sherpa-onnx + IndicConformer Hindi int8
   (offline CTC) + VAD chunking.** Best measured accuracy (0.00 on
   this set), fastest (RTF 0.066), smallest usable model (198 MB),
   lowest RAM (338 MB), MIT-licensed upstream, and it already runs
   in this VM. The "not streaming" limitation is handled by
   decoding per VAD segment — the pattern the model card itself
   recommends and Peter's existing VAD already supports.
2. **Keep SraVaani as the streaming candidate, not the default.**
   Before it can be chosen: fix the chunked-feeding recipe (first
   chunk ≥ 121 frames, then 100 ms steps), measure first-partial
   latency properly, and re-measure WER on real voice + noisy audio.
   Its script-mixing also needs a post-processing decision (normalise
   Urdu-script output to Devanagari? reject mixed-script results?).
3. **Do not adopt whisper.cpp on this evidence.** If Phase 4 wants
   to revisit it, the test must run on the actual phone, where NEON
   and a quiet CPU change the speed picture completely — and even
   then, only `small` or larger; `tiny` is disqualified on accuracy.
4. **Re-measure everything on the phone and on real voice** before
   shipping any of this: noisy rooms, the user's accent, Hinglish
   code-mixing, and longer utterances will all move WER up. The
   current numbers are a VM smoke test, not a ship qualification.
5. **Not evaluated here:** the incumbent Vosk offline engine Peter
   already ships. Phase 4 should run the same 5 phrases (plus real
   voice) through Vosk so the new option is compared against what
   users already have, not against nothing.

## What was NOT established

- First-result (partial) latency for any streaming option — the
  SraVaani chunked feed failed (see §2) and whisper.cpp's `stream`
  example was not mic-tested (no microphone in this VM).
- Accuracy on real human voice, noisy audio, or Hinglish.
- Any speed number on the user's phone — all RTF figures are
  VM-only, under heavy load, without AVX2.

## Phase 4 addendum (1 Dec 2026)

The chunked-feeding eval this doc left open is now done — see
`docs/voice/phase4-eval.md` §2 and `docs/voice/phase4.md` §3.
Short version: SraVaani's decoder advances ~112 frames per decode
and needs a 121-frame lookahead, so the first decode needs ≥ 1.5 s
of audio and partials arrive roughly every 1.2 s; decoding too
early aborts the process (SIGABRT). Chunked WER 0.667 (vs 0.637
whole-clip), first partial ≈ 1.5 s of audio + ~0.35 s decode in
live use, script-mixed output (Devanagari 0.286 / Arabic 0.714).
SraVaani stays a candidate, not the default. The default is now
sherpa + IndicConformer int8: WER 0.00 on the same 5 phrases, RTF
0.098. The Vosk comparison this doc asked for is also done
(WER 0.05). The "not evaluated" items above that remain open:
real human voice, real traffic/crowd noise, phone numbers.
