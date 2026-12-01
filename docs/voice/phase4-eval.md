# Phase 4 Voice Intelligence — evaluation (1 Dec 2026)

Measured in this VM (Python 3.12.3, sherpa-onnx 2.0.3, no AVX2,
CPU loaded) on 5 clean gTTS Hindi phrases (10.2 s total) plus the
wake-word clip set. **VM numbers are not phone numbers** — re-measure
on the phone and on real voice before any ship decision. Full machine
report: `evals/reports/voice-phase4-2026-12-01.json`. Reproduce with
`python scripts/eval_voice_phase4.py` (stages: `wake stt noise piper
endpoint`).

## 1. Wake word — shipped model DOES NOT SHIP

Shipped model `models/hey-peter.onnx` (TTS-trained, threshold 0.7),
10 positive / 16 negative gTTS clips (6 of the negatives are
"peter pan" confusables). These are TTS clips — the model's home
turf — so failing here means failing on real voice too.

| Metric | Measured | Ship bar | Verdict |
|---|---|---|---|
| TPR (positives heard) | 1.00 | ≥ 0.90 | pass |
| FAR (negatives triggered) | 0.38 | ≤ 0.05 | **fail** |
| "peter pan" false-trigger | 0.83 | < 0.50 | **fail** |

Worst negatives scored 0.99–1.00 (peter-pan-02/03/06), 0.97
(peter-pan-01), 0.92 (neg-01 "Set a timer"). The second-stage
verifier (`peter/voice/verifier.py`) is wired into the wake path and
refuses silence / short windows, but it cannot fix a detector that
scores "Peter Pan" at 0.99. **Retrain is blocked on the user's voice
recordings (B3)** — harness + checklist exist
(`peter/voice/retrain.py`, `docs/hotword-retrain-checklist.md`);
do not claim a retrained model exists.

## 2. STT — sherpa + IndicConformer int8 is the default

| Engine | WER (5 phrases) | RTF | Load | Peak RSS | Verdict |
|---|---|---|---|---|---|
| sherpa IndicConformer int8 (whole) | **0.00** | 0.098 | 1.94 s | 466 MB | **default** |
| sherpa IndicConformer int8 (VAD-chunked) | **0.00** | — | — | — | same accuracy |
| Vosk small-hi (incumbent) | 0.05 | — | — | — | baseline, kept as fallback |
| SraVaani chunked (streaming candidate) | 0.667 | 0.212 | 4.08 s | 1,417 MB | **not adopted** |

SraVaani per phrase: p01 0.333, p02 0.8, p03 0.2, p04 1.0, p05 1.0.
Its output is script-mixed (Devanagari 0.286 / Arabic 0.714) for Hindi
input — the same finding as Stream B (whole-clip WER 0.637). The
chunked-feeding recipe was finally measured (Stream B could not run
it): the decoder advances ~112 frames per decode and needs a
121-frame lookahead, so the first decode needs **≥ 1.5 s of audio**
and partials arrive roughly **every 1.2 s** — and decoding too early
**aborts the whole process** (SIGABRT) in the C++ layer. The engine
now gates every decode on that invariant
(`peter/voice/stt.py`: `SRAVAANI_DECODE_BLOCK_FRAMES`,
`SRAVAANI_LOOKAHEAD_FRAMES`); short utterances are silence-padded
to 1.5 s and the final flush is skipped when the invariant does not
hold (the last partial stands). Reported first-partial 309–480 ms
is wall time with pre-recorded audio fed instantly; **live
first-partial is ~1.5 s of audio + ~0.35 s decode ≈ 1.85 s**.
whisper.cpp was not adopted, on the Stream B evidence.

## 3. Noise — white-noise proxy, not traffic/crowds

WER at SNR, 5 phrases, deterministic-seed white noise added:

| Engine | clean | 20 dB | 10 dB | 5 dB |
|---|---|---|---|---|
| sherpa IndicConformer | 0.00 | 0.20 | 0.00 | 0.04 |
| Vosk small-hi | 0.05 | 0.05 | 0.25 | 0.53 |

Sherpa holds up well under white noise; Vosk degrades fast below
10 dB. Two honest limits: 5 phrases is a tiny sample (one wrong word
swings WER by ~0.2), and **white noise is not traffic or crowds** —
real traffic/crowd re-measurement is on the phone checklist
(`docs/voice/phase4.md` §6). No real noise-cancellation is claimed:
the "background noise cancellation" item is VAD endpointing tuning
plus the engine's own robustness, not a denoiser.

## 4. TTS first audio — 300 ms budget (2E.28) NOT met on this VM

Piper Hindi voice `hi_IN-pratham-medium` (63 MB ONNX):

| Run | First audio | Notes |
|---|---|---|
| cold (first turn) | 1,647 ms | includes ~1,486 ms model load |
| warm, 20-char sentence | 533 ms | synthesis only |
| warm, 44-char sentence | 783 ms | synthesis only |

Direct profiling: `PiperVoice.load` 1,486 ms; synthesis alone 309 ms
(7 chars), 405 ms (20 chars), 879 ms (40 chars). **Even warm
synthesis of a normal sentence exceeds the 300 ms budget on this VM**
(no AVX2, loaded CPU). Shipped mitigations: the voice is warmed
while waiting for the wake word (so the first turn does not pay the
load), and replies stream sentence-by-sentence so the first sentence
is heard while the rest synthesises. The budget may be met on the
phone (ARM NEON, quiet CPU) — re-measure there; do not claim it
here.

## 5. Response start — 1 s budget (1C.3) NOT met on the measured turns

Two end-to-end voice turns (`main.py voice talk`, scratch Hindi
wavs): response start 2,641 ms and 4,094 ms. Breakdown on the
measured turns: STT decode 412–500 ms, agent 173–180 ms, the rest is
Piper (cold load + synthesis). STT and the agent are inside budget;
TTS is the bottleneck. On a warm session with short replies the
start could approach 1 s — measure it on the phone, do not assume it.

## 6. Endpointing — tuned defaults, robustness gain not speed

`TunedSegmenter` (silence_after_speech 1.2 s + 300 ms hangover,
min-speech 300 ms): ends 1.5 s after last speech — the *same total*
as the old 1.5 s default. A 0.8 s mid-sentence pause does **not** cut
the segment; a 100 ms noise blip is correctly rejected as no-speech.
The gain is robustness (pauses don't cut, blips don't start), not
speed — an earlier "~0.3 s faster" claim was wrong and was fixed in
the module docstring.

## 7. What was NOT measured here

- Real human voice (all STT/wake clips are gTTS).
- Real traffic/crowd noise (white-noise proxy only).
- Any number on the phone (all figures VM-only).
- Marathi / Tamil / Bengali models (files exist upstream, ~659 MB
  each, model-card WERs 11.5–18.1% — not downloaded, not measured).
- Bhojpuri TTS: no on-device voice could be verified
  (MMS-TTS bho still HTTP 401, re-checked 1 Dec 2026; Piper and
  eSpeak NG have none). The shipped fallback is the Hindi voice,
  labelled as such — never presented as real Bhojpuri
  (`peter/voice/bhojpuri.py`).
