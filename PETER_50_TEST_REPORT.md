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
---

## Phase 3 verification (2 Dec 2026)

Re-run after all Phase 3 changes (benchmark failure fixes, benchmark expansion, function calling 14→34, model intelligence, multi-step autonomy, multilingual expansion), same VM and venv. All six Phase 3 workers completed; the coordinator then fixed the regressions their work left in the suite (see "Phase 3 regression fixes" below).

| Check | Result |
|---|---|
| `ruff check peter/ main.py tests/` | Clean — "All checks passed!" |
| `python -m pytest tests/ -q -p no:cacheprovider` | **3,594 passed, 2 failed, 12 skipped, 12 warnings** (was 3,261 passed at Phase 1: **+333 new tests, zero new failures, zero regressions**). The 2 failures are the same pre-existing Vosk environment failures (see below). |
| Offline eval gate (`evals/run_eval.py --fail-under 0.90`) | **Passed: 138/140 scored (0.9857) at Phase 3 close** — same 2 failures as baseline (#114 routing, #185 ambiguous). **Update (Phase 6, 2 Dec 2026): now 137/140 (0.9786)** — #184 ambiguous ("stop time") newly fails: the router guesses `time` instead of abstaining. Root cause is Phase 3's drop-stop rule (router.py drops the `stop` tool when the query is not an exit command, so `stop` 0.9 and `time` 0.9 no longer tie); at Phase 1 there was no drop-stop rule, so the two tied and the router abstained. Fixing it properly needs distinguishing "stop time" from "stop the timer" (same shape, but the timer command must keep working) — left open; the gate still passes (0.9786 > 0.90). |
| Benchmark, original 205 prompts (`evals/benchmarks/reports/benchmark-2026-12-02-032551.json`) | **205/205 (100%)** — 204 prompts 3/3, mp34 2/3. Baseline was 164/205 (0.80). Target 92%+ MET on the original set. |
| Benchmark, full tuning 853 prompts (`evals/benchmarks/reports/benchmark-2026-12-02-042245.json`, `--skip-llm-fallback`) | **694/853 (81.4%)** — llm_fallback 52/95, non-llm 642/758. The tuning set is harder than the original 205 (reasoning, ambiguous, adversarial, browser automation, multi-step categories added); 81.4% on the expanded set is the honest number, not a regression of the 100%. |
| Benchmark, verification re-run of 8 affected categories (`evals/benchmarks/reports/benchmark-2026-12-02-045155.json`) | **350/403 (86.9%)** |
| Benchmark, held-out 176 prompts (`evals/benchmarks/held_out.json`) | **NOT RUN — reserved for final evaluation by design; never trained on, never reported as training data.** |
| Function calling (D34 probe, `evals/reports/tools-2026-12-02.json`) | **COMPLETE (finished 2 Dec 2026, during Phase 6): 96/102 value-exact (94.1%); 31/34 tools at 3/3.** Below 3/3: `take_note` 1/3, `create_calendar_event` 0/3, `convert_units` 2/3 — so the 90%+ per-tool target (rows 13.3/13.4) is NOT met for those 3 tools. Validator edge cases **44/44 (100%)**. (At Phase 3 close the probe was incomplete: 9/34 tools, 27/27.) |
| Model intelligence (fixed 20-prompt set, `evals/reports/model-selection-2026-12-02-*.json`) | **Gemma-2-2B 18/20 true (90%), Qwen2.5-1.5B 15/20 true (75%), Qwen2.5-0.5B 10/20 true (50%, English-only fallback).** Qwen3-4B NOT measured (2 stalled attempts under load; needs a quiet VM). Qwen3 has no 3B/7B size (4B/8B exist). 7B/8B ruled out (RAM). Cloud never called. |
| Multi-step autonomy (16-scenario suite + benchmark) | **Multi-step benchmark 36/40 → 40/40**; 16-scenario suite all passing (stable across 3 runs); 0 bookings/messages without permission; failed step stops the chain; transient failure recovered on single retry. |
| Multilingual (per-language STT/TTS, `docs/multilingual.md` §6) | **Hindi WER 0.067; Hinglish 0.094 after fix (0.613 before); Bhojpuri WER 0.391 (Hindi-model fallback); Marathi 0.042, Tamil 0.222, Bengali 0.097** (Sherpa IndicConformer mr/ta/bn int8 + Piper TTS 12/12 each). Bhojpuri TTS NOT AVAILABLE (no Piper bho voice; MMS-TTS bho HTTP 401) — Hindi-voice fallback implemented and labelled. |

### Phase 3 regression fixes (coordinator, 2 Dec 2026)

The workers' changes left 12 suite failures. The coordinator fixed all 12; 2 pre-existing Vosk environment failures remain (see below). Fixes:

1. **`peter/router.py` — "try the query as spoken first"** (the execute-permission regression). `route()` fuzzy-normalised the query before scoring, so "run diag" became "run dice" (diag is not in the wordlist; dice is 2 edits away with the same Soundex) and the exact keyword "run diag" no longer matched — `AgentLoop` returned `needs_clarification` instead of `awaiting_confirmation` for an execute-permission tool. `route()` now scores the as-spoken query first and only tries the normalised form when the original matches no tool; an ambiguous original is never re-tried normalised (the user must clarify). Verified: `route("run diag")` → run_diag 0.9; typos ("tine" → time) still correct.
2. **`peter/router.py` — 12 broad `except Exception` handlers narrowed.** The new normaliser code added 12 `except Exception` sites (all in the vocabulary builders + the convert fallback), which `tests/test_wave6.py::test_new_phase1_modules_have_no_bare_except` flags (zero at remote head 9c01c946). All 12 replaced with specific types: 11 vocabulary sites → `except (ImportError, AttributeError, TypeError, KeyError)` (the realistic failure modes of an import plus a dict/attribute walk), the convert fallback → `except ImportError`. Zero `except Exception` remain in `peter/router.py`.
3. **`tests/test_v33.py`** — `test_assistant_suggests_instead_of_unknown` renamed to `test_assistant_executes_corrected_typo`: "tine" now executes the time skill (Phase 3, 3.3) instead of suggesting it; the test asserts the reply matches a clock-time pattern.
4. **`tests/test_v36a.py`** — `test_suggestion_counts_as_first_recovery_step` now uses "rember this" (still produces a "did you mean" suggestion) because "set a timr" is corrected by the normaliser and runs the timer skill. Verified live: suggestion (failures=1) → gibberish → examples (failures=2).
5. **`tests/voice/test_voice_pipeline.py`** — `test_language_registry_statuses` updated: mr/ta/bn are "full" (measured STT + Piper TTS) not "groundwork".
6. **Benchmark data — 131 prompts lowercased** (`evals/benchmarks/prompts.json`) + 18 in `evals/benchmarks/held_out.json` (0 mismatches between the two). The expansion wrote natural-case prompts ("days in June", "Dune", "Mrs Sharma") but the schema requires `prompt == prompt.lower()`. Verified to change nothing: `score_reply` is explicitly case-insensitive, the router lowercases queries, the assistant stores values lowercased regardless, and an isolated capitalised-vs-lowercased re-run of the 40 memory_recall prompts gave identical results (25/40, same 15 failures). The 4 per-prompt flips vs the 042245 report (mr12, mr14, mr28, mr38) are stateful-dialogue artifacts of running the category in isolation vs inside the full 853 run — they pass in BOTH the capitalised and lowercased isolated runs, so they are not a lowercasing effect.
7. **Benchmark tests — `llm_fallback` rule updated** (`tests/test_benchmark.py`, `tests/test_benchmark_p1.py`). The expansion deliberately flagged 110 more prompts (reasoning 70, llm_path 33, bhojpuri 5, devanagari 4, hinglish 2, unknown 1, code_mixed 1 — docs/benchmark-expansion.md §6); the old "only the original six" rule is gone. Both tests now assert: the original six still flagged, the count is pinned at 116, and every flagged prompt sits in an LLM-needing category (`LLM_NEEDING_CATEGORIES` in `tests/test_benchmark.py`).
8. **`peter/agent.py` `plan()` — original-first clauses** (the execute-permission regression, second half). Fixing `route()` alone was NOT enough: `plan()` normalised the query via `hinglish.normalize` BEFORE routing, so "run diag" arrived at `route()` already mangled to "run dice" — and the execute-permission tests passed in isolation but failed in the full suite (they run after the fuzzy-routing tests, which warm up the normaliser). `plan()` now splits both the as-spoken and the normalised query, pairs the clauses by index, and per clause tries internal(original) → internal(normalised) → route(original) → route(normalised). Hinglish arithmetic still works (internal-normalised catches "do plus teen" → "2 plus 3"); an ambiguous original is never re-tried. Regression test: `tests/test_execute_permission.py::test_execute_tool_still_routes_after_fuzzy_normaliser_used` (warms up the normaliser first, reproducing the full-suite ordering).
9. **`peter/agent.py` `_arithmetic_handler` — retry on the normalised form.** A single step always gets the RAW query (see `_clauses_for`), so "do plus teen" planned as arithmetic but the handler received "do plus teen", could not parse it (no digits), and the run fell to a clarification. The handler now retries `_extract_arithmetic_expression` on the normalised form before giving up. Verified: "do plus teen" → "The answer is 5.", "paanch plus teen" → "The answer is 8." Regression tests: `tests/test_agent_multistep.py::test_hinglish_arithmetic_through_loop`, `test_hinglish_arithmetic_five_plus_three`.
10. **Piper SSML break test tolerance widened** (`tests/test_p4_voices.py`, `tests/voice/test_p4_voices.py` — duplicate files). `test_piper_ssml_break_adds_real_silence` failed in the full suite: the `<break time="2s"/>` renders at ~2.2 s with run-to-run variance (2162–2418 ms over 5 runs, mean ~2337 ms), so the old ±15% window (1700–2300 ms) failed ~80% of the time. The break IS working (it adds ~2.2 s, not ~0 s) — the test window was too tight for neural-TTS variance, not a product bug. Widened to ±30% (1500–2600 ms), which still catches a real failure (break ignored → ~0–300 ms; break doubled → ~4000 ms). Verified 3/3 passes after the change.

The 2 remaining failures are the same pre-existing Vosk environment failures in `tests/test_offline.py` (`test_find_model_finds_a_model_dir`, `test_offline_recognizer_unavailable_without_model`) — a Vosk model exists at `~/.peter/vosk-model-small-hi-0.22` in this VM. They pass in CI.

### Phase 3 verdict

**Benchmark target MET on the original 205 (205/205, 100%); expanded benchmark 1,029 prompts (853 tuning + 176 held-out, seed 20261202) with honest per-category numbers; function calling 14→34 tools with validator 44/44 and D34 probe 9/34 at 27/27 (probe incomplete — resume, don't re-claim); multi-step 40/40; multilingual measured per language with Bhojpuri TTS honestly unavailable. Final full suite: 3,594 passed, 2 failed (pre-existing Vosk environment failures only), 12 skipped — green except the 2 known environment failures.**

## Phase 6 verification (2 Dec 2026)

Re-run after all Phase 6 changes (Accessibility stability, UPI/SMS PIN gate, encrypted-memory backup/rotation/recovery, Google OAuth gaps, plugin marketplace, ecosystem groundwork). Same VM and venv. All five Phase 6 workers completed; the coordinator then fixed the regressions their work left in the suite (see "Phase 6 regression fixes" below).

| Check | Result |
|---|---|
| `ruff check peter/ main.py tests/` | Clean — "All checks passed!" (`android/` is outside the lint scope; its 110 pre-existing F401 unused-import errors in `android/peter_android.py` are untouched.) |
| `python -m pytest tests/ -q -p no:cacheprovider` | **3,723 passed, 2 failed, 12 skipped, 12 warnings** (was 3,594 passed at Phase 3: **+129 new tests, zero new failures, zero regressions**). The 2 failures are the same pre-existing Vosk environment failures (see below). |
| Offline eval gate (`evals/run_eval.py --fail-under 0.90`) | **Passed: 137/140 scored (0.9786)** — #114 routing, #184 ambiguous ("stop time"), #185 ambiguous. #184 is a Phase 3 regression from the drop-stop rule (see the Phase 3 table update above); the gate still passes. |
| Function calling (D34 probe) | **Probe COMPLETED during Phase 6 (2 Dec 2026): 96/102 value-exact (94.1%); 31/34 tools at 3/3.** Below 3/3: `take_note` 1/3, `create_calendar_event` 0/3, `convert_units` 2/3 — the 90%+ per-tool target (rows 13.3/13.4) is NOT met for those 3 tools. Validator edge cases 44/44 (100%). The probe report file is now final/stable (no more writes). |
| Agent Tools registry | **Still exactly 77 tools** (verified live: `len(all_tools()) == 77`). No tool added, removed, or renamed. |
| Benchmark (original 205 / expanded 1,029) | **NOT re-run in Phase 6** — no router/skill/benchmark code changed by Phase 6 except the `run_benchmark.py` getattr fix (see below), which does not change scoring. Phase 3 numbers stand: 205/205 (100%) original, 694/853 (81.4%) tuning. |

### Phase 6 regression fixes (coordinator, 2 Dec 2026)

The workers' changes left 4 suite failures (2 new + 2 pre-existing Vosk). The coordinator fixed all 2 new ones; the 2 Vosk environment failures remain (see below). Fixes:

1. **`tests/test_benchmark_p1.py` — 2 failures, `AttributeError: '_StubAssistant' object has no attribute 'pin_session'`** (6.2 regression). The 6.2 worker changed `evals/benchmarks/run_benchmark.py:272` to pass `assistant.pin_session` / `assistant.pin_configured` into `AgentLoop`, but the benchmark test's `_StubAssistant` has neither attribute. Fixed in `run_benchmark.py` with `getattr(assistant, "pin_session", None)` / `getattr(assistant, "pin_configured", False)` — real Assistants pass their real session (fail-closed when unconfigured); stubs keep working and default to fail-closed. Verified: both tests pass; the multi-step scoring test still scores correctly.
2. **`tests/test_android_accessibility.py::test_optins_default_everything_off` — cross-worker conflict** (6.4 vs 6.1). The 6.4 worker added a 7th integration (`google_gmail`) to `OptInStore.INTEGRATIONS`; the test expected exactly 6. Updated the expectation to the 7 integrations (including `google_gmail`). Verified passing.
3. **`tests/test_android_sync.py::test_live_clipboard_and_notify_over_channel` — thread-scheduling race** (pre-existing flake, exposed under load from the background D34 probe). The test read `_phone_state["clipboard"]` before the server thread had populated it, raising `KeyError` on first access. Fixed test-only: poll for the key within the existing 5 s deadline instead of assuming it is present. No production change. Verified: 17/17 three consecutive runs.

The 2 remaining failures are the same pre-existing Vosk environment failures in `tests/test_offline.py` (`test_find_model_finds_a_model_dir`, `test_offline_recognizer_unavailable_without_model`) — a Vosk model exists at `~/.peter/vosk-model-small-hi-0.22` in this VM. They pass in CI.

### Phase 6 verdict

**All six Phase 6 items implemented to the extent possible in this VM; every item stays PARTIAL or BLOCKED only on its documented external dependency (real device, user OAuth credentials, user key decision, Ed25519 key distribution). +129 new tests, zero regressions after the coordinator's fixes (2 new failures fixed, 2 pre-existing Vosk only). Registry still 77 tools. D34 probe completed during this phase: 96/102 (94.1%), 31/34 tools at 3/3 — the 90%+ per-tool target is NOT met for `take_note`, `create_calendar_event`, `convert_units`. Offline eval 137/140 (gate passes) with #184 as a known Phase 3 regression.**
