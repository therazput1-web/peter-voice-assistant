# PETER public benchmark — open publication package

**Status: CONTENT-READY ONLY — NOT PUBLISHED. Publication is BLOCKED on the
user's explicit go-ahead.** This document inventories exactly what exists,
how to reproduce every number in it, and what is still missing. Nothing in
this package may be published, uploaded, or announced until the user says so
in words that name this publication step.

**Version:** PETER 5.0.0 · **Date:** 2 December 2026
**Roadmap item:** 4.1 (PARTIAL — see §6)

## 1. What the package contains

All paths are relative to the repository root
(`https://github.com/therazput1-web/peter-voice-assistant.git`, version
5.0.0, `LICENSE` MIT).

| File | What it is | Verified 2 Dec 2026 |
|---|---|---|
| `evals/benchmarks/prompts.json` | The full prompt set: **1,029 prompts, 27 categories**. The first 205 prompts are the v2 original set, in order, untouched. | Counted programmatically: 1,029 items; per-category counts match `docs/benchmark-expansion.md` §2. |
| `evals/benchmarks/held_out.json` | The fixed held-out set: **176 prompts** (seed `20261202`, stratified ~17% per category) plus the split record (`held_out_ids`, `tuning_ids`, per-category counts, policy). Tuning set = the remaining **853 prompts**. | Counted programmatically: 176 prompts in `prompts`, 853 tuning ids; held-out + tuning = 1,029. |
| `evals/benchmarks/run_benchmark.py` | The scoring runner (value-exact / rule-based scoring, 3 runs per prompt, majority ≥2/3 must pass, median latency, nearest-rank p95). Peter-only; it never produces a comparison number. | Smoke run 2 Dec 2026: 3 prompts, 1 run each, 3/3 passed, `--no-report` (see §3). |
| `evals/benchmarks/benchmark_config.json` | The run profile: fictional user "Alex", `language en-IN`, LLM enabled, offline false. | Read: contains no real personal data (fictional profile only). |
| `evals/benchmarks/profile/fictional-profile.json` | The fictional "Alex" profile the benchmark runs against. | Present. No real person's data. |
| `docs/benchmarks/methodology.md` | The scoring contract: what is measured, prompt-set construction, scoring modes, known failures kept in the set, scope limits (§7). | Read in full. |
| `docs/benchmark-expansion.md` | How the set grew 205 → 1,029, how every expected value was verified, the held-out policy, and the run-time budget. | Read in full. |
| `docs/benchmarks/results.md` | The human-readable results write-up. **Stale:** its "latest run" is 1 Dec 2026, 12:14 UTC (164/205). It predates the 205/205 runs of 2 Dec 2026 and must be refreshed before publication — do not quote its headline as current. | Checked: latest entry is `benchmark-2026-12-01-121417.json`. |
| `evals/benchmarks/reports/*.json` | Per-run machine-readable reports (per-prompt attempts, replies, latencies, environment block). | 24 reports present; the full-set reports cited in §2 were read, not assumed. |
| `tests/test_benchmark_prompts.py` | Schema/counts validation for the prompt set and the held-out split (8 tests). | Run 2 Dec 2026 as part of a 55-test batch (see §3): all passed. |
| `tests/test_benchmark.py`, `tests/test_benchmark_p1.py` | Runner and P1-category regression tests. | Same 55-test batch: all passed. |

## 2. Measured results — with their true scope

Every number below names its report file, its prompt set, and its run
conditions. No number here is a claim about any other set, mode, or device.

### 2.1 Original 205-prompt set: 205/205 (100%)

| | |
|---|---|
| Report | `evals/benchmarks/reports/benchmark-2026-12-02-032551.json` (also `benchmark-2026-12-02-012055.json`, `-020947.json`, `-021738.json` — same 205/205) |
| Date | 2 December 2026 |
| Set | The original 205 prompts (v2), full set, LLM enabled, 3 runs per prompt |
| Result | **205/205 passed, task success 1.00** |
| Scope | Text mode, shared-CPU Linux VM. Not a voice result, not a phone result. |

The earlier baseline for the same 205 was 164/205 (0.80) on 1 Dec 2026
(`benchmark-2026-12-01-065214.json` and `-121417.json`). The improvement
is recorded in roadmap row 3.3 (fuzzy normalisation, filler stripping,
Hinglish routing, AgentLoop clause splitting, gibberish guard).

### 2.2 Expanded tuning set: 694/853 (81.4%)

| | |
|---|---|
| Report | `evals/benchmarks/reports/benchmark-2026-12-02-042245.json` |
| Date | 2 December 2026 |
| Set | The 853 tuning prompts (`prompts.json` minus the 176 held-out ids), LLM enabled, 3 runs per prompt |
| Result | **694/853 passed, task success 0.8136** |
| Scope | Text mode, VM. Harder new categories pull the rate down (per roadmap row 13.6: reasoning 22/58, memory_recall 16/33 in this run's categories — see the report's `by_category` for the exact per-category figures). |

Related, separate numbers that must not be confused with the tuning result:

- New-prompts-only run, 1 Dec 2026: **582/714 (81.51%)**,
  `benchmark-2026-12-01-193446.json` — the 824 new prompts with 110
  `llm_fallback` prompts skipped (`--skip-llm-fallback`), 3 runs each.
- Latest report file by timestamp, `benchmark-2026-12-02-045155.json`:
  **350/403 (86.85%)** — a partial run over 8 categories only
  (noisy_speech, mispronunciation, bhojpuri, memory_recall,
  browser_automation, function_calling, code_mixed, real_world_workflows).
  It is **not** a full-set result and must never be quoted as one.

### 2.3 Held-out set: NOT RUN — reserved, no number exists

The 176 held-out prompts (`evals/benchmarks/held_out.json`) have **never
been run** as an evaluation. No report file with 176 prompts exists in
`evals/benchmarks/reports/` (verified 2 Dec 2026: report totals are 24,
30, 138, 205, 403, 714, 853 — none is 176). The held-out set is
evaluation-only under the policy in `docs/benchmark-expansion.md` §3:
never use it for tuning, fixing, or prompt engineering. **Do not run it
as part of preparing this package.** It is run once, at final evaluation,
by whoever the user designates — and its result is reported separately,
never merged into the tuning number.

### 2.4 What the numbers do NOT cover

- **Voice / audio.** The harness runs in text mode. The `noisy_speech`
  and `mispronunciation` categories are **text proxies** for ASR-shaped
  text, not measurements of speech-recognition accuracy, word error rate,
  or robustness to real acoustic noise (methodology §2). No number from
  this package may be described as an audio or ASR measurement.
- **Battery.** Every report records `battery: {available: false, "no
  battery sensor on this machine"}`. Battery was never measured.
- **Devices.** All runs are on a shared-CPU Linux VM (4 logical CPUs,
  1.5 vCPU share, ~8 GB RAM, no microphone, no speaker, no GPU). No
  laptop or phone result exists.
- **Other assistants.** Peter-only. No comparison number exists anywhere
  (see `docs/benchmarks/comparison-protocol.md` §8).

## 3. How to reproduce a run

Prerequisites: Python 3.12, the repository at 5.0.0, the on-device GGUF
model present (`models/` — not part of this package; the model file is
not committed). The benchmark uses the fictional "Alex" profile; no real
personal data is involved.

```sh
# Full original set (205 prompts), 3 runs per prompt — ~7.5 min on the VM
python3 evals/benchmarks/run_benchmark.py

# Tuning set only (853 prompts) — extract prompts.json minus held_out_ids first
python3 evals/benchmarks/run_benchmark.py --prompts <tuning-prompts.json>

# Local-only path (no on-device LLM)
python3 evals/benchmarks/run_benchmark.py --no-llm

# Skip prompts flagged llm_fallback
python3 evals/benchmarks/run_benchmark.py --skip-llm-fallback

# Fail the run if task success falls below a threshold (CI gate)
python3 evals/benchmarks/run_benchmark.py --fail-under 0.92
```

Options (from `run_benchmark.py --help`): `--prompts`, `--runs`,
`--no-llm`, `--skip-llm-fallback`, `--no-report`, `--fail-under`.
Reports are written to `evals/benchmarks/reports/benchmark-<timestamp>.json`
unless `--no-report` is given.

**Verification performed for this package (2 Dec 2026):**

- Smoke run: 3 prompts extracted to `/tmp/smoke_prompts.json`, 1 run each,
  `--no-report` → `3 attempted, 0 skipped, passed: 3, task success: 1.0`.
  The runner works; the smoke run wrote no report and touched no prompt file.
- Validation tests: `pytest tests/test_benchmark_prompts.py
  tests/test_benchmark.py tests/test_benchmark_p1.py tests/test_latency.py`
  → **55 passed** (test venv `/home/hatch/workspace/peter-test-venv`,
  pytest 8.3.4).
- Held-out set was **not** run, per its evaluation-only policy.

## 4. Publication checklist (what "publish" means, and what is still missing)

| # | Publication step | State |
|---|---|---|
| 1 | Prompt set + scoring code + methodology in the repo | Done (§1) |
| 2 | Reproducible run command + reports | Done (§3; reports exist) |
| 3 | Results reported with true scope (§2) | Done in this document; `docs/benchmarks/results.md` still stale — refresh it before publishing |
| 4 | Audio samples with speaker permissions | **MISSING — the blocker for calling this a voice benchmark** (§5) |
| 5 | Held-out evaluation run (once, at final evaluation) | Not run — reserved (§2.3) |
| 6 | Licence + privacy review of the published files | Drafted in `docs/huggingface-publication.md` — needs the user's confirmation of the copyright-holder name (see §5) |
| 7 | User's explicit go-ahead naming this publication | **BLOCKED — not given** |

## 5. The honest gap: audio samples with permissions NOT collected

This is a **text-prompts-only** package until the gap below is closed.
It must be presented as such wherever it is published; calling it a
"voice benchmark" without the audio component would be a false claim.

- **No human speech recordings exist in the repository.** The only audio
  present is `evals/voice/audio/` — 130 WAV files, all **synthesised**
  (Piper Hindi voice / gTTS), explicitly documented in the eval scripts
  as "Clean TTS audio, no noise, no real voice". Synthesised fixtures
  are useful for STT latency probes; they are not human speech samples
  and must never be presented as recorded speakers.
- **No speaker consent or permission record exists.** No consent form,
  no speaker list, no recording log, no licence grant from any speaker
  was found anywhere in the repo (searched 2 Dec 2026).
- **What closing the gap needs (all blocked on the user):** real speakers
  recruited by the user, each recording the benchmark prompts (or a
  defined subset) in Hinglish/Bhojpuri/Hindi, with a written permission
  covering publication of the recordings and their transcripts; the
  recordings stored with speaker IDs only (no real names, no contact
  details); and a per-speaker consent record kept with the dataset.
  Until that exists, the published package is text prompts + scoring
  code + text-mode results, and its title and README must say so.
- **Licence/copyright note:** the repo `LICENSE` is MIT, copyright
  "(c) 2026 Alex Sharma" — "Alex" is the fictional benchmark persona,
  not a confirmed real copyright holder. The copyright-holder name must
  be confirmed by the user before any Hugging Face or other publication
  names a holder. Do not publish under that name without his confirmation.

## 6. Status verdict

**4.1 — PARTIAL.** The 205-prompt benchmark and the expanded 1,029-prompt
set exist with methodology, scoring code, reproducible runs, and honest
results (205/205 original; 694/853 tuning; held-out 176 reserved and not
run). Audio samples with permissions are NOT collected, so the package is
text-prompts-only, and it is not published as an open benchmark. Both
halves of the remaining work need the user: recruiting/consenting speakers,
and the go-ahead to publish.
