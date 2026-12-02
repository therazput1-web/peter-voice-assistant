# PETER 5.0 — Latency Measurement Report (Phase 1, item 1.9)

**Date:** 1 December 2026
**Harness:** `evals/latency/measure_latency.py`
**Raw data:** `evals/latency/reports/latency-2026-12-01-182405.json`
**Status of item 1.9:** PARTIAL — per-component VM latency measured honestly
below. Voice first-audio / P95 on a real device is **NOT measured here**
and stays **BLOCKED**, not claimed.

## Verdict up front

The 5.0 brief targets (first audio <1 s, P95 total <2 s) are **not met**
on this VM for LLM replies, and no number below claims otherwise.

- A **local-skill** voice turn fits inside 1 s on this VM
  (STT ~127 ms + local reply ~1 ms + TTS first chunk ~448 ms ≈ 0.6 s).
- An **LLM** voice turn does not: model inference alone is ~2.9 s median
  (P95 5.2 s), so STT + inference + TTS first chunk is ~3.5 s median.
- The LLM-path end-to-end total (n=3) is 6.6 s / 18.4 s / 66.1 s —
  every sample over the 2 s P95 target.

## Hardware context (applies to every number below)

- Shared-CPU Linux VM: AMD EPYC 9D64, 4 logical CPUs visible,
  **1.5 vCPU share**, ~8 GB RAM, no microphone, no speaker, no GPU.
- Python 3.12.3, test venv `/home/hatch/workspace/peter-test-venv/bin/python`.
- All numbers are wall-clock (`time.monotonic`) on this VM only.
  They are a VM baseline, not a laptop or phone result: a laptop with
  a full CPU, or a phone, will measure differently.
- Contention note: a parallel worker ran a pytest batch during the
  first (discarded) run; the reported run ran with no other heavy job
  observed. Shared-CPU timing is noisy by nature — treat the medians
  as order-of-magnitude, not as exact device predictions.

## What was measured (and how)

| Component | Method (real components, no fakes) | n |
|---|---|---|
| Inference | Real GGUF `qwen2.5-1.5b-instruct-q4_k_m.gguf` (1,065.6 MB) via `peter.llm.LocalLLM`, one short question per sample, `max_tokens=32`, temperature 0.0. Model load timed separately, not included. | 20 |
| STT | Real Vosk `vosk-model-small-hi-0.22` via `peter.offline.OfflineRecognizer`. No microphone in the VM, so the audio is real Piper-synthesised Hindi speech decoded through the production recogniser. Fixtures resampled to 16 kHz first (see methodology note). | 20 (5 sentences × 4) |
| TTS | Real Piper `hi_IN-pratham-medium.onnx` via `peter.piper_tts.PiperSpeaker`: total synthesis per sentence, plus time-to-first-audio-chunk (raw `synthesize` generator, stopped at the first chunk). | 20 (5 sentences × 4) |
| Total, local | End-to-end text-mode `Assistant.handle` for the 6 local-skill commands in `peter.latency.BENCHMARK_COMMANDS`, via `peter.latency.run_benchmark`, LLM disabled. | 30 (6 × 5 rounds) |
| Total, LLM | End-to-end text-mode `Assistant.handle` for prompts verified to reach the LLM (`_last_llm_ms > 0`), after one warm-up call that absorbs one-off loads (reported separately, not counted). | 3 |

## Measured results

All times in milliseconds. p95 uses the nearest-rank convention, the
same as `evals/benchmarks/run_benchmark.py`.

### Inference (GGUF Qwen2.5-1.5B Q4_K_M, max_tokens=32)

| n | min | median (p50) | mean | p95 | max |
|---|---|---|---|---|---|
| 20 | 1,487.1 | **2,900.4** | 2,941.1 | **5,205.3** | 5,205.3 |

- Model load (one-off, not in the samples): 1,930.0 ms.
- All 20 samples produced a reply.
- Gap: median 2.9 s already exceeds the 2 s P95 total target on its
  own, before STT or TTS are added. Inference is the bottleneck for
  every LLM voice turn on this VM.

### STT (Vosk small Hindi, 16 kHz, ~1.2–2.0 s of speech per sample)

| n | min | median (p50) | mean | p95 | max |
|---|---|---|---|---|---|
| 20 | 78.0 | **127.4** | 175.7 | **613.9** | 613.9 |

- Real-time factor (decode ms / audio ms): 0.08–0.38 for warmed-up
  decodes — the recogniser runs well faster than real time.
- The max (613.9 ms) is the first decode after model load (cold);
  warmed-up decodes are 78–477 ms.
- Transcription check (not a latency claim, but it validates that the
  decode measured something real): all 5 fixtures transcribed
  correctly, 20/20 decodes non-empty, e.g. "नमस्ते, आप कैसे हैं?" →
  "नमस्ते आप कैसे हैं" (punctuation aside).
- Gap: median 127 ms is inside the 500 ms per-stage engineering
  target (`peter/voice/latency.py` STT_DECODE_MS). STT is not the
  bottleneck.

### TTS (Piper Hindi, short sentences)

| | n | min | median (p50) | mean | p95 | max |
|---|---|---|---|---|---|---|
| Total synthesis | 20 | 208.5 | **449.9** | 432.3 | **724.8** | 724.8 |
| Time to first chunk | 20 | 203.2 | **447.5** | 443.7 | **612.2** | 612.2 |

- First chunk ≈ total because the sentences are short; Piper's first
  chunk arrives only once most of the sentence is synthesised.
- Gap: first-chunk median 447.5 ms is inside the brief's 1 s first-audio
  target but **over** the 300 ms engineering budget
  (`peter/voice/latency.py` FIRST_AUDIO_MS). TTS alone does not break
  the 1 s target; it leaves only ~550 ms for everything before it.

### Total, local path (text-mode, no LLM)

| n | min | median (p50) | mean | p95 | max |
|---|---|---|---|---|---|
| 30 | 0.6 | **1.0** | 9.8 | **11.5** | 209.9 |

- 0 of 30 over the 2,000 ms local-skill budget.
- Consistent with the Phase 0 baseline (median 1.8 ms across the
  205-prompt benchmark, which mixes local and LLM paths).
- A local-skill voice turn on this VM: STT ~127 ms + reply ~1 ms +
  TTS first chunk ~448 ms ≈ **0.6 s median** — inside the 1 s
  first-audio target. (Estimated by adding stage medians, not measured
  as one voice turn: there is no microphone/audio pipeline in the VM.)

### Total, LLM path (text-mode, verified LLM prompts)

| Prompt | Total | LLM stage | Route |
|---|---|---|---|
| why is the sky blue (warm-up, not counted) | 9,736.0 | 7,367.4 | — |
| what is the difference between a virus and a bacterium | 66,052.9 | 12,991.0 | 0.7 |
| what causes rain | 6,615.5 | 5,451.2 | 0.3 |
| why do we dream | 18,377.7 | 17,282.4 | 0.3 |

Summary (n=3): min 6,615.5, **median 18,377.7**, mean 30,348.7,
p95 66,052.9, max 66,052.9. (With n=3, nearest-rank p95 is the max;
the p95 is not meaningful at this sample count — the three values
themselves are the result.)

- Every sample is over the 2 s P95 target, by 3×–33×.
- **Unexplained overhead, reported not hidden:** the
  virus/bacterium turn took 66.1 s total with only 13.0 s in the LLM
  stage — ~53 s in non-LLM stages. The same prompt showed the same
  pattern in the first run (85.0 s total, 18.5 s LLM). The likely
  cause is a one-off retrieval/embedding-model load on that path
  (an embedding-model load was observed in the logs during that
  turn), but that is not proven — it needs stage tracing, not a
  guess. It is recorded here as an open question, not as a fact.
- Two candidate prompts were answered by local skills, not the LLM
  ("explain why the moon changes shape", 25.8 ms; "describe how a
  computer works in simple words", 22.5 ms). They are listed in the
  raw report as `not_llm_path` and excluded — counting them would
  have faked a ~26 ms "LLM-path" median.

## Gap vs the brief targets

| Brief target | Measured | Met? |
|---|---|---|
| First audio <1 s (local skill) | ~0.6 s estimated from stage medians (VM) | Yes, on this VM (estimated, not one measured turn) |
| First audio <1 s (LLM reply) | ~3.5 s estimated (127 + 2,900 + 448 ms medians) | **No** |
| P95 total <2 s (local path) | P95 11.5 ms (n=30) | Yes |
| P95 total <2 s (LLM path) | All 3 samples 6.6–66.1 s | **No** |
| TTS first chunk <300 ms (engineering budget) | Median 447.5 ms, p95 612.2 ms | **No** |
| STT decode <500 ms (engineering budget) | Median 127.4 ms, p95 613.9 ms (cold first decode) | Median yes; p95 no (cold start) |

## What was NOT measured (stays BLOCKED, not claimed)

- **Voice first-audio / P95 on a real device.** There is no
  microphone, speaker, or real device in this VM. The numbers above
  are per-component VM measurements plus arithmetic on stage medians;
  no end-to-end voice turn (mic → reply → speaker) was measured.
- **Wake-word, VAD endpointing, audio playback, battery, RAM/CPU on
  device.** Not measured here.
- **STT accuracy on real human speech.** The STT numbers are decode
  latency on clean synthesised speech; the small Hindi model may be
  slower or less accurate on noisy real speech.
- **Streaming / first-sentence latency.** Inference was measured as
  whole replies (`max_tokens=32`); time-to-first-token was not
  measured.

## Methodology notes (including the mistakes)

- **Discarded first run (1 Dec 2026, ~18:15 UTC).** Its STT numbers
  are not reported as results: the fixtures were fed to the 16 kHz
  recogniser at their native 22,050 Hz, which garbled every
  transcription ("नमस्ते, आप कैसे हैं?" → "मोस्ट ऑपरेशन हैं") and
  inflated decode times (median 743 ms). The harness now resamples
  fixtures to 16 kHz first; transcriptions are correct and decode is
  ~6× faster. The discarded run's inference/TTS/local numbers were
  in the same range as the reported run and are not relied on.
- **Discarded first total-LLM median.** The first run counted 5
  prompts as "LLM path" without checking; 3 were answered by local
  skills in 3–64 ms, producing a meaningless 63.9 ms median. The
  harness now verifies `_last_llm_ms > 0` per prompt, warms up first,
  and reports non-LLM prompts separately.
- **Sample counts.** Inference/STT/TTS have n=20 each; local total
  n=30; LLM total n=3 (each sample is a full generation on a shared
  CPU; more samples would be better, and the n=3 is stated wherever
  the number is used).
- **Benchmark prompts untouched.** Nothing in
  `evals/benchmarks/prompts.json` or the scoring was modified; the
  harness uses its own fixed probe prompts.

## Phase 4 addendum (2 Dec 2026, item 4.3) — what was measured, what was not, and how to measure it on a device

### Verified numbers (checked against the raw report, not copied from memory)

Every figure in the table below was re-checked on 2 Dec 2026 against
`evals/latency/reports/latency-2026-12-01-182405.json`. The doc above
matches the raw report exactly.

| Component | n | Median (p50) | p95 | Notes |
|---|---|---|---|---|
| STT decode (real Vosk small Hindi, 16 kHz, synthesised Hindi speech) | 20 | **127.4 ms** | 613.9 ms (cold first decode) | Real-time factor 0.08–0.38 warmed up |
| Inference (real GGUF Qwen2.5-1.5B Q4_K_M, `max_tokens=32`, temp 0.0) | 20 | **2,900.4 ms** | 5,205.3 ms | Model load 1,930.0 ms, one-off, excluded |
| TTS total synthesis (real Piper `hi_IN-pratham-medium`) | 20 | **449.9 ms** | 724.8 ms | — |
| TTS time to first chunk | 20 | **447.5 ms** | 612.2 ms | First chunk ≈ total on short sentences |
| Total, local path (text-mode `Assistant.handle`, LLM disabled) | 30 | **1.0 ms** | 11.5 ms | 0/30 over the 2,000 ms budget |
| Total, LLM path (text-mode, verified `_last_llm_ms > 0`) | 3 | **18,377.7 ms** | 66,052.9 ms (n=3, so p95 = max) | Samples 6,615.5 / 18,377.7 / 66,052.9 ms |

How they were measured: wall-clock (`time.monotonic`) on the shared-CPU
Linux VM described in "Hardware context" above, via
`evals/latency/measure_latency.py` (20 samples per component, 30 local
totals, 3 LLM totals after one warm-up). The STT audio was real
Piper-synthesised Hindi speech decoded through the production
recogniser — clean synthetic speech, not noisy human speech. The
local-skill voice-turn figure (~0.6 s) is arithmetic on stage medians,
not one measured voice turn: no end-to-end voice turn (mic → reply →
speaker) was measured in the VM.

### Exactly what is NOT measured (no number exists — do not quote one)

| Dimension | State | Why it is unmeasured |
|---|---|---|
| Battery drain (per session / per turn) | **Not measured** | No battery sensor on the VM; every benchmark report records `battery: {available: false}`. |
| RAM usage on device (peak / steady-state) | **Not measured** | No device run exists. VM memory (~8 GB) is not a phone figure. |
| CPU / GPU utilisation on device | **Not measured** | No device run exists; the VM has no GPU and a shared 1.5 vCPU slice. |
| Offline success rate (no-network task completion) | **Not measured as a rate** | The benchmark has an `offline` category (30 prompts, text mode, VM), but no on-device run with the network actually off has been done, so no offline success rate on a device exists. |
| Crash-free rate / stability on device | **Not measured** | No device run exists; no crash log from a real phone exists. Any "crash-free %" would be invented. |
| Voice first-audio / P95 total on a real device | **Not measured** | No microphone, speaker, or real device in the VM (see "What was NOT measured" above). |
| Wake-word detection / false-trigger rate on device | **Not measured** | Needs a real device in a real room; the hotword model is TTS-trained and known to false-trigger (see known limits). |
| STT accuracy on real human speech (WER) | **Not measured** | STT was timed on clean synthesised speech only; accuracy on noisy real speech is unknown. |
| Time-to-first-token (streaming inference) | **Not measured** | Inference was measured as whole replies only. |

### Device measurement protocol (for when a device exists)

Blocked until the user provides a real device (Android phone; see
`docs/device-testing.md` and `docs/benchmarks/comparison-protocol.md`
§5). No step below may be run in the VM and reported as a device result.

**Setup (record everything; a device result without its setup is not
publishable):**

1. Device model, Android version, Peter version (5.0.0) and install
   source (APK build / Termux), model file present
   (`qwen2.5-1.5b-instruct-q4_k_m.gguf`, 1,065.6 MB) and its location.
2. Battery: start at a known charge (ideally 100% or a recorded level),
   charger unplugged, battery-saver off, screen brightness fixed and
   recorded.
3. Network: record Wi-Fi/mobile, and run the offline leg with the
   network actually off (airplane mode), not merely "no network
   expected".
4. Close other apps; record what was running. Note ambient temperature
   if the phone feels warm — thermal throttling changes every number.

**Tools (Android, no root assumed):**

- Battery: Android Settings → Battery → per-app usage, or
  `adb shell dumpsys batterystats` before and after a session; record
  whole-device drain for the session, never attribute a sub-percent
  to Peter without instrumentation (comparison-protocol §4).
- RAM/CPU: `adb shell dumpsys meminfo <peter-package>` for PSS at
  start, mid-session, and end; `adb shell top -n 1 -p <pid>` or
  Android Studio Profiler for CPU % during a voice turn. Record peak
  PSS and median CPU during inference.
- Latency: same stage timers as the VM harness (`peter/latency.py`
  budgets and `StageTimer`), plus a stopwatch for the human-observable
  turn: end of spoken prompt → first audible reply (first audio),
  and end of spoken prompt → reply complete (total). Use the same
  prompts as the text benchmark where possible, voice mode, 3 runs
  per prompt, median reported.
- Offline success: run the 30 `offline`-category prompts with airplane
  mode on; pass/fail under the same scoring modes as the benchmark.
  Report the rate (x/30) and the failures verbatim.
- Crash-free: run a fixed session script (e.g. the 205-prompt set in
  voice mode, or a 1-hour mixed-use session) and record every crash,
  freeze (>10 s without a reply), and forced restart with its prompt
  and log. Crash-free rate = sessions completed without a crash /
  sessions run; with fewer than 10 sessions, report the raw counts,
  not a percentage.

**What to record per run:** the setup block above, per-prompt stage
latencies and pass/fail, battery % before/after with elapsed time,
peak/median PSS, median CPU during inference, offline rate, crash log.
File the raw report under `evals/latency/reports/` with the same
environment-block convention as the VM reports, and summarise it here
with the device named — never merge VM and device numbers into one
figure.

### Status verdict

**4.3 — PARTIAL.** Text-mode per-component latency is measured honestly
on the VM and verified against the raw report (table above). Battery,
RAM, CPU/GPU, offline success, and crash-free on a device are NOT
measured, and no device number is claimed. The protocol above is ready;
measurement itself is blocked on a real device.

## Code changes (this work)

- `peter/latency.py`: added `summarize_latencies` (n/min/median/mean/
  p95/max, empty input reports no samples, never zero),
  `percentile_ms` (nearest-rank, same convention as the benchmark
  harness), `get_budgets` (configurable per-run budget overrides;
  module `BUDGETS` never mutated), `check_budgets(stages, budgets=…)`,
  warning-only `check_budgets_warnings` (never raises, never fails
  a run), and `VOICE_TARGETS_MS` (brief targets as reporting
  references, explicitly not CI gates).
- `evals/latency/measure_latency.py`: the harness (new).
- `tests/test_latency.py`: 17 regression tests — statistics behaviour,
  budget configuration, warning-only checks, `StageTimer`. No test
  asserts an absolute wall-clock threshold, so CI cannot fail for
  shared-CPU slowness.
- Tests: `pytest tests/test_latency.py tests/test_benchmark.py
  tests/test_p4_latency.py` — 51 passed. `ruff check` clean on all
  touched files.
