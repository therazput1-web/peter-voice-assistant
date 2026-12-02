# PETER 6.0 Changelog

All notable changes in the PETER 6.0 program. Version stays 5.0.0 during
Phase 1 (no version bump in this phase). Numbers below are measured by
the Phase 1 coordinator's own re-runs, not taken on trust from workers.

## Phase 1 — 2 Dec 2026

- **G3 PIN brute-force protection — CLOSED.** `PinSession` (`peter/pin.py`)
  counts failed unlocks: 5 → lockout, escalating 60 s / 5 min / 15 min
  (cap). State persists in `pin_attempts.json` (profile dir, mode 0600,
  atomic write) so lockouts survive restarts; correct PIN refused while
  locked; attempts while locked do not extend the lockout; lockouts expire
  on their own; success resets counter + escalation. Wired into
  `peter/assistant.py`, `peter/agent.py`, `android/peter_android.py`;
  Android copy (`android/pa_core/pin.py`) byte-identical via
  `scripts/sync_android_core.py`. Policy in `peter/pin.py` docstrings +
  `docs/security-architecture.md`. 15 new tests
  (`tests/test_pin_lockout.py`).
- **Held-out 176-prompt final evaluation — DONE: 150/176 = 85.23%.**
  Run once with the current code (same path as the tuning run, 3
  runs/prompt, majority pass, LLM enabled; 658.7 s). Report
  `evals/reports/held-out-2026-12-02.json`. Held-out 85.23% vs tuning
  694/853 (81.36%) — +3.87 points, no overfitting signal. Weakest
  category: reasoning 6/12 (50%). 11 findings noted for later, NOT
  fixed. The set was never tuned against afterwards; the held-out
  85.23% is the headline "final, untuned" figure.
- **G8 SecondBrain prompt-safety wiring — CLOSED.** `SecondBrain.answer()`
  now builds its LLM prompt via `grounding_from_results()` from
  `peter/prompt_safety.py`; clean hits byte-identical; flagged hits use
  their safe variant/stripped text.
- **G6 wipe plaintext backup — CLOSED (both halves).** Default wipe warns
  naming the exact surviving backup path; `delete_backup=True` removes
  the backup just taken (fail-closed containment check); new voice
  command "delete everything including the backup" arms it. Default
  stays backup-first. Strings in English, Hindi, Bhojpuri.
- **Bhojpuri TTS (v41 #95) — re-verified, still MISSING.** Piper voice
  list: zero "bho" matches; MMS-TTS bho HTTP 401 (control hin HTTP 200);
  one unverified lead left (`Harshil748/VoiceAPI-Models`). Documented
  in `docs/multilingual.md` §5.
- **24–72 h soak — STARTED.** 24 h run launched 2 Dec 2026 ~15:16 UTC
  from the final Phase 1 code (`scripts/soak.py --duration 86400
  --interval 60 --label SOAK-24H`, PID 38197, detached; progress log
  `/tmp/soak-24h.log`; report `evals/reports/soak-2026-12-02-24h.json`).
  "Soak-tested" must NOT be claimed unless a full 24 h completes with
  0 crashes and no memory growth.
- **Tests (coordinator re-run): 4,248 passed, 2 failed, 14 skipped**
  (was 4,218 passed at the 5.0 close: +30 passed, zero regressions; the
  2 failures are the same pre-existing Vosk environment failures).
  Central-verification catch: the first full-suite run showed 3 extra
  string-parity failures (the three new wipe strings were added in
  English and Hindi only, missing Bhojpuri) — fixed by the coordinator
  by adding the three keys to the Bhojpuri section; re-run confirms the
  final count. Ruff clean; mypy 0 errors / 267 files; registry still 77
  tools; function-calling tools still 34.
- **Still BLOCKED (not attempted):** beta-user recruitment; G1 live-DB
  encryption (needs his 3-question decision); real AgentDojo score
  (bigger machine or paid API key); GAIA (his HF token); signed APK /
  Windows installer (Gradle/Windows host); independent audit
  (third-party auditor); competitor comparison (his devices + operator
  + go-ahead); launch/media/posts (his accounts + go-ahead).
