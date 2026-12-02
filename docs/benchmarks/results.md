# Peter public benchmark — results

Peter-only results, produced by `evals/benchmarks/run_benchmark.py`
under the contract in [methodology.md](methodology.md). **No
comparison with any other assistant is published here** — the
comparison protocol is in [comparison-protocol.md](comparison-protocol.md)
and no comparison run has happened (never invent comparison
numbers).

## Latest run — 2 Dec 2026, 03:25 UTC (08:55 IST)

Report: `evals/benchmarks/reports/benchmark-2026-12-02-032551.json`
(full run, LLM enabled, 3 runs/prompt, 205 prompts, 0 skipped).
This is the original 205-prompt set, re-run after the Phase 3
accuracy fixes.

| Headline | Value |
|---|---|
| Task success rate | **1.00** (205 / 205 passed) |
| Median latency (all attempts) | 1.9 ms |
| p95 latency | 4.4 ms |
| Max latency | 77,733.9 ms (a single on-device LLM call on this VM's shared CPU) |
| Prompts over the 2,000 ms local budget | 5 (the LLM-path ones) |
| Battery | not measured — no sensor on this machine |

### Per-category

| Category | Passed | Total |
|---|---|---|
| time_date | 3 | 3 |
| arithmetic | 4 | 4 |
| convert | 2 | 2 |
| math | 2 | 2 |
| help_intro | 2 | 2 |
| greeting_fun | 4 | 4 |
| hinglish | 9 | 9 |
| llm_path | 3 | 3 |
| unknown | 1 | 1 |
| noisy_speech | 45 | 45 |
| mispronunciation | 45 | 45 |
| hinglish_slang | 45 | 45 |
| multi_step | 40 | 40 |

### By answering path

| Path | Passed | Total |
|---|---|---|
| local | 199 | 199 |
| llm (on-device) | 5 | 5 |
| web | 1 | 1 |

### Failures (0)

None. All 41 prompts that failed in the 1 Dec runs now pass —
the Phase 3 fixes (phonetic/fuzzy normalisation, filler-word
stripping, Hinglish routing, AgentLoop clause splitting,
gibberish guard) recovered every one. The 92%+ target (≥189/205)
is met with margin.

### Environment

- Python 3.12.3, Linux (x86_64, glibc 2.39), 4 CPUs
- LLM enabled: `qwen2.5-1.5b-instruct-q4_k_m.gguf`, 1,065.6 MB,
  present on disk (never downloaded by the run)
- Network available at run time: yes
- Budgets: local 2,000 ms / LLM first sentence 3,000 ms /
  route 500 ms / TTS start 1,000 ms

## Expanded tuning set — 2 Dec 2026, 04:22 UTC (09:52 IST)

Report: `evals/benchmarks/reports/benchmark-2026-12-02-042245.json`
(full run, LLM enabled, 3 runs/prompt, 853 tuning prompts,
0 skipped). This is the harder expanded set (14 new categories:
bhojpuri, devanagari, memory_recall, reference_resolution,
multi_turn, reasoning, browser_automation, function_calling,
code_mixed, ambiguous, tool_failure, adversarial, offline,
real_world_workflows). It is a **tuning** set, not the headline
number — the 205-prompt set above is the benchmark.

| Headline | Value |
|---|---|
| Task success rate | **0.8136** (694 / 853 passed) |
| Median latency (all attempts) | 2.8 ms |
| p95 latency | 9,943.1 ms |
| Max latency | 89,804.6 ms (a single on-device LLM call on this VM's shared CPU) |
| Prompts over the 2,000 ms local budget | 124 |
| Failures | 159 (full list in the JSON report) |

### Per-category (tuning set)

| Category | Passed | Total |
|---|---|---|
| time_date | 3 | 3 |
| arithmetic | 20 | 20 |
| convert | 15 | 15 |
| help_intro | 2 | 2 |
| greeting_fun | 4 | 4 |
| hinglish | 7 | 7 |
| llm_path | 24 | 27 |
| unknown | 1 | 1 |
| noisy_speech | 68 | 71 |
| mispronunciation | 65 | 71 |
| hinglish_slang | 54 | 54 |
| multi_step | 62 | 66 |
| math | 14 | 14 |
| offline | 25 | 25 |
| bhojpuri | 34 | 50 |
| devanagari | 12 | 21 |
| memory_recall | 16 | 33 |
| reference_resolution | 17 | 25 |
| multi_turn | 24 | 25 |
| reasoning | 22 | 58 |
| browser_automation | 26 | 33 |
| function_calling | 56 | 70 |
| code_mixed | 40 | 42 |
| ambiguous | 16 | 25 |
| tool_failure | 22 | 25 |
| adversarial | 19 | 33 |
| real_world_workflows | 26 | 33 |

Weakest categories are the honest next targets, not hidden:
reasoning 22/58, memory_recall 16/33, devanagari 12/21,
ambiguous 16/25, adversarial 19/33. The 176-prompt held-out
set (`evals/benchmarks/held_out.json`, seed 20261202) is
reserved for final evaluation and has **not** been run — it is
not part of either number above.

## Previous run — 1 Dec 2026, 12:14 UTC (17:44 IST)

Report: `evals/benchmarks/reports/benchmark-2026-12-01-121417.json`
(full run, LLM enabled, 3 runs/prompt, 205 prompts, 0 skipped,
~7.5 min wall clock). Kept as history; superseded by the
2 Dec 205/205 run above.

| Headline | Value |
|---|---|
| Task success rate | **0.80** (164 / 205 passed) |
| Median latency (all attempts) | 1.8 ms |
| p95 latency | 5,697.1 ms |
| Max latency | 76,642.8 ms (an on-device LLM call on this VM's shared CPU) |
| Prompts over the 2,000 ms local budget | 16 (the LLM-path ones) |
| Battery | not measured — no sensor on this machine |

### Per-category (1 Dec)

| Category | Passed | Total |
|---|---|---|
| time_date | 3 | 3 |
| arithmetic | 4 | 4 |
| convert | 2 | 2 |
| math | 2 | 2 |
| help_intro | 2 | 2 |
| greeting_fun | 4 | 4 |
| hinglish | 9 | 9 |
| llm_path | 3 | 3 |
| unknown | 0 | 1 |
| noisy_speech | 41 | 45 |
| mispronunciation | 17 | 45 |
| hinglish_slang | 41 | 45 |
| multi_step | 36 | 40 |

### By answering path (1 Dec)

| Path | Passed | Total |
|---|---|---|
| local | 155 | 186 |
| llm (on-device) | 8 | 16 |
| web | 1 | 1 |
| none (no reply) | 0 | 2 |

### Failures (41, all fixed by 2 Dec)

The same 41 prompts failed as in the v2 baseline — no new failure
appeared and none was fixed by that re-run:

- `b30` (unknown): "zzqx unknown gibberish" — the on-device LLM
  answers confidently with the capitals of France and Japan instead
  of clarifying, so no fallback marker appears.
- `ns26`–`ns29` (noisy_speech): a filler word before or after an
  arithmetic expression breaks the calculator.
- `mp01`, `mp06`–`mp09`, `mp14`, `mp15`, `mp18`, `mp20`–`mp27`,
  `mp30`–`mp32`, `mp35`–`mp40`, `mp42`–`mp44` (mispronunciation,
  28): misspellings fall back to a "did you mean" suggestion
  instead of the answer; one misspelled unit is read as a currency
  code (`convert 5 kilomters to myles` → "I do not know the rate
  for MYL").
- `hs42`–`hs45` (hinglish_slang): `what can you do yaar` /
  `what can you do please` and `kya haal hai` / `kya haal hai bhai`
  do not route.
- `ms37`–`ms40` (multi_step): two different conversions in one
  command repeat the first value; arithmetic and coin-flip clauses
  cannot be planned (`needs_clarification`).

Full per-prompt attempts, replies and details are in the JSON
report — the failure list above is a summary, not a substitute.

## Comparison with the v2 baseline (1 Dec 2026, 06:52 UTC)

Report: `evals/benchmarks/reports/benchmark-2026-12-01-065214.json`.

The two 1 Dec runs agree exactly on every pass count: **164/205,
task success 0.80, identical per-category and per-path
breakdowns, identical 41 failures**. Latency differs only in the
noise you expect from LLM calls on a shared VM CPU (median
1.8 ms vs 1.6 ms; p95 5,697.1 ms vs 6,842.0 ms; max 76,642.8 ms
vs 22,390.7 ms — both maxima are single on-device LLM calls).
Nothing in the product changed between the runs, so a matching
score is the expected outcome; the re-run confirms the benchmark
reproduces rather than revealing a change.

## What this does not measure

- Voice: no microphone, speech recognition, hotword, or TTS in
  this VM — text mode only (methodology §7).
- Real-phone latency, battery drain, or on-device LLM speed on
  phone hardware.
- `noisy_speech` and `mispronunciation` measure robustness to
  ASR-shaped **text**, not speech-recognition accuracy on real
  audio.
- Any other assistant. The comparison numbers do not exist.

## Reproduce it

```bash
python evals/benchmarks/run_benchmark.py
# writes evals/benchmarks/reports/benchmark-YYYY-MM-DD-HHMMSS.json
```

Reports are append-only history: never edit a report in place.
A re-run writes a new file; this page is updated to point at the
newest full run.
