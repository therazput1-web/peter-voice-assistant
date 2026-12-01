# PETER 5.0 — Phase 0 Test Report

**Date:** 1 December 2026
**Scope:** Phase 0 audit baseline for PETER 5.0. This report records the verified test, benchmark, eval, function-calling, and CI state as re-run / re-checked on 1 December 2026 in this VM. It is a baseline only: it does not claim Phase 0 work is complete, and it does not re-measure anything listed in Section 6.

**Baseline verdict:** Green baseline with 2 known pre-existing environment failures. Public benchmark task success is 0.80 — the number Phase 3 must lift to 0.92+.

---

## 1. Full suite baseline

Re-run 1 December 2026, this VM.

| Check | Result |
|---|---|
| `ruff check peter/ main.py tests/` | Clean — "All checks passed!" |
| `python -m pytest tests/ -q -p no:cacheprovider` | **3,214 passed, 2 failed, 11 skipped, 12 warnings, 382.20s** |

### The 2 failures — pre-existing environment failures, not regressions

Both are in `tests/test_offline.py`:

- `test_find_model_finds_a_model_dir`
- `test_offline_recognizer_unavailable_without_model`

Cause: a Vosk model exists at `~/.peter/vosk-model-small-hi-0.22` in this VM, so the "no model" assertions fail locally. They pass in CI, where no model exists. No new failures, no regressions.

### Environment

- Test venv: `/home/hatch/workspace/peter-test-venv/bin/python` (Python 3.12.3)
- ruff 0.6.9 at the same path
- Full suite + eval gates in one command: `python scripts/run_regression.py`

---

## 2. Public benchmark baseline

- Runner: `evals/benchmarks/run_benchmark.py`
- Prompts: `evals/benchmarks/prompts.json`
- Methodology: `docs/benchmarks/methodology.md`
- Latest report: `evals/benchmarks/reports/benchmark-2026-12-01-121417.json`

**Result: 205 prompts, 164 passed — task success 0.80; 41 failed.**

### Failure groups (41 total)

| Group | Count |
|---|---|
| Tool selection | 23 |
| Hinglish | 9 |
| Multi-step tasks | 4 |
| Arithmetic parsing vs filler words | 4 |
| Error recovery | 1 |
| Reasoning / function calling / memory / reference resolution / Hindi / Bhojpuri / browser automation | 0 |

The 0 counts in the last row are unmeasured, not proven absent — the set contains no such prompts.

### Per category

| Category | Passed |
|---|---|
| time_date | 3/3 |
| arithmetic | 4/4 |
| convert | 2/2 |
| math | 2/2 |
| help_intro | 2/2 |
| greeting_fun | 4/4 |
| hinglish | 9/9 |
| llm_path | 3/3 |
| unknown | 0/1 |
| noisy_speech | 41/45 |
| mispronunciation | 17/45 |
| hinglish_slang | 41/45 |
| multi_step | 36/40 |

### By path

- Local: 155/186 (83.3%)
- On-device LLM: 8/16 (50%)
- Web: 1/1

### Latency

- Median: 1.8 ms
- p95: 5,697.1 ms
- Max: 76,642.8 ms (single LLM call on shared CPU)
- 16 prompts over the 2,000 ms budget (all LLM-path)

### Scoring and reproducibility

- Scoring: value-exact / rule-based, no fuzzy match, no LLM judge.
- Each prompt runs 3 times; majority (>=2/3) must pass.
- A crash is a failure, never a skip.
- A "did you mean ...?" suggestion fails the prompt (absent guard).
- Two runs on 1 December gave identical 164/205 — reproducible.

### What this number is — and is not

This is a text-mode VM number with the on-device LLM enabled (`qwen2.5-1.5b-instruct-q4_k_m.gguf`, 1,065.6 MB). It measures routing / local skills plus text robustness — NOT voice accuracy, phone latency, or battery.

There is no fixed pass threshold for this benchmark in the repo; the 92%+ target comes from the PETER 5.0 brief.

---

## 3. Offline / model / quality evals

- Offline eval runner: `evals/run_eval.py`
- Offline prompts: `evals/prompts.json` (200 prompts)
- CI gate: `--fail-under 0.90`

### Offline eval

**140 scored, 138 passed (98.57%), 2 failures.**

- #114 routing: "remind me at 6 pm" — expected no tool, got `smart_reminder`.
- #185 ambiguous: "who are you time" — router guessed `introduce` instead of abstaining.

The other 60 prompts (fact / trap / open) need the model and are unscored offline.

### Model eval on those 60

Report: `evals/reports/model-2026-11-30.json`

- 29/60 correct (48.3%)
- 0 invented personal facts
- Retry recovery: 6/17 (35.3%)

### Quality eval

Report: `evals/reports/quality-2026-11-30.json`

- 66/84 passed (78.6%)
- 17 confident-but-wrong (20.2%)
- Traps refused: 13/13

---

## 4. Function-calling evaluation

Function calling is a **separate system from the 77 Agent Tools**.

14 tools in `peter/function_calling.py`: `set_timer`, `set_alarm`, `add_expense`, `remember`, `weather`, `search_notes`, `add_reminder`, `get_expenses_today`, `get_time`, `get_date`, `tell_joke`, `get_news`, `get_quote`, `wiki_search`.

- Probe: `scripts/probe_tools_v40.py`
- Latest report: `evals/reports/tools-2026-12-01.json` (real Qwen2.5-1.5B, temp 0.0)

| Config | Result |
|---|---|
| D14 (all 14) | **42/42 = 100% value-exact, 42/42 action-correct — ships (>=90% bar)** |
| F6 | 17/18 (94.4%) |
| A8 | 23/24 (95.8%) |
| C12 | 35/36 (97.2%) |

All value-exact misses are the same single case: "100 rupees kharcha chai" → model says category `shopping`, expected `food`.

---

## 5. CI state

Workflow: `.github/workflows/ci.yml` (local copy newer than remote).

| Gate | State |
|---|---|
| ruff | Hard gate |
| mypy | Report-only (`continue-on-error`); first local run found 150 errors in 38 files |
| pytest + coverage | Hard gate |
| Coverage upload | Artifact `coverage-xml`, not Codecov; `fail_under = 76` lives in `pyproject.toml`, no threshold enforced in CI itself |
| pip-audit | Report-only; known findings 1 Dec 2026: 3 in setuptools 80.10.2, 1 in pytest 8.3.4 |
| Eval gates | Hard gate — `python evals/run_eval.py --fail-under 0.90` |

Gaps: no bandit / safety scan, no Android / Termux job, no lockfile / hash check. mypy excludes `android/`.

---

## 6. What is NOT measured

The following are not covered by any number in this report and must not be inferred from it:

- Real voice latency
- Crash-free rate
- Battery
- Real-device testing
- Bhojpuri prompts
- Memory prompts
- Reference-resolution prompts
- Browser-automation prompts

---

## 7. How to reproduce

Test venv: `/home/hatch/workspace/peter-test-venv/bin/python` (Python 3.12.3); ruff 0.6.9 at the same path.

```bash
ruff check peter/ main.py tests/
python -m pytest tests/ -q -p no:cacheprovider
python scripts/run_regression.py   # full suite + eval gates in one command
```

Benchmark and evals:

```bash
python evals/benchmarks/run_benchmark.py   # prompts: evals/benchmarks/prompts.json
python evals/run_eval.py --fail-under 0.90 # prompts: evals/prompts.json
python scripts/probe_tools_v40.py          # function-calling probe
```

Expected baseline: ruff clean; pytest 3,214 passed, 2 failed (the two `tests/test_offline.py` environment failures above), 11 skipped; benchmark 164/205 (0.80); offline eval 138/140 scored (98.57%).

---

## Baseline verdict

**Green baseline with 2 known pre-existing environment failures; benchmark 0.80 is the number Phase 3 must lift to 0.92+.**

---

## Phase 1 verification (1 Dec 2026)

Re-run after all Phase 1 changes (docs contradictions, latency harness, crash telemetry, website/release docs), same VM and venv.

| Check | Result |
|---|---|
| `ruff check peter/ main.py tests/` | Clean — "All checks passed!" |
| `python -m pytest tests/ -q -p no:cacheprovider` (via `scripts/run_regression.py`) | **3,261 passed, 2 failed, 11 skipped, 12 warnings** (was 3,214 passed at baseline: **+47 new tests, zero new failures, zero regressions**) |
| Offline eval gate (`evals/run_eval.py --fail-under 0.90`) | **Passed: 138/140 scored (0.9857)** — same 2 failures as baseline (#114 routing, #185 ambiguous) |

The 2 failures are the same pre-existing Vosk environment failures in `tests/test_offline.py` (`test_find_model_finds_a_model_dir`, `test_offline_recognizer_unavailable_without_model`) — a Vosk model exists at `~/.peter/vosk-model-small-hi-0.22` in this VM. They pass in CI. The regression script's `REGRESSION FAILED: pytest` line reflects only the non-zero pytest exit code from those 2 known failures, not a regression.

New tests in Phase 1: `tests/test_telemetry.py` (25), `tests/test_latency.py` (17), plus new G10 scrub tests in `tests/memory/test_privacy.py` and knock-on pin updates in `tests/test_plugins.py` / `tests/test_p7_docs.py` (68 passed for the two docs-pin files). README test-count figure set from this run: 3,261 passed, 2 pre-existing environment failures, 11 skipped.

Benchmark (164/205, 0.80) was NOT re-run in Phase 1 — no router/skill code changed; re-running is Phase 3 work.