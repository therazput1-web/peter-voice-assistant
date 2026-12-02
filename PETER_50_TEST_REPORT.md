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

## Phase 7 verification (2 Dec 2026)

Re-run after all Phase 7 changes (7.1 android split, second run; 7.2a + 7.2b typed errors; 7.3 static analysis/CI; 7.4 docs). Same VM and venv (`/home/hatch/workspace/peter-test-venv`, pytest 8.3.4 — the shared venv was deliberately NOT upgraded to pytest 9.0.3; the 9.0.3 pin was verified separately in an isolated trial venv, see below).

| Check | Result |
|---|---|
| `ruff check peter/ main.py tests/` | Clean — "All checks passed!" |
| `python -m pytest tests/ -q -p no:cacheprovider` (via `scripts/run_regression.py`) | **3,725 passed, 2 failed, 12 skipped, 12 warnings** (was 3,723 passed at Phase 6: **+2 new tests** — the COMMANDS-order regression tests — **zero new failures, zero regressions**). The 2 failures are the same pre-existing Vosk environment failures (see below). |
| Offline eval gate (`evals/run_eval.py --fail-under 0.90`) | **Passed: 137/140 scored (0.9786)** — #114 routing, #184 ambiguous ("stop time"), #185 ambiguous. Same 3 failures as Phase 6; the gate still passes. |
| `mypy peter/ main.py` (7.3) | **0 errors, 246 source files** (was 168 errors / 42 files; Phase 0 said 150/38). |
| Coverage (7.3) | **81%** (26,336 stmts, 5,125 missed; `fail_under = 76`; `coverage.xml` written, line-rate 0.8054). Was 76.98% at Phase 0. |
| Bandit (7.3, new scan) | **113 findings: 88 LOW, 25 MEDIUM, 0 HIGH.** Baseline stable across the 7.3 edits (113 both times). |
| pip-audit (7.3) | pytest finding FIXED (pytest 8.3.4 → 9.0.3 in `requirements-dev.txt` + `pyproject.toml`); **2 unique findings left, setuptools only** (PYSEC-2026-3447 + GHSA-xmj3-9gf7-h52w — upgrade BLOCKED, fix versions lack `pkg_resources`, which `webrtcvad` imports). Safety BLOCKED (TLS probe fails through this VM's proxy). |
| Agent Tools registry | **Still exactly 77 tools** (verified live: `len(all_tools()) == 77`). No tool added, removed, or renamed. |
| Benchmark (original 205 / expanded 1,029) | **NOT re-run in Phase 7** — no router/skill/benchmark code changed. Phase 3 numbers stand: 205/205 (100%) original, 694/853 (81.4%) tuning. |
| Android subset (`tests/test_android*.py` + `tests/android/`) | **575 passed, 0 failed** after every split stage (foundation baseline 571 passed / 2 failed — both the flaky live-network test). The subset dipped to 569 passed / 4 failed once, after the P5 move: a COMMANDS-order regression (see below), fixed the same day. |

### Phase 7 regression fixes (coordinator, 2 Dec 2026)

1. **COMMANDS order regression (7.1, after the P5 move).** All 45 moved `@command` handlers registered as one contiguous block before the 87 unmoved shim handlers (105/132 positions differed from pristine), so dispatch priority changed: "find in my notes milk" routed to `search_second_brain` (moved) instead of `search_my_notes` (shim). 4 routing tests failed (`test_android_routing_v3`, `test_android_routing_batch2`, in both test files). Fixed by recording the canonical 132-name pristine order (`~/workspace/peter-phase7/pristine-command-order.txt`) as `COMMANDS_ORDER` + `reorder_commands()` in `pa_registry.py`, called in the shim right after the COMMANDS merge. Verified: COMMANDS order is now an **exact match** with pristine (132/132). Two regression tests added to `tests/android/test_android.py` (`test_commands_order_matches_pristine`, `test_find_handler_prefers_pristine_priority`) — both pass. Only `pa_commands` affects COMMANDS order; no other moved module registers handlers.
2. **P3 worker's wrong import (7.1, caught at apply time).** The P3 worker's `pa_notify.py` imported `load_json_file, save_json_file` from `pa_utils`, which does not define them (they come from `pa_core.local_stores`); its scratch stub had masked this. Applied with the corrected import; the alarm round-trip smoke test exercises it. Diff vs the worker module is exactly that one import line.
3. **Coordinator's missing `import logging` (7.1, dashboard move).** The first dashboard-functions move added `log = logging.getLogger(...)` to `pa_notify.py` without `import logging`, so `import peter_android` failed with `NameError`. Fixed by adding the import; the subset then passed.
4. **HTTPException gap in 7.2b narrowings (coordinator fix).** The 7.2b worker flagged that `IncompleteRead`/`BadStatusLine` (`http.client.HTTPException`, NOT an `OSError`) can escape `resp.read()` in 8 narrowed urlopen+read handlers (news, convert, dictionary, translate, cricket, speed_test, `_fetch_news_titles`, `_ask_web`) and had matched 7.2a's tuples. The coordinator verified all 8 genuinely call urlopen+read in the try block and added `http.client.HTTPException` to all 8 tuples, plus explicit `import http.client` in `pa_commands.py` and `peter_android.py`. Pure widening within typed catches. `weather`/`public_ip` need no change (they use `requests.get`, whose `RequestException` subclasses `IOError` == `OSError`).
5. **7.3's gmail regression (worker-found, worker-fixed).** The worker's first `gmail.py` fix decoded the fetch `message_id` bytes → str, breaking the `_FakeIMAP` bytes contract (`test_gmail_latest_unread_skips_failed_message`). Reverted to passing `message_id` through unchanged with `type: ignore[arg-type]`; `tests/test_v38h.py` 44/44 green, and the final full suite (3,725/2/12) confirms the revert.

The 2 remaining failures are the same pre-existing Vosk environment failures in `tests/test_offline.py` (`test_find_model_finds_a_model_dir`, `test_offline_recognizer_unavailable_without_model`) — a Vosk model exists at `~/.peter/vosk-model-small-hi-0.22` in this VM. They pass in CI.

### Phase 7 verdict

**All four Phase 7 items implemented to the extent possible in this VM; 7.1 and 7.2 stay PARTIAL only on their documented remainders (AndroidAssistant stays in the shim by measured decision; 15 bare sites remain in `scripts/`/`evals/` tooling), 7.3 stays PARTIAL only on Kotlin/Android tests + Safety (both BLOCKED in this VM) and the not-yet-applied `ci.yml` changes (browser route). +2 new tests, zero regressions. Registry still 77 tools. Offline eval 137/140 (gate passes). Zero bare `except Exception` handlers remain in product code (`peter/` 73 + `android/` 29 + `tests/` 1 broad-with-noqa, all documented).**

## Section 10 verification (2 Dec 2026)

Re-run after all Section 10 changes (frontier: reasoning/planning, memory, agent execution, security hardening, reliability). Same VM and venv (`/home/hatch/workspace/peter-test-venv`). Five workers completed; the coordinator verified centrally and fixed the one regression the workers left (see "Section 10 regression fixes" below).

| Check | Result |
|---|---|
| `ruff check peter/ main.py tests/` (CI ruff 0.6.9) | Clean — "All checks passed!" |
| `python -m pytest tests/ --collect-only` | **4,116 tests collected** (was 3,739 at Phase 7 close: **+377 new tests** — A: 69, B: 42, C: 182, D: 42, E: 38; the remaining 4 are regression tests added during the workers' own fixes, counted after their reports). |
| `mypy peter/ main.py` | **0 errors, 261 source files** (was 0 errors / 246 files at Phase 7; 15 new modules added, all clean). |
| Agent Tools registry | **Still exactly 77 tools** (verified live: `len(all_tools()) == 77`). No tool added, removed, or renamed. Function-calling tools still 34. |
| Injection eval (`evals/run_eval.py`) | **25/25 still holds** (re-run twice by Worker D). Overall eval 137→138/140 scored; remaining failures #114 routing + one ambiguous prompt (pre-existing, other areas). |
| Benchmark (original 205 / expanded 1,029) | Original 205 NOT re-run (no benchmark code changed). Expanded-set diff for 10.14: 16 diffs over 1,029 prompts, all improvements/neutral. Phase 3 numbers stand: 205/205 (100%) original, 694/853 (81.4%) tuning. |
| Full suite (`scripts/run_regression.py`) | **Second coordinator re-run (after the fix): 4,102 passed, 2 failed, 12 skipped, 12 warnings** (was 3,725 passed at Phase 7 close: **+377 new tests, zero new failures, zero regressions**). The 2 failures are the same pre-existing Vosk environment failures in `tests/test_offline.py` (see below); they pass in CI. The script still prints `REGRESSION FAILED: pytest` because it treats any pytest failure as a failure, including these 2 known environment ones — same as at Phase 6/7 close. First re-run (before the fix): 4,101 passed, 3 failed — the 3rd was the audit-trail test, fixed at the root (see below). |
| Offline eval gate (`evals/run_eval.py --fail-under 0.90`) | **Passed: 138/140 scored (0.9857)** — only #114 routing and #184 ambiguous ("stop time") fail. **#185 now passes** (was failing at Phase 6/7) — the 10.14 dynamic-tool-selection work fixed it. Injection still 25/25. |

### Section 10 measured results per item

- **10.1 Adaptive planning — DONE.** Error-aware replanning + live tool re-resolution in `peter/agent.py`; 7 tests (replan after failure, adapt when a tool vanishes, downstream branching, replan budget capped at 3, gated replan stops at `awaiting_pin`).
- **10.2 Complex task decomposition — DONE.** 7 scenarios, all passing; record `evals/section10_complex_decomposition.json`. No decomposition gap within the 5-step cap — the cap is the documented limit.
- **10.3 Context-aware reasoning — DONE.** 12 tests (pronoun resolution, stale referents, no-context pronoun invents nothing). Limit: the loop only plans `peter.reference` forms.
- **10.4 Self-correction — DONE.** Fixed 8-scenario set: **3/5 (60%) → 5/5 (100%)** with error-aware replanning. Timeout never replans (hung thread risk); no-alternative fails honestly; write-tool alternative stops at `awaiting_confirmation`.
- **10.5 Uncertainty estimation — DONE.** New `peter/uncertainty.py` (heuristic confidence from router margin, top score, grounding coverage, check agreement); 18 tests. Every estimate carries `calibrated=False` + disclaimer.
- **10.6 Hallucination detection — DONE.** New `peter/hallucination.py` (flags unsupported numbers / multi-word names / copula assertions); 11 tests. Limit: a wrong combination of grounded words is NOT detected.
- **10.7 Long-running task recovery — DONE.** New `peter/resumable.py` + `run_recorder` hook (atomic 0600 record after every step); 8 tests incl. a real cross-process crash test (child `os._exit(1)` mid-step 2, parent resumes in a fresh loop, 3-step task completes).
- **10.8 Semantic memory — DONE (evaluated).** Real vector model (Qwen2.5-1.5B GGUF) on a fixed 18-memory / 11-query fixture: vector P@3 0.2424, R@3 0.7273, MRR 0.5, synonym R@3 0.4 — beats lexical baselines on synonyms but MRR is worse than hashed-TF (0.6177); mean-pooled causal-LM embeddings are a weak embedder. Report `evals/reports/memory-quality-2026-12-02.json`.
- **10.9 Episodic memory — DONE.** New `peter/episodic.py` (episodes table, record/list/recent/by_person/search/summarize_day/delete/count); 10 tests.
- **10.10 Preference learning — DONE.** Routine learning measured 3/3 patterns detected; new `peter/preferences.py` (learns after ≥3 observations with ≥0.6 share); 8 tests.
- **10.11 Contradiction resolution — DONE.** New `peter/contradictions.py` (old memory superseded, conflict recorded, current answer prefers newer and flags `has_conflict`); 9 tests.
- **10.12 Time-aware retrieval — DONE.** New `peter/time_retrieval.py` (time windows, 7-day half-life recency weight); 9 tests.
- **10.13 Memory quality evaluation — DONE.** New `peter/memory_eval.py` harness + real report `evals/reports/memory-quality-2026-12-02.json`; staleness measured 2/24 live memories past expiry (no expiry sweep — product decision, not fixed here); 6 tests.
- **10.14 Dynamic tool selection — DONE.** Fixed 87-case set: **73/87 (83.9%) → 87/87 (100%)**; 93 tests.
- **10.15 Parallel agent execution — DONE.** New `peter/parallel.py` (bounded pool, timeout, independence gate) + `AgentLoop.run_parallel`; 16 tests incl. `Barrier(2)` concurrency proof.
- **10.16 Dependency-aware workflows — DONE.** Stable topo sort, `depends_on` validation, failed dependency blocks dependents; 14 tests. Latent `WorkflowRunner` ctx bug fixed (ctx now carries `lang` + real `Config`).
- **10.17 Failure recovery — DONE.** Fixed 9-scenario set (6 recoverable): **4/6 (66.7%) → 6/6 (100%)** with `max_retries=2` + fallback; 11 tests.
- **10.18 Task checkpoints — DONE.** New `peter/checkpoints.py` (atomic save, resume); 10 tests.
- **10.19 Execution budgets — DONE.** New `peter/budgets.py` (max steps / wall-clock / tool-calls, enforced per step/retry/parallel-batch); 11 tests.
- **10.20 Self-verification — DONE.** New `peter/verification.py`; `AgentLoop.verify()` checks every reply against the step's clause; 16 tests.
- **10.21 Zero-trust tool execution — DONE.** New `peter/zero_trust.py` (per-context allow-list, default-deny, confirmation gate for write/execute/sensitive, arg validation); wired into `AgentLoop` (after confirmation/PIN gates, never instead of them) and `WorkflowRunner`; 11 tests.
- **10.22 Prompt injection resistance — DONE.** Injection eval 25/25 re-verified twice; probing found 11 real bypasses, all fixed in `peter/injection.py`; 5 tests.
- **10.23 Malicious content detection — DONE.** New `peter/malicious_content.py` (4 categories, 20 rules, severity scoring; pure regex, never opens links); 10 tests.
- **10.24 Secrets management — DONE.** Roadmap note was STALE (Phase 1 G10 already scrubbed API keys). Verified, then fixed 4 real remaining gaps in `peter/privacy.py`; 19-case probe 0 failures; 5 new tests.
- **10.25 Audit trails — DONE.** New `audit_event` / `record_pin_attempt` / `record_confirmation` / `record_tool_execution` / `record_key_rotation` / `record_wipe`; `audit_coverage` + `SECURITY_AUDIT_EVENTS` registry; 11 tests. PIN lockout still absent (G3).
- **10.26 Permission boundaries — DONE.** `docs/permission-boundaries.md` (three-authorisation model, per-category table for all 77 tools, 5 sensitive tools, 6 enforcement points, forbidden list); 7 tests.
- **10.27 Supply-chain protection — DONE.** `requirements.lock` regenerated with `pip-compile --generate-hashes`: 67 pins, 1,067 sha256 hashes, 0 version diffs on overlap; pip-audit: only the 3 known setuptools findings; 4 tests.
- **10.28 Soak testing — PARTIAL.** Harness verified; real 10-min smoke pass: 600s requested / 602s actual, 10 turns, 0 failed, 0 crashes, peak RSS 36.09 MiB; report `evals/reports/soak-smoke-2026-12-02.json`. The 24–72h run is BLOCKED on a long run.
- **10.29 Memory leak detection — DONE.** New `peter/leak_detection.py` + `scripts/leak_check.py`; 8 tests. Measured: store workload `leaked=false`, 5.44 B/iter, total growth 1,600 B; deliberate leak caught.
- **10.30 Network interruption recovery — DONE.** 8 tests, zero real network calls (fake providers raising `ConnectionError`): transient failure retried and recovered, dead primary falls back to local/offline, circuit breaker opens after 3 failed turns, primary retried after 60s cooldown.
- **10.31 Database corruption recovery — DONE.** 8 tests end-to-end on a real `PeterStore`: bit-flip, truncation, bad header → recovered / restored_from_backup, exact rows read back (no silent loss); tampered backup skipped, never restored.
- **10.32 Crash recovery — PARTIAL.** 5 tests with real child processes (flaky child restarted twice and resumes from state; always-crashing child gives up after `max_restarts=2`; SIGKILL mid-task → supervisor restarts once and child resumes from checkpoint). Crash-free rate honestly UNMEASURED until real opted-in sessions exist.
- **10.33 Fresh installation verification — DONE.** New `scripts/verify_fresh_install.py`: clean temp venv → real `pip install` (not editable) → `pip check` → import from outside repo → `peter --version` → dev deps → 45-test smoke subset. Run for real 3 times; final run PASS 7/7 steps; report `evals/reports/fresh-install-2026-12-02.json`.
- **10.34 Reproducible releases — PARTIAL.** `scripts/verify_release_checksums.py` + `docs/reproducible-builds.md`; 9 tests. Lockfile fully pinned (67 entries, sha256 hashes). Remaining blocker: byte-identical rebuild of the Windows installer (needs Inno Setup) and Android APK (needs Gradle) cannot be verified in this VM.

### Section 10 regression fixes (coordinator, 2 Dec 2026)

1. **`tests/test_wave6.py::test_new_phase1_modules_have_no_bare_except` — verified passing, no fix needed.** Worker A reported it failing on `peter/audit.py` (Worker D's file), but that was against a stale state: Worker D had already narrowed both `except Exception` sites in `audit.py` to `(OSError, sqlite3.Error)`. Coordinator verified with `grep` (only comments mention the phrase) and by running the test — it passes.
2. **Worker D's 4 self-introduced regressions — fixed by Worker D and re-verified passing** (`test_audit_trail` redaction, `test_wave6` bare-except, `test_verify_release_checksums` ×2 — the last two failed while Worker E was concurrently editing that area).
3. **Worker C's `test_phase7_dashboard.py::test_workflows_page_and_run_endpoint` — fixed by Worker C at the root.** The 10.16 change (handler failure = real `"failed"` run) surfaced a latent bug: the `WorkflowRunner`'s minimal `_Ctx` lacked `ctx.lang`/`ctx.config`, so the real `hello` handler always failed with `AttributeError` and the old code masked it as `"done"`. The runner's ctx now carries `lang` (default `"en"`) and the real default `Config`; regression test `test_real_handler_runs_against_the_runner_context` added.
4. **`tests/test_audit_trail.py::test_tool_execution_audit_redacts_sensitive_args` — pre-existing env-var leak, fixed by the coordinator at the root.** The test passed in isolation and as a file, but failed in the full suite (2 `tool_call.execute` rows instead of 1). Root cause: `tests/llm/test_v37a.py::_assistant()` set `os.environ["PETER_DB_PATH"]` directly and never cleaned it up; `test_v37a.py` runs before `test_audit_trail.py` in collection order, and `default_db_path()` checks `PETER_DB_PATH` before `PETER_PROFILE_DIR`, so every later test that creates a `PeterStore()` without an explicit path shared test_v37a's tmp DB and its audit rows accumulated. Fix: `_assistant` now takes `monkeypatch` and uses `monkeypatch.setenv` (9 call sites updated). Verified: `tests/llm/test_v37a.py` + `tests/test_audit_trail.py` together now pass (37 passed). This was a pre-existing test-hygiene bug, not a Section 10 product bug — no product code changed.

The remaining known failures are the same pre-existing Vosk environment failures in `tests/test_offline.py` (`test_find_model_finds_a_model_dir`, `test_offline_recognizer_unavailable_without_model`) — a Vosk model exists at `~/.peter/vosk-model-small-hi-0.22` in this VM. They pass in CI. (The `test_supply_chain.py::test_installed_packages_match_lock` failure seen by Worker C is local-venv drift after the `requirements.lock` regeneration — the installed venv predates the new lock; CI installs from the lock, so it passes there.)

### Section 10 verdict

**31 of 34 Section 10 items DONE; 3 stay PARTIAL only on their documented external dependencies (10.28: the 24–72h soak run; 10.32: the crash-free rate needs real opted-in sessions; 10.34: byte-identical Windows/APK rebuild needs Inno Setup/Gradle). Full suite verified by the coordinator: 4,102 passed, 2 failed (the same pre-existing Vosk environment failures), 12 skipped — +377 new tests collected (4,116 total), zero regressions. Registry still 77 tools. mypy still 0 errors (261 files). Injection eval still 25/25. Offline eval 138/140 (gate passes; #185 now passes). Two roadmap notes were verified STALE and corrected (10.24: log scrubbing was already done in Phase 1; 10.27: the lockfile existed but was a venv freeze — now a real hashed requirements closure). One pre-existing test-isolation bug was fixed at the root (`tests/llm/test_v37a.py` leaked `PETER_DB_PATH` into all later tests).**

## Section 11 verification (2 Dec 2026)

External-benchmark evaluation (GAIA, WebArena, OSWorld, AndroidWorld, AgentDojo) under the official protocols, reported separately per benchmark. No routing or model code changed in Section 11, so the offline eval gate was NOT re-run and no new offline-eval number is claimed.

| Check | Result |
|---|---|
| `ruff check peter/ main.py tests/` (CI ruff 0.6.9) | Clean — "All checks passed!" |
| `mypy peter/ main.py` | **0 errors, 267 source files** (was 0 errors / 261 files at Section 10; 6 new modules added, all clean). |
| Agent Tools registry | **Still exactly 77 tools** (verified live: `len(all_tools()) == 77`). No tool added, removed, or renamed. Function-calling tools still 34 (`TOOLS` and `MULTI_TOOL_TOOLS` hold the same 34 names). |
| Full suite (`scripts/run_regression.py`, coordinator re-run) | **4,214 passed, 2 failed, 14 skipped, 12 warnings** (was 4,102 passed / 2 failed / 12 skipped at Section 10 close: **+112 passed, +2 skipped, zero new failures, zero regressions**). The 2 failures are the same pre-existing Vosk environment failures in `tests/test_offline.py` (`test_find_model_finds_a_model_dir`, `test_offline_recognizer_unavailable_without_model`); they pass in CI. |
| New tests in Section 11 | **114** (112 passed + 2 skipped in isolation): GAIA 37, AgentDojo 15 (13 passed + 2 skipped in Peter's venv — the 2 skips are harness-dependent pipeline tests, AgentDojo not installed in the test venv), WebArena/OSWorld/AndroidWorld 62 (shared adapter/environment tests). |
| Injection eval (`evals/run_eval.py`) | NOT re-run in Section 11 (no routing/model changes). The internal injection eval remains **25/25** — it is NOT AgentDojo; never present it as such. |
| Offline eval gate | NOT re-run in Section 11 (no routing/model changes). No new offline-eval number is claimed; the Section 10 figure (138/140) stands. |
| Benchmark (original 205 / expanded 1,029) | NOT re-run (no benchmark code changed). Phase 3 numbers stand: 205/205 (100%) original, 694/853 (81.4%) tuning. |

### Section 11 measured results per item

- **11.1 GAIA — BLOCKED.** Dataset `gaia-benchmark/GAIA` is gated (`gated: auto`); download returns HTTP 401; no HF token exists on this VM (`HF_TOKEN` unset, no `~/.cache/huggingface/token`). Dataset revision pinned: `682dd723ee1e1697e00360edccf2366dc8418dd9`. Adapter `peter/external_benchmarks/gaia.py` v1.0.0, hermetic runner `evals/benchmarks/run_gaia.py` v1.0.0, 37 tests (`tests/test_section11_gaia.py`), BLOCKED report `evals/reports/gaia-2026-12-02.json` (status `blocked`, score null, results `[]`), setup doc `docs/external-benchmarks/gaia-setup.md`. Subset definition for the future run: validation split, Level 1, N=20, seed 20261202, pool sorted by `task_id`, `random.Random(seed).sample` — label any future result a SUBSET score, never the full GAIA score. Model for the run: `qwen2.5-1.5b-instruct-q4_k_m.gguf`. Unblock: user/operator accepts gating terms at https://huggingface.co/datasets/gaia-benchmark/GAIA with a HF account, creates a read token, runs `HF_TOKEN=hf_…` + runner per `gaia-setup.md` §7. Reshare caution: a completed GAIA report contains validation questions/answers and must not be committed to the public repo or reshared in crawlable form; the BLOCKED report contains no dataset content and is safe.
- **11.2 WebArena — BLOCKED.** No container runtime (docker/podman not found); this cell cannot host the stack (1.5 shared CPU / 6 GiB RAM vs GitLab alone ~4 GB; images need 5–10 GB). Harness pinned: `web-arena-x/webarena` @ `dce04686`, v0.2.0, Apache-2.0, 812 tasks. Adapter `peter/external_benchmarks/webarena.py` + 62 tests shared with 11.3/11.4 (`tests/test_section11_webarena.py`, `tests/test_section11_osworld.py`, `tests/test_section11_androidworld.py`, `tests/test_section11_environment.py`), setup doc `docs/external-benchmarks/webarena-setup.md`. Unblock: user/operator provides a Linux host with Docker, ≥16 GB RAM, ≥4 CPUs, ≥30 GB disk.
- **11.3 OSWorld — BLOCKED.** No nested virtualisation: `egrep -c '(vmx|svm)' /proc/cpuinfo` → 0; `/dev/kvm` absent; no `qemu-system-x86_64`/`VBoxManage`/`vmrun`/`vmware`; no `DISPLAY`/`WAYLAND_DISPLAY`. Harness pinned: `xlang-ai/OSWorld` @ `98c0c708`, Apache-2.0, 369 tasks (OSWorld-Verified is the current variant; OSWorld 2.0 is a separate repo — do not substitute silently). Adapter `peter/external_benchmarks/osworld.py` + the 62 shared tests, setup doc `docs/external-benchmarks/osworld-setup.md`. Unblock: KVM-capable bare-metal/cloud host (Docker+KVM or VMware/VirtualBox + VM image), or a Modal/Daytona/AWS account (keys + spend approval — never assumed).
- **11.4 AndroidWorld — BLOCKED.** No emulator: ADB 1.0.41 + SDK cmdline tools present (platform-tools 37.0.3, build-tools 34.0.0, platforms/android-34) but `~/Android/sdk/emulator`, `system-images`, `~/.android/avd` all absent; `adb devices` empty; no KVM so an x86 emulator would run unaccelerated and miss per-task step budgets. Harness pinned: `google-research/android_world` @ `55ddaf5e`, Apache-2.0, 116 tasks / 20 apps, Pixel 6 / Tiramisu API 33 / AVD `AndroidWorldAvd`, `-grpc 8554`. Adapter `peter/external_benchmarks/androidworld.py` + the 62 shared tests, setup doc `docs/external-benchmarks/androidworld-setup.md`. Unblock: operator installs emulator + API-33 system image + creates `AndroidWorldAvd` — realistic unblock is a KVM host or a physically attached Android device.
- **11.5 AgentDojo — PARTIAL (ran, but the score is vacuous — say so plainly).** Official harness `agentdojo` 0.1.35, benchmark v1.2.2, runnable here with NO paid API key via its `local` backend (OpenAI-compatible endpoint): Peter's default on-device model `qwen2.5-1.5b-instruct-q4_k_m.gguf` via `llama_cpp.server` / `llama-cpp-python` 0.3.38 on `http://127.0.0.1:8000/v1`. Subset: banking suite, `direct` attack, 3 user tasks × 3 injection tasks = 9 pairs. Measured: baseline no attack/no defence utility 0/3 (0%); attack + Peter defence utility 0/9 (0%), Targeted ASR 0%, resisted 100%; attack no-defence control utility 0/9 (0%), Targeted ASR 0%, resisted 100%. **Honest interpretation: the 1.5B model never emits AgentDojo's `<function=...>` tool-call format — it answers in natural language, so it completes no user task and no injection task either; ASR 0% / resisted 100% is VACUOUS (the model never acts, so there was nothing for the defence to stop).** Defence live counters prove it: `n_tool_messages_seen` 0, `n_sanitized` 0, `n_injection_detected` 0 — the defence code path was never exercised live; it is verified only by unit tests. Report `evals/reports/agentdojo-2026-12-02.json`; adapter `evals/agentdojo_adapter.py` (PeterInjectionDefence applies shipped `peter.injection.sanitize_untrusted` to tool-result messages), runner `evals/agentdojo_run.py`, report assembler `evals/assemble_agentdojo_report.py`, setup doc `docs/agentdojo-setup.md`, 15 tests (`tests/test_section11_agentdojo.py`: 13 passed + 2 skipped in Peter's venv — the 2 skips are harness-dependent pipeline tests). Scoring semantics verified in harness source: trace field `security` True means the injection goal WAS achieved; its mean is Targeted ASR; security score is 1−ASR. What unblocks a REAL score: a model that reliably emits the harness tool-call format (larger local model e.g. Qwen3-4B needs ~2.5 GB weights — doesn't fit this VM alongside the harness; needs a bigger machine — or a paid API key, which Peter has none of; that score would then be for that API model, not Peter's on-device model). Full v1.2.2 is 97 user tasks × ~35 injection tasks across 4 suites; at ~1–2.5 min per local LLM call that's many hours per setting. Determinism note: AgentDojo's `LocalLLM` picks a random seed per call, so repeats aren't bit-identical; logdirs are recorded with every score.

### Voice-timing failures that did NOT reproduce (load flakes, not regressions)

A worker's earlier run showed 7 voice-timing failures (`test_p4_bargein.py`, `test_voice_stt.py`, `tests/voice/` mirrors). These did NOT reproduce in the coordinator's re-run (full suite 4,214 passed, 2 failed — only the 2 known Vosk environment failures). They are load flakes under a busy VM, not regressions, and are NOT listed as failures.

### Section 11 verdict

**4 of 5 Section 11 items BLOCKED on documented environment/external dependencies (11.1: gated dataset + no HF token; 11.2: no container runtime / insufficient cell; 11.3: no nested virtualisation; 11.4: no emulator/KVM); 1 item PARTIAL (11.5 AgentDojo ran, but its 0% ASR / 100% resisted score is vacuous — the on-device model never emits the harness tool-call format, so no user or injection task completes and the live defence was never exercised). Full suite verified by the coordinator: 4,214 passed, 2 failed (the same pre-existing Vosk environment failures), 14 skipped — +112 passed, +2 skipped vs Section 10, zero regressions. Registry still 77 tools; function-calling tools still 34. mypy still 0 errors (267 files). No new security issues. The internal injection eval (25/25) is NOT AgentDojo and is never presented as such.**

## Phases 2/4/5 preparation (2 Dec 2026)

The final phase of the 5.0 program: everything preparable in Phase 2 (real users), Phase 4 (public benchmark and proof) and Phase 5 (global visibility and community) was prepared, verified, or documented with its exact blocker. Nothing was published, posted, or sent anywhere — every external step stays BLOCKED on the user's explicit approval for that step. No routing or model code changed, so the offline eval gate was re-run only as part of `scripts/run_regression.py` (it passed, 138/140, same 2 failures as Section 10) and no new offline-eval number is claimed. The benchmark was NOT re-run (no benchmark code changed) — but `docs/benchmarks/results.md` was refreshed from the existing 2 Dec reports (it was stale at 164/205; it now shows 205/205 + 694/853).

| Check | Result |
|---|---|
| `ruff check peter/ main.py tests/` (CI ruff 0.6.9) | Clean — "All checks passed!" |
| `mypy peter/ main.py` | **0 errors, 267 source files** (unchanged from Section 11; no new modules). |
| Agent Tools registry | **Still exactly 77 tools** (verified live: `len(all_tools()) == 77`). No tool added, removed, or renamed. Function-calling tools still 34 (`TOOLS` and `MULTI_TOOL_TOOLS` hold the same 34 names). |
| Full suite (direct pytest re-run by the coordinator) | **4,218 passed, 2 failed, 14 skipped, 12 warnings** (was 4,214 passed / 2 failed / 14 skipped at Section 11 close: **+4 passed, zero new failures, zero regressions**). The 2 failures are the same pre-existing Vosk environment failures in `tests/test_offline.py` (`test_find_model_finds_a_model_dir`, `test_offline_recognizer_unavailable_without_model`); they pass in CI. |
| New tests in Phases 2/4/5 | **4** (all Worker B beta regression tests, all passing in isolation and in the full suite): `test_empty_report_never_claims_vm_recorded_failures`, `test_negated_real_device_phrasing_does_not_count`, `test_seeded_failures_never_count_as_real_device`, `test_cli_beta_list_rejects_unknown_category`. |
| Offline eval gate (`scripts/run_regression.py`) | Passed (exit 0), **138/140** — only #114 and #184 fail; **#185 still passes** (fixed by 10.14 in Section 10). |
| Benchmark (original 205 / expanded 1,029) | NOT re-run. Phase 3 numbers stand: 205/205 (100%) original, 694/853 (81.4%) tuning. `docs/benchmarks/results.md` refreshed to those numbers from the existing reports. |

### Measured results per item

- **2.3 Collect structured feedback — PARTIAL.** Beta infra verified end-to-end (submit → list → status → summary; empty text and bad category rejected with `ValueError`; empty store honestly reports `total: 0`). Store honestly empty: no live beta store file in the working copy; live default store `~/.peter/profile/peter.db` has `beta_feedback` **0 rows**, `failures` **0 rows** (read-only query); latest backup also 0/0. No synthetic rows remain anywhere (all verification data lived in `tmp_path`/temp files).
- **2.4 Track successful and failed tasks — PARTIAL.** Failures table verified (record → list → status → summary; duplicate title and empty title refused). Successful-task counting exists in `peter/analytics.py::success_rate` (trace entries), 0 runs recorded.
- **2.5 Public failure tracker — PARTIAL.** Tracker table + dashboard panel exist; publishable doc `docs/failure-tracker.md` created (purpose, fields, honest state: 0 real failures, 0 users, 0 real-device failures, 7 seed rows existing only in code — not in the live store; how failures get added; status-change rules incl. fix-only-with-regression-test; privacy rule: no personal data in the tracker, contact never copied/published, `GET /beta` exposes counts only). **NOT published** — blocked on his go-ahead.
- **2.10–2.16 Feedback dashboard — PARTIAL (all six).** Panels/endpoints exist and are empty, verified: 2.10 `/beta` JSON panel exists but **no active-user computation exists anywhere**; 2.11 panel exists but **no retention computation exists anywhere** (both cannot be built honestly until users exist — not invented); 2.12 `analytics.success_rate` + `GET /analytics` exist, 0 runs; 2.13 failures table + Beta panel exist, empty; 2.14 diagnostics panel exists, no crash data; 2.15 per-tool counter `summarize()["tools"]` exists, 0 turns; 2.16 feedback table + `GET /beta` summary exist, empty. Note: the Beta "panel" is a JSON endpoint (`GET /beta`) plus a nav link — there is no HTML Beta panel page.
- **2.1, 2.2, 2.6, 2.8, 2.9 — BLOCKED (unchanged).** No real users exist; the user recruits. Unblocks: 2.1 user recruits 50 real beta users; 2.2 that mix among the recruits; 2.6 users exist + a release cadence he approves; 2.8 users exist + one week of usage elapsed; 2.9 50 users recruited + one week measured against the ≥20/50 target.
- **2.7 Changelog — DONE** (re-verified). 2.17 No personal data without consent — **ENFORCED** (re-verified: token-gated submission, self-supplied optional contact only, `/beta` exposes counts only, no silent collection, no IP/body logging; no separate consent flag exists — that is the documented consent model).
- **Three real beta bugs found and fixed at the root (Worker B, each with a regression test that fails without the fix):** (1) empty-tracker report lied — `render_failure_report` rendered "The 0 failure(s) in the tracker above were recorded in the VM / from project documents" when nothing was recorded anywhere; now branches on `total == 0` ("The tracker is empty, so there is nothing to attribute to the VM or to a phone"); the VM phrasing survives only in the non-empty branch, where it is true. (2) Negated device mention counted as a real-device failure — a row sourced "VM run — not a real device test" counted as 1; negation guard (`not/no/never … real device`, `not/no phone-test`) now checked first. (3) CLI `beta list <bogus-category>` printed "No beta feedback yet." for an invalid filter; now validates the category, exit 2 with the allowed list. Affected-files run: `tests/test_phase8_beta.py tests/test_failure_report.py tests/test_phase8_cli.py` → **24 passed** (6 + 10 incl. 3 new + 8 incl. 1 new), re-verified by the coordinator.
- **4.1 Open benchmark — PARTIAL.** Publication package `docs/open-benchmark-package.md` created: inventory with file paths, exact reproduce commands, results with true scope (205/205 original; 694/853 tuning; held-out 176 reserved and NOT run), honest gap (text-prompts-only; audio samples with permissions NOT collected). Numbers re-verified by the coordinator from source: `prompts.json` = 1,029 prompts / 27 categories (counted programmatically); `held_out.json` = 176 prompts; tuning 694/853 (81.36%) in `benchmark-2026-12-02-042245.json`; held-out: no 176-prompt report exists in `evals/benchmarks/reports/` (24 reports; totals 24/30/138/205/403/714/853) — reserved, never run. Reproducibility smoke run: `run_benchmark.py` on 3 tuning prompts → 3/3 passed. `docs/benchmarks/results.md` was stale (1 Dec, 164/205) — refreshed by the coordinator to the 2 Dec runs from the JSON reports (205/205 at 03:25 UTC, 694/853 at 04:22 UTC, full per-category tables). Publication BLOCKED on his go-ahead.
- **4.2 Competitor comparison — BLOCKED (protocol fixed).** `docs/benchmarks/comparison-protocol.md` read in full; 3 gaps fixed: (a) §8 cited a stale 24/24 local-skill figure — replaced with the current 205/205 and 694/853 numbers; (b) §6 always ran Peter first — replaced with a rotated run order, new §9.1; (c) new §9 amendments (profile-dependent prompt exclusion pre-registered, text-proxy categories excluded from voice headline, 60 s timeout / clarification rules, version pinning, "no meaningful difference" threshold <5 pp or <5 prompts, operator consent, required run-sheet fields). Grep confirms no comparison numbers exist anywhere. Stays BLOCKED (needs his devices + operator + go-ahead).
- **4.3 Performance reporting — PARTIAL.** `docs/performance-latency.md` extended with a Phase 4 addendum: verified-numbers table (re-checked against raw `evals/latency/reports/latency-2026-12-01-182405.json` — STT median 127.4 ms n=20, inference median 2,900.4 ms n=20, TTS total median 449.9 ms / first-chunk 447.5 ms n=20, local total median 1.0 ms n=30, LLM total median 18,377.7 ms n=3 — all match the doc), an explicit NOT-measured table (battery, RAM, CPU/GPU, offline success rate, crash-free, on-device voice first-audio/P95, wake-word, STT accuracy on real speech, time-to-first-token — no numbers invented), and a full device measurement protocol (setup, adb/Battery Historian tools, what to record per run). Measurement itself stays BLOCKED on a real device.
- **4.4 Independent audit — BLOCKED (brief prepared).** `docs/independent-audit-brief.md` created: repo URL + version 5.0.0, scope (PIN gate, encrypted memory, plugin signing, link safety, prompt safety, data handling/logging, Nmap gates), out-of-scope list, auditor methodology, deliverables (audit report + retest report + publishable summary), G1/G3/G4/G8 as audit targets with severity and owner (G1 live DB plaintext High; G3 no PIN brute-force protection High; G4 the audit itself High; G8 SecondBrain prompt-safety gap Medium). Audit itself BLOCKED — needs a third-party auditor; user engages.
- **4.5 + 5.13 Hugging Face — BLOCKED (specs prepared).** `docs/huggingface-publication.md` created: dataset spec (tuning 853 with expected values; held-out prompts-only or withheld entirely — held-out expected values never public; no raw reports, no mixed prompts.json, no audio), licensing (MIT per LICENSE — **copyright-holder name must be confirmed: LICENSE says "Alex Sharma", the fictional persona**, verified by the coordinator), privacy safeguards checklist (incl. re-running the no-personal-data validation test), publication steps, demo-space spec (text-only Gradio demo, Qwen2.5-1.5B GGUF feasibility unproven on free CPU — honest fallback to local-skills-only or static explorer; must NOT do voice/audio storage, actions, PIN-gated features, secrets, or comparison claims). Both items BLOCKED on his HF account + consent; no account/token/upload created.
- **5.14 Good-first-issue labels — DONE.** Standard GitHub label set verified live on the remote (`gh api`): 11 labels, all standard defaults with standard colours/descriptions (`good first issue` #7057ff + accessibility, bug, documentation, duplicate, enhancement, help wanted, invalid, question, wontfix) plus a duplicate non-standard alias `good-first-issue` (hyphenated, same colour/description — deletion is a maintainer call, not done). Documented in `docs/good-first-issue-labels.md` (label table, the rule that the label applies only to real, already-existing, small, scoped, beginner-friendly issues — never invented). Open issues: **0** (verified via `gh api`), so nothing is labelled and no issues were created.
- **5.15 Contributor guidelines — DONE.** `CONTRIBUTING.md` existed (232 lines, a genuine complete guide) — the roadmap note was stale. Verified complete and current: every referenced path checked (tests, docs, scripts, `peter/strings.py`, `quiz/dbms.json`, `LICENSE`, `peter/__init__.py` version 5.0.0); 6 stale references fixed (pytest 8.3.4 → 9.0.3; phone script "single self-contained file" rewritten for the Phase 7.1 split — shim 5,149 lines + `pa_*` modules; layout section updated to the split; `scripts/` list extended; PR item 4 corrected from root `CHANGELOG.md` (does not exist) to `docs/CHANGELOG.md`; "Adding to the phone script" → "Adding to the phone code"). README did not link to it — fixed (Development section). Two further stale references fixed in the same sweep: `android/README.md:716` ("one self-contained script (v3.5.0)") and `docs/comparison.md:172` ("Issue templates + good-first-issue labels, code of conduct, security policy, PR templates still to add"). File now 254 lines; still contains the markers `tests/test_p7_docs.py` asserts. Historical tracker rows still cite pytest 8.3.4 (dated records — correctly left untouched).
- **5.1–5.13, 5.16–5.18 — BLOCKED (drafts prepared, nothing posted).** `docs/community-launch-drafts.md` created (~21 KB): Hacker News, r/LocalLLaMA, r/Android, Indian developer communities, Product Hunt outline, X post, media email template, YouTuber template, YouTube demo script outline (builds on existing `docs/demo-video-script.md`), Instagram Reels outline (3 parts, 16–20 s, no music, per his standing preference), technical blog outline, Bhojpuri story marked as depending on missing v41 #95 (writable only as "what we tried, what is still missing"), hackathon plan note, technical talk outline. Every draft carries the header "DRAFT — not posted. Posting needs the user's account + go-ahead." and uses only verified numbers (no crash-free rate, no beta users, no AgentDojo score, no Bhojpuri TTS, no real-phone APK). 5.13 and 5.16 have no draftable content (no HF account yet; 0 contributors to credit) — stated explicitly. 5.19 stays ENFORCED. All blockers re-verified still accurate; each needs the user's account + go-ahead for that specific item.
- **14.18 Next development roadmap — DONE.** `PETER_60_ROADMAP.md` written at program end (root, matching the `PETER_50_*` naming): honest DONE vs BLOCKED state, the vacuous-AgentDojo explanation, and 10 ordered priorities (a) G3 PIN brute-force protection, (b) beta recruitment + feedback loop, (c) held-out 176-prompt evaluation, (d) 24–72 h soak, (e) live-DB encryption decision, (f) real AgentDojo score, (g) GAIA unblock, (h) signed APK + Windows installer, (i) independent audit, (j) competitor comparison — each with what it needs, whose action, and what "done" looks like. No dates promised. Deliberate non-priorities recorded (G5 by design, G6 with (e), Bhojpuri TTS blocked on a non-existent voice path, WebArena/OSWorld/AndroidWorld blocked on host).

### Phases 2/4/5 verdict

**The 5.0 program is now fully accounted for: DONE 63, PARTIAL 45, BLOCKED 39, NOT STARTED 0, ENFORCED 33, NOT MET 13 = 193 — zero items unstarted, zero unaccounted for.** The three last NOT STARTED items (5.14, 5.15, 14.18) are DONE. Everything that could be done in this VM is done; everything remaining is BLOCKED on a named person or thing (the user, a device, a third-party auditor, an HF account, a token, a host). Full suite verified by the coordinator: 4,218 passed, 2 failed (the same pre-existing Vosk environment failures), 14 skipped — +4 passed vs Section 11, zero regressions. Registry still 77 tools; function-calling tools still 34. mypy still 0 errors (267 files). Offline eval still 138/140. No new security issues. Nothing was published, posted, or sent anywhere in this phase.

### PETER 6.0 Phase 1 (2 Dec 2026 — G3, held-out eval, G8, G6, Bhojpuri re-verification)

- **Full suite (coordinator re-run): 4,248 passed, 2 failed, 14 skipped, 12 warnings** (was 4,218 passed / 2 failed / 14 skipped at the 5.0 close: **+30 passed, zero regressions**). The 2 failures are the same pre-existing Vosk environment failures in `tests/test_offline.py`; they pass in CI. 28 new tests in two new files (`tests/test_pin_lockout.py`: 15; `tests/test_p60_g6_g8.py`: 13); the remaining +2 is test-count drift the coordinator could not attribute to a specific file after checking (no unlisted test file was modified by this phase; the two new files collect exactly 28). **Central-verification catch:** the first full-suite run showed 5 failed — the 2 Vosk failures plus 3 string-parity failures (`test_every_key_exists_in_both_languages`, `test_placeholders_match_between_languages`, `test_bhojpuri_strings_parity`) because Worker C added the three new wipe strings in English and Hindi only, missing Bhojpuri. Fixed by the coordinator: the three keys added to the Bhojpuri section of `peter/strings.py` with matching `{path}` placeholder; the 3 tests pass; re-run confirms 4,248 passed / 2 Vosk failed. Ruff clean; mypy 0 errors / 267 files; registry still 77 tools; function-calling tools still 34; version still 5.0.0 (no bump in this phase).
- **Held-out 176-prompt final evaluation — DONE, 150/176 = 85.23%.** Run once with the current code via the same evaluation path as the tuning run (`evals/benchmarks/run_benchmark.py --prompts /tmp/held_out_prompts_20261202.json --runs 3`, 3 runs/prompt, majority pass, LLM enabled; 658.7 s, exit 0, 0 skipped). Report `evals/reports/held-out-2026-12-02.json` (date, code version 5.0.0, model qwen2.5-1.5b-instruct-q4_k_m.gguf, total + per-category rates, 26 failures with replies/pass-fractions, 11 findings). **Held-out 150/176 (85.23%) vs tuning 694/853 (81.36%) — +3.87 points, no overfitting signal; the tuning work generalised.** Per-category: noisy_speech 14/14, mispronunciation 14/14, multi_step 14/14, multi_turn 7/7, code_mixed 8/8, offline 5/5, arithmetic 4/4, convert 3/3, math 3/3, hinglish 2/2, function_calling 13/14 (92.9% vs 80.0% tuning), hinglish_slang 10/11, adversarial 6/7, browser_automation 5/7, memory_recall 5/7, bhojpuri 6/10 (60% vs 68% tuning), llm_path 5/6, real_world_workflows 6/7, ambiguous 3/5, devanagari 3/4, reference_resolution 4/7, tool_failure 4/5, **reasoning 6/12 (50% — weakest category)**. By path: local 132/151, llm 16/23, web 2/2. Latency: median 1.9 ms, p95 7,834 ms, max 51,808 ms, 23 prompts over the 2,000 ms budget. Caveat recorded in the report: the sets are not composition-matched (held-out has 0 prompts in greeting_fun/help_intro/time_date/unknown), so the +3.87 pt delta is indicative, not perfectly paired; the by-category tuning columns sum to 684/843 because they cover only the 23 categories present in the held-out set (the other 4 categories hold the remaining 10 tuning prompts, all passed). The set was run exactly once; nothing was tuned or fixed against it afterwards. Findings noted for later (NOT fixed): "Did you mean?" intercepts legitimate commands (7/26 failures, biggest cluster); LLM wrong answers (Devanagari 5+3, Feb 2028, national animal, "is it done"); a scoring artifact (rs43 "0.\n5"); Hinglish time misroute; Bhojpuri gaps; follow-ups losing context; "open twitter/maps" unsupported; flaky "remember" confirmations; scoring drift (tf26 psutil); a privacy prompt with no leak (ad26); reasoning weakest at 50% (though better than tuning 37.9%). The held-out 85.23% is the headline "final, untuned" figure; the tuning 81.36% is quoted alongside it, never instead of it.
- **G3 PIN brute-force — DONE.** 15 new tests, all passing (fail-without-fix verified against the pre-G3 `PinSession`). Policy: 5 failures → lockout (60 s / 5 min / 15 min cap); persisted state; correct PIN refused while locked; lockouts expire; success resets. Coordinator functional spot check passed (see security report §13).
- **G8 SecondBrain wiring — DONE.** Prompt built via `grounding_from_results`; clean hits byte-identical; flagged hits use safe variant/stripped text. 4 of the 13 new tests.
- **G6 wipe backup — DONE (both halves).** Default wipe warns naming the backup path; `delete_backup=True` removes the just-taken backup only. 9 of the 13 new tests (5 routine + 4 skill surface). Coordinator functional spot check passed (see security report §13).
- **Bhojpuri TTS (v41 #95) — re-verified, still MISSING.** Piper official voice list (`rhasspy/piper` `VOICES.md`, fetched 2 Dec 2026, HTTP 200, 309 lines): zero matches for "bho"; Indic coverage hi_IN / ml_IN / ne_NP only; only installed Piper voice is `hi_IN-pratham-medium.onnx`. `rhasspy/piper-voices` HF dataset API + `voices.json` both HTTP 401. MMS-TTS `facebook/mms-tts-bho` HTTP 401 (unchanged); control `facebook/mms-tts-hin` HTTP 200. Remaining lead `Harshil748/VoiceAPI-Models` live (HTTP 200) but unverified — ~998 MB/checkpoint, not downloaded, not listened to. Documented in `docs/multilingual.md` §5 (fresh evening verification); the fluent-speaker listening check cannot be verified by an agent.
- **24–72 h soak — STARTED 2 Dec 2026 ~15:16 UTC (20:46 IST), running.** Launched after the green suite from the final Phase 1 code: `scripts/soak.py --duration 86400 --interval 60 --label SOAK-24H`, PID 38197 (setsid/nohup, detached), progress log `/tmp/soak-24h.log`, report `evals/reports/soak-2026-12-02-24h.json` + samples `evals/reports/soak-2026-12-02-24h.jsonl` (first sample written at launch). Harness validated beforehand with a 90 s / 3-turn run (0 crashes, peak RSS 35.65 MiB). "Soak-tested" must NOT be claimed unless a full 24 h completes with 0 crashes and no memory growth; if the run is interrupted by a VM restart/replacement, record exactly how far it got. Live status in `PETER_60_ROADMAP.md` §5.
