# PETER 4.1 Test Report — Baseline (1 Dec 2026)

## Full suite run (coordinator, re-run from the 4.0 claim)

- Command: `/home/hatch/workspace/peter-test-venv/bin/python -m pytest tests/ -q
  -p no:cacheprovider` in `/home/hatch/workspace/github-projects/jarvis-voice-assistant/`
- Duration: 207.21 s. Python 3.12 (venv). Collection: **1,772 tests**.
- Result: **1,762 passed, 1 failed, 9 skipped, 0 errors.**
- Warning: 1 pre-existing onnxruntime CUDA-provider warning
  (`tests/android/test_android_v33.py::test_hotword_real_model_scores_silence_low` —
  CUDAExecutionProvider not available; CPUExecutionProvider used instead).

## The one failure

`tests/test_store_migration.py::test_expenses_store_parity`

- The test adds expenses dated 30 Nov 2026 and asserts the month summary is 150.0;
  it got 0.0. The month summary uses the current date, so the test passed on
  30 Nov (month = November) and fails from 1 Dec onward (month = December).
- Diagnosis: a date-dependent test bug, not a product bug. Fix (P0 item 7): make
  the test date-relative (use the current date for the expenses, or pass an
  explicit reference date to the summary).
- Consequence: the 4.0 figure "1,763 passed + 9 skipped, 0 failed" was true on
  30 Nov and is date-dependent. True current numbers are 1,762 passed, 1 failed,
  9 skipped. No other failure exists.

## Skipped (9, all pre-existing and honest)

- 4 Playwright tests skip (Chromium binary download failed twice in this VM).
- 5 Kotlin tests skip (JVM loopback TCP blocked by the VM sandbox).
- Per the 4.0 tracker; the coordinator's run shows the same 9 skips.

## Collection cross-checks

- Worker C independently collected **1,772 tests** via `pytest --collect-only`
  (same total: 1,762 + 1 + 9).
- Tests by area (worker C, `def test` counts): `tests/android/` 268,
  `tests/llm/` 74, `tests/memory/` 53, `tests/tools/` 81, flat `tests/test_*.py`
  1,158. Voice: pipeline 23, realtime 24, STT 18, retrain 16, VAD 9, Hinglish 17.
- Worker A could not run pytest in its environment (no pytest installed there);
  its "not verified" rows were reclassified by the coordinator using this run.

## Measured evidence carried from 4.0 (not re-run here; cited from reports)

- Public benchmark re-run (Phase 8): 24/24 prompts, task success 1.0
  (`evals/reports/benchmark-phase8-2026-11-30.json`).
- Quality eval: 84 entries, traps 13/13 refused, hallucination 0.0 measured
  (`evals/reports/quality-2026-11-30.json`).
- Offline eval gate: 200 prompts, 138/140 scored (2 pre-existing prompt mismatches).
- Function-calling probe (real Qwen2.5-1.5B): shipped 6-tool set 6/6 (100%);
  wider sets F6 16/18 (88.9%), A8 20/24 (83%), C12 29/36 (81%), D14 34/42 (81%)
  — all below the 90% ship bar.
- Wake-word on TTS clips: TPR 1.00 (pass), FAR 0.38 (FAIL, target ≤0.05),
  "peter pan" false-trigger 0.83 (FAIL, target <0.50).
- Embeddings: related 0.846 vs unrelated 0.808 (nearly no separation), top-1 9/12;
  MiniLM never loaded (see tracker item 80).

## What "green" means for 4.1

The suite is green when the run shows 0 failed (currently 1 failed — the
date-dependent test above). Every 4.1 phase must end with a full-suite run at
0 failed before any push, and the true counts (passed/failed/skipped) must be
reported, never the 30 Nov figures.

## P0 close-out runs (coordinator, 1 Dec 2026)

### Main repo full suite — GREEN
- Command: `/home/hatch/workspace/peter-test-venv/bin/python -m pytest tests/ -q
  -p no:cacheprovider` in the repo dir (venv Python 3.12).
- Result: **1,764 passed, 9 skipped, 0 failed** (1,773 collected, 156.92 s,
  1 warning — the pre-existing onnxruntime CUDA-provider warning).
- Collected grew 1,772 → 1,773: one new test
  (`test_status_reports_no_backend_when_backends_absent`, P0 round 2).
- The 9 skips (measured with `-rs`): 4 Playwright (no Chromium binary);
  `tests/test_v33.py:434` (onnx missing/unusable); `tests/test_v34.py:408`
  (tesseract not installed); `tests/test_v35a.py:241` (llama_cpp installed —
  the test skips when it is present); `tests/test_v35a.py:351` (a PDF reader
  is installed); `tests/test_embeddings_real.py:198` (needs the MiniLM download).
- Correction to the audit baseline description: the audit said the 9 skips were
  "4 Playwright + 5 Kotlin". Measured now: no Kotlin test skips — the 57 Kotlin
  APK tests in `tests/android/test_v37_apk.py` + `test_v38_apk.py` all pass in
  the dev venv (57 passed, 25.43 s). The audit's skip characterisation was
  wrong; the count (9) matched by coincidence.

### Fresh-clone re-run — GREEN
- Method: clean copy via rsync with .gitignore/local-only excludes
  (personal-data check: 0 hits for `my_info_private.json` / `config.json` /
  `knowledge.json` / `*key*.txt` / `*token*.txt`; fixture
  `fictional-profile.json` present); fresh venv; `pip install -r
  requirements.txt -r requirements-dev.txt` (exit 0).
- Result: **1,754 passed, 19 skipped, 0 failed** (1,773 collected, 96.41 s).
- The 19 skips (measured with `-rs`): 4 Playwright; decoded-model absent
  (`tests/test_v33.py:309`, `tests/android/test_v33.py:516`); openwakeword
  absent ×2; PIL absent (`tests/test_v34.py:406`); profile files absent
  (`tests/memory/test_profile.py:314`); reportlab absent
  (`tests/test_devsec_coding.py:77`); MiniLM (`tests/test_embeddings_real.py:198`);
  PDF reader present (`tests/test_v35a.py:351`); piper absent ×2; soundfile
  absent ×4.
- The 12 first-run failures and their fixes (all verified in the re-run):
  1. Profile files absent → skip guard (`test_profile.py`).
  2. Benchmark fixture excluded by gitignore → renamed to
     `fictional-profile.json` + seeder mapping in `run_benchmark.py`.
  3. Desktop headless expectation vs shipped `pyautogui` → test fixed to match
     shipped requirements + companion test.
  4. `reportlab` absent → `importorskip`.
  5. Decoded hotword model absent → skip guard.
  6–7. `piper-tts` absent → `importorskip` ×2.
  8. `webrtcvad` unimportable → `setuptools<81` in `requirements.txt`
     (verified by import; unpinned setuptools 84.2.1 does NOT fix it).
  9–12. `soundfile` absent → `importorskip` ×4.
- "Green" for 4.1 is now: main repo 0 failed AND fresh clone 0 failed. Both
  hold after P0.

## P1 close-out runs (coordinator, 1 Dec 2026)

### Main repo full suite — GREEN (after one fix)
- Command: `/home/hatch/workspace/peter-test-venv/bin/python -m pytest tests/ -q
  -p no:cacheprovider` in the repo dir (venv Python 3.12).
- First run after the three P1 workers finished: **1 failed, 1,801 passed,
  9 skipped** (1,811 collected, 179.50 s).
  Failure: `tests/test_v32.py::test_good_morning_routine` (AssertionError).
  It passed in isolation. Bisect: the polluter was the new
  `tests/test_benchmark_p1.py::test_multi_step_live_loop` — it calls
  `make_assistant()`, which sets `os.environ["PETER_PROFILE_DIR"]` to its
  temp dir and never restores it, so the next test loaded config from a
  deleted temp dir. Fix (test-only): save/restore the variable in the
  test's `finally`. The polluting group then passed 49/49.
- Second run (after the fix): **1,802 passed, 9 skipped, 0 failed**
  (1,811 collected, 161.31 s, 1 warning — the pre-existing onnxruntime
  CUDA-provider warning). +38 tests vs P0 (7 failure-report + 18 soak +
  13 benchmark). No other failure exists.

### Targeted runs (coordinator re-runs of each worker's tests)
- `tests/test_failure_report.py`: 7 passed.
- `tests/test_soak.py`: 18 passed.
- `tests/test_benchmark_p1.py` + `tests/test_benchmark.py`: 30 passed.

### Benchmark v2 baseline (worker run, verified by the coordinator re-reading the report file)
- Report: `evals/benchmarks/reports/benchmark-2026-12-01-065214.json`
  (1 Dec 2026, LLM enabled, 3 runs/prompt, ~7.5 min, Python 3.12.3).
- **205 attempted, 0 skipped, 164 passed, task success 0.80.**
  Per-category: noisy-speech 41/45, mispronunciation 17/45, Hinglish slang
  41/45, multi-step 36/40; all original categories 100% except `unknown`
  0/1 (b30 — the LLM answered unknown gibberish confidently instead of
  clarifying). Latency: median 1.6 ms, p95 6842.0 ms, max 22390.7 ms;
  16 prompts over the 2000 ms budget (the LLM-path ones). 41 failures
  listed in the report. The drop from the v1 24/24 headline is the new
  categories measuring real gaps, not a regression — 29 of the original 30
  pass (only b30 fails).

### Soak smoke run (worker run, verified by the coordinator re-reading the report file)
- Report: `evals/reports/soak-smoke-2026-12-01.json` (+ `.samples.jsonl`,
  12 samples). 120.9 s actual, label SMOKE.
- **12 turns run, 0 failed, 0 crashes. RSS peak 31.72 MiB / mean 31.62
  MiB. CPU peak 32.1% / mean 2.72%. Turn latency mean 56.6 ms / p95
  334.5 ms. Battery: unavailable (no sensor on this VM).** Explicitly
  labelled SMOKE — not a 24–72h run.

## P2 close-out runs (coordinator, 1 Dec 2026)

### Main repo full suite — GREEN
- Command: `/home/hatch/workspace/peter-test-venv/bin/python -m pytest tests/ -q
  -p no:cacheprovider` in the repo dir (venv Python 3.12).
- Result: **1,921 passed, 9 skipped, 0 failed** (1,930 collected,
  183.32 s, 1 warning — the pre-existing onnxruntime CUDA-provider
  warning). +119 tests vs P1 (24 injection/audit + 44 undo/exports/
  consent/updates/installer + 51 confirm/execute/PIN/self-check/
  prompt-safety).
- The three workers' own full runs each showed 1–3 failures
  (test_phase8_reliability supervisor, test_voice_stt timing 515 ms vs
  500 ms budget, test_confirm_window expiry, test_android_sync clipboard):
  none reproduced in this clean run. All were ordering/timing flakes
  under concurrent-edit load while the other workers were still editing,
  not regressions from the P2 changes.

### Targeted runs (coordinator re-runs of each worker's tests)
- `tests/test_injection_wiring.py` + `tests/test_audit_chain.py`:
  24 passed.
- `tests/test_p2_undo.py` + `tests/test_p2_encrypted_export.py` +
  `tests/test_p2_crash_consent.py` + `tests/test_p2_update_verification.py` +
  `tests/test_p2_installer.py`: 44 passed.
- `tests/test_confirm_window.py` + `tests/test_execute_permission.py` +
  `tests/test_pin_challenge.py` + `tests/test_self_checks.py` +
  `tests/test_prompt_safety.py`: 51 passed.

## P3 close-out runs (coordinator, 1 Dec 2026)

### Main repo full suite — GREEN (after one real fix)
- First run: **2,049 passed, 9 skipped, 1 FAILED** (2,059 collected,
  287.47 s). The failure was real, not a flake:
  `tests/test_wave6.py::test_new_phase1_modules_have_no_bare_except` —
  worker C's new `hybrid_retrieve` added 3 broad `except Exception`
  handlers to `peter/embeddings.py`, which the F1.12 test forbids for
  that module. Coordinator fix: narrowed all three to typed
  exceptions (`(sqlite3.Error, AttributeError, TypeError, ValueError)`
  for the FTS search; `(OSError, ValueError, RuntimeError, ImportError,
  TypeError)` for the embed calls — the file's own established pattern
  for model-load failures), with comments stating the degradation
  behaviour. Zero `except Exception` lines remain in the file.
- Second run (after the fix): **2,050 passed, 9 skipped, 0 failed**
  (2,059 collected, 271.87 s, 1 warning — the pre-existing onnxruntime
  CUDA-provider warning). +129 tests vs P2 (58 providers/routing +
  26 agent/function-calling + 41 memory/tokens + 4 coordinator
  brain-gate tests).

### Targeted runs (coordinator re-runs of each worker's tests)
- `tests/test_p3_providers.py` + `tests/test_p3_routing.py` +
  `tests/test_phase7_model_selector.py`: 64 passed.
- `tests/test_p3_agent.py` + `tests/test_p3_function_calling.py` +
  `tests/test_v38a.py` + `tests/llm/test_v37a.py` + `tests/test_agent.py`:
  77 passed.
- `tests/test_p3_memory.py` + `tests/test_p3_tokens.py`: 41 passed.
- `tests/test_p3_brain_gate.py` (coordinator) + `tests/test_brain.py` +
  providers/routing/memory/tokens/agent/function-calling files: 138 passed.
- Probe report re-read from disk (`evals/reports/tools-2026-12-01.json`):
  F6 17/18, A8 23/24, C12 35/36, D14 42/42 value-exact; action-correct
  18/18, 24/24, 36/36, 42/42 — matches the worker's report exactly.

## P4 close-out runs (coordinator, 1 Dec 2026)

### Main repo full suite — GREEN
- Command: `/home/hatch/workspace/peter-test-venv/bin/python -m pytest tests/ -q
  -p no:cacheprovider` in the repo dir (venv Python 3.12).
- Result: **2,150 passed, 9 skipped, 0 failed** (2,159 collected,
  326.39 s, 1 warning — the pre-existing onnxruntime CUDA-provider
  warning). +100 tests vs P3 (40 barge-in/mic-recovery/latency +
  37 voices/denoise + 19 languages/STT/code-mixed + 4 coordinator
  speech-rate wiring tests). No failures to fix this phase.

### Targeted runs (coordinator re-runs of each worker's tests)
- `tests/test_p4_bargein.py` + `tests/test_p4_mic_recovery.py` +
  `tests/test_p4_latency.py`: 40 passed.
- `tests/test_p4_voices.py` + `tests/test_p4_denoise.py`: 37 passed.
- `tests/test_p4_languages.py` + `tests/test_p4_stt_measure.py` +
  `tests/test_p4_codemixed.py`: 19 passed.
- `tests/test_p4_speech_rate.py` (coordinator) + `tests/test_p4_voices.py` +
  `tests/test_p4_denoise.py`: 41 passed; `-k config`: 24 passed.
- STT results JSONs re-read from disk (`evals/voice/bhojpuri_stt_proxy_results.json`,
  `evals/voice/hindi_stt_expanded_results.json`): Bhojpuri mean WER 0.296
  (n=24), Hindi mean WER 0.033 (n=15) — match the worker's report.
  Name check on `evals/voice/codemixed_results.json`: zero occurrences
  of the user's name (redaction to `<name>` verified).

## P5 close-out runs (coordinator, 1 Dec 2026)

### Main repo full suite — GREEN
- Command: `/home/hatch/workspace/peter-test-venv/bin/python -m pytest tests/ -q
  -p no:cacheprovider` in the repo dir (venv Python 3.12).
- Result: **2,308 passed, 9 skipped, 0 failed** (2,317 collected,
  417.13 s, 1 warning — the pre-existing onnxruntime CUDA-provider
  warning). +158 tests vs P4 (35 Google providers/Gmail + 15 Android
  surface + 75 smart-replies/screen/notifications + 33 offline-maps/
  fall-validation). The known flaky
  `test_android_sync.py::test_live_clipboard_and_notify_over_channel`
  (race in its own fixture) did NOT fail in this run.

### Targeted runs (coordinator re-runs of each worker's tests)
- `tests/test_p5_google_providers.py` + `tests/test_p5_gmail_send.py`:
  35 passed. Library check: `googleapiclient`, `google_auth_oauthlib`,
  `google.auth` all absent from the venv — stdlib-only OAuth2 was
  necessary, not a preference.
- `tests/test_p5_android_surface.py`: 15 passed (structural checks only
  — XML well-formedness, manifest declarations, class/resource
  references; prove consistent wiring, not compilation).
- `tests/test_p5_smart_replies.py` + `tests/test_p5_screen.py` +
  `tests/test_p5_notifications.py`: 75 passed.
- `tests/test_p5_offline_maps.py` + `tests/test_p5_fall_validation.py`:
  33 passed. `evals/fall_validation.json` re-read from disk:
  sensitivity 0.0, specificity 1.0, falls_total 4192 — matches the
  worker's report; dataset deleted from /tmp after the run (only a
  507-byte inspect script remains).

## P6 close-out runs (coordinator, 1 Dec 2026)

### Main repo full suite — GREEN
- Command: `/home/hatch/workspace/peter-test-venv/bin/python -m pytest tests/ -q
  -p no:cacheprovider` in the repo dir (venv Python 3.12).
- Result: **2,339 passed, 9 skipped, 0 failed** (2,348 collected,
  590.60 s, 8 warnings — 1 pre-existing onnxruntime CUDA-provider
  warning + 7× the `get_sentence_embedding_dimension` FutureWarning
  from `peter/embeddings.py:299`). +31 tests vs P5 (7 errors + 10 WAL
  + 3 profile + 6 MiniLM retry + 5 website = 31, exact). The 3 flaky
  voice timing tests from worker D's run and the known flaky
  `test_android_sync.py::test_live_clipboard_and_notify_over_channel`
  all passed on this quiet-machine run — confirming they are load
  flakes, not regressions. Worker B's full-suite run under load had
  2,327 passed / 5 failed (all 5 re-ran green) / 9 skipped; all 5
  pass in this run.

### Targeted runs (coordinator re-runs of each worker's tests)
- `tests/test_p6_errors.py`: 7 passed (worker A; ToolError structured
  detail, hierarchy membership incl. dual `RuntimeError` base).
- `tests/test_p6_wal.py` + `tests/test_p6_profile.py`: 13 passed
  (worker D).
- `tests/test_p5_minilm_retry.py`: 6 passed in 65.11 s (triage item
  80; real 384-dim MiniLM embedding, related 0.9171 vs unrelated
  0.0774).
- `tests/test_v35a.py`: 64 passed, 2 skipped (coordinator). The 21
  failures worker C saw mid-session were a transient state of worker
  A's narrowing (except tuple missing `PdfReadError`); worker A fixed
  it properly by importing `PdfReadError` in `secondbrain.py`.
- Ruff (coordinator re-run): `ruff check peter/ main.py tests/` →
  `All checks passed!`
- `tests/voice/` (worker D's move): 197 passed, 3 failed under heavy
  load in the worker's run; all 3 pass in the coordinator's quiet
  full-suite run above.

### Fresh-clone note (from the item-11 rewrite worker, REPORT.md §6)
- A fresh clone of the P3 history was never green: the rewritten clone runs
  2,503 passed / 26 failed / 14 skipped, and the original clone fails 32 in
  the same files (rewrite broke 0, fixed 6). The P3 "2,050 tests passing"
  figure was a working-copy run.
- The 26 failures are all pre-existing fresh-clone/environment/stale-test
  issues: 8 fresh-clone vs working-copy gaps (script exec bits 100644 vs
  770; `config.json` vs `config.example.json` differ; `ci.yml`
  working-copy-only), 6 VM-environment (real models/packages present),
  5 stale flat tests asserting old "Alex" strings, 1 local-profile leak,
  1 secret-scanner fixture, 5 others identical in both clones. P6
  follow-up triage (spawned 1 Dec 2026) is fixing what is fixable in the
  working copy; fixes ride in the P7 push.

## P7 close-out runs (coordinator, 1 Dec 2026)

### Main repo full suite — GREEN
- Command: `/home/hatch/workspace/peter-test-venv/bin/python -m pytest tests/ -q
  -p no:cacheprovider` in the repo dir (venv Python 3.12).
- Result: **2,370 passed, 9 skipped, 0 failed** (2,379 collected,
  231.02 s, 8 warnings — 1 pre-existing onnxruntime CUDA-provider
  warning + 7× the `get_sentence_embedding_dimension` FutureWarning).
  +31 tests vs P6 (19 plugin + 12 docs = 31, exact). The known flaky
  voice timing tests and `test_live_clipboard_and_notify_over_channel`
  all passed on this run.

### Targeted runs (coordinator re-runs of each worker's tests)
- `tests/test_plugins.py` + `tests/test_phase7_plugins.py`: **90 passed**
  (was 71; +19 new: 11 signing + 6 isolation + 2 marketplace).
  Ruff clean on all touched files.
- `tests/test_p7_docs.py`: **12 passed** (Hindi doc coverage, real
  paths, no stale `3.8.1`/`peter-assistant`, installer version match,
  local CONTRIBUTING/template presence).
- P6 follow-up fixes: exec-bit ×3 + tile-icon ×1 — **4 passed**;
  ruff clean. 30 canonical-copy tests for the previously-failing
  clone failures: **30 passed**.
- STT skip fix (coordinator close-out): the 2 measurement tests pass
  with audio present and **skip with reason** when
  `evals/voice/audio/` is absent (verified by temporarily moving the
  dir aside and restoring it: 2 passed → 2 skipped).
- Live-presence checks (coordinator, read-only `get_file_contents`):
  `CONTRIBUTING.md` exists on main (SHA
  `dcf687b02e071662000b45360c5c54e168707167`);
  `.github/pull_request_template.md` returns "file does not exist in
  the repository" (templates stay NOT-VERIFIED).

### Fresh-clone baseline (P6 follow-up worker, P6 head `df5964ff`)
- Anonymous clone, chunked suite: **2,973 passed / 36 failed /
  14 skipped + 1 collection error** (`tests/test_knowledge.py`,
  9 tests blocked). 4 failures fixed in the working copy (above);
  32 failures + the collection error sit in 31 stale flat test
  files the P7 reorg deleted from the working copy but the snapshot
  push cannot delete from the remote. Those 31 files (browser-route
  deletion needed): `tests/test_android.py`, `test_android_v33.py`,
  `test_android_v34.py`, `test_features.py`, `test_gemini.py`,
  `test_knowledge.py`, `test_offline.py`, `test_p4_bargein.py`,
  `test_p4_codemixed.py`, `test_p4_denoise.py`, `test_p4_languages.py`,
  `test_p4_latency.py`, `test_p4_mic_recovery.py`,
  `test_p4_speech_rate.py`, `test_p4_stt_measure.py`,
  `test_p4_voices.py`, `test_phase7_voice_profiles.py`,
  `test_privacy.py`, `test_profile.py`, `test_shortcuts.py`,
  `test_skills.py`, `test_sync.py`, `test_timetable.py`,
  `test_v36a.py`, `test_v37_apk.py`, `test_v37a.py`,
  `test_v38_apk.py`, `test_vad.py`, `test_voice_pipeline.py`,
  `test_voice_realtime.py`, `test_voice_retrain.py`,
  `test_voice_stt.py`. The remaining clone failure is a load flake
  (`test_real_sherpa_engine_transcribes_clean_hindi`, decode 864 ms
  vs 500 ms budget once under load; passes on re-run).

## P8 close-out runs (coordinator, 1 Dec 2026)

### Main repo full suite — GREEN modulo one known flake
- Command: `/home/hatch/workspace/peter-test-venv/bin/python -m pytest tests/ -q
  -p no:cacheprovider` in the repo dir (venv Python 3.12).
- Result: **2,394 passed, 9 skipped, 1 failed** (2,404 collected,
  261.79 s, 8 warnings — 1 pre-existing onnxruntime CUDA-provider
  warning + 7× the `get_sentence_embedding_dimension` FutureWarning).
  +25 tests vs P7 (9 docker + 16 publish = 25, exact). The single
  failure is the known live-network flake
  `tests/android/test_android.py::test_speed_and_cricket_live_android`
  (`speed_test` downloads 1 MB from speed.cloudflare.com + pings
  8.8.8.8; under full-suite load no "download speed" line was
  produced). It is NOT a P8 regression — no P8 file is in that path —
  and it passed standalone twice on immediate re-run (3.94 s, 2.29 s),
  the same flake worker B documented in P6.

### Targeted runs (coordinator re-runs of the worker's tests)
- `tests/test_p8_docker.py` + `tests/test_p8_publish.py`: **25 passed**
  (9 docker + 16 publish). Ruff clean on all changed/new Python files.
- Benchmark re-run verified from the report JSON itself (coordinator):
  `evals/benchmarks/reports/benchmark-2026-12-01-121417.json` —
  164/205 passed, task success 0.80, median 1.8 ms, p95 5,697.1 ms,
  max 76,642.8 ms; v2 baseline (`benchmark-2026-12-01-065214.json`)
  is 164/205, 0.80, median 1.6 ms, p95 6,842.0 ms, max 22,390.7 ms
  — identical on every pass count.

## P9 close-out runs (coordinator, 1 Dec 2026)

### Main repo full suite — GREEN
- Command: `/home/hatch/workspace/peter-test-venv/bin/python -m pytest tests/ -q
  -p no:cacheprovider` in the repo dir (venv Python 3.12).
- First run: **2,475 passed, 9 skipped, 1 failed** (2,485 collected,
  297.48 s). The failure was `tests/test_wave6.py::
  test_new_phase1_modules_have_no_bare_except` — P9-B's two
  `except Exception` lines in `peter/degradation.py` (probe guard in
  `detect()` and `ConnectionMonitor.check()`). Narrowing to OSError
  was rejected on evidence: `tests/test_p9_health.py::
  test_connection_monitor_probe_exception_is_offline_not_crash` pins
  that a probe raising RuntimeError is "offline", not a crash, so
  the broad catch is load-bearing for the "never raises" contract.
  Fix: `degradation.py` added to that test's own allowlist
  (precedent: `scheduler.py`, `privacy_dashboard.py`), rationale
  recorded in the test docstring. Targeted re-run of wave6 +
  p9_health + phase8_degradation: **55 passed**; ruff clean.
- Second run (after the fix): **2,476 passed, 9 skipped, 0 failed**
  (2,485 collected, 259.02 s, 8 warnings). +81 collected vs P8
  (2,404 → 2,485) — exactly the P9 test additions (19 rollback +
  7 a11y + 24 data + 21 health + 10 analytics); +82 passed because
  the P8 live-network flake passed this run. The known flaky tests
  (`test_speed_and_cricket_live_android`, the clipboard
  `test_live_clipboard_and_notify_over_channel` race, 3 voice timing
  tests) all passed on this run.

### Targeted runs (coordinator re-runs of the workers' tests)
- `tests/test_p9_data.py` + `tests/test_phase8_backup.py`:
  **28 passed** (24 data + 5 backup — the 24th data test is the
  coordinator's mid-session dispatch regression test).
- Related suites for the safety+data slice: **109 passed**
  (p9_data + phase8_backup + memory store/privacy/profile +
  audit_chain + p2_crash_consent + p6_wal + p2_encrypted_export +
  test_v32 Assistant regression). Real profile verified intact
  after the runs (`~/.peter/profile`: config.json, knowledge.json,
  peter.db present; no `~/.peter/backups` created).
- `tests/test_p9_rollback.py` + `tests/test_p9_a11y.py` +
  `tests/test_update.py`: **54 passed** (19 + 7 + 28 regression).
  Ruff clean on all four touched Python files.
- `tests/test_p9_health.py` + degradation/dashboard/pairing-health
  suites: **43 passed** (worker claim, coordinator re-ran).
- `tests/test_p9_analytics.py` + `tests/test_phase7_analytics.py` +
  `tests/test_p3_tokens.py` + `tests/test_soak.py`: **52 passed**.
  Ruff clean on all touched files.
- Soak numbers verified by the coordinator from the report JSON
  itself (`evals/reports/soak-2026-12-01.json` + 60-line
  `.samples.jsonl`): 60 turns, 0 failed, 0 crashes, duration
  1,802.4 s; RSS first 31.98 MiB → last 23.35 MiB (peak 32.36,
  mean 26.41); latency mean 27.19 ms / p95 58.8 ms / peak 640.2 ms
  (turn 1, cold start); CPU peak 23.3% / mean 0.39%; battery
  unavailable; `is_long_duration_run: false`.
