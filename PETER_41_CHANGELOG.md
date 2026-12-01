# PETER 4.1 Changelog

## 4.1.0 — P2 Security, Privacy and Production Release complete (1 Dec 2026)

- Confirmations now carry a 5-minute wall-clock validity window (`CONFIRM_VALIDITY_S = 300`); expired proposals are refused even with the right nonce.
- Distinct `execute` permission added to the registry and enforced through the single `read_only` property at all three enforcement points; `coding`/`desktop_control`/`browser_automation` re-tagged (behaviour unchanged — all were already `write`).
- PIN challenge wired into the assistant/agent path (reused Argon2id `PinSession`, unchanged): sensitive steps stop with `awaiting_pin` after nonce confirmation; the previously ungated direct-router path is now PIN-gated when a PIN is configured. PARTIAL: no persistent PIN storage and no setup/unlock UI yet, so the gate is inactive until that follow-up lands.
- Injection defence wired into Gmail/SMS/browser/computer sources (flags + safe variants) and into the LLM prompt consumer (`peter/prompt_safety.py`); `SecondBrain.answer()` still unwired.
- Tamper-evident audit log: SHA-256 hash chain with `verify_audit_chain()`; legacy rows counted, never rewritten.
- General undo (`undo_last()` LIFO + `undo_last_reminder()`); passphrase-encrypted exports (PBKDF2, stdlib HMAC construction, NOT AES); crash-report consent flag (default OFF); signed-release verification path (never reports `verified` — no signing infrastructure exists); installer defect fixed (`--ignore-installed webrtcvad` installed the package it claimed to skip).
- Financial/messaging self-checks (`grounding_check()`): proposed amounts/recipients must match the user's own words or the action is refused with audit.
- Full suite (coordinator re-run): **1,921 passed, 9 skipped, 0 failed** (1,930 collected). Tracker: 56 verified / 11 not-verified / 73 partial / 21 missing / 29 blocked; implementable remaining 105.

## 4.1.0 — P1 Real-World Testing complete (1 Dec 2026)

- Benchmark expanded 30 → 205 prompts (v2): +45 noisy-speech, +45 mispronunciation, +45 Hinglish slang, +40 multi-step (AgentLoop, status-done gate). Original 30 unchanged. Full baseline run: **205 attempted, 0 skipped, 164 passed (task success 0.80)** — noisy-speech 41/45, mispronunciation 17/45, Hinglish slang 41/45, multi-step 36/40. Noisy-speech/mispronunciation are documented TEXT proxies for ASR errors, not real-audio measurement. Product gaps measured: mispronunciation routing, filler-tolerant arithmetic, AgentLoop clause coverage (P3/P4).
- Android failure-report template (`docs/android/failure-report.md`) + `peter/beta.py::render_failure_report` from the live tracker + `main.py failure-report` CLI; first rendered report honestly shows zero real-device failures.
- Long-duration soak harness (`scripts/soak.py`, 18 tests): configurable duration with no cap below 72h, RSS/CPU/crash/latency/battery sampling, clean stop, JSONL + summary JSON. Smoke run only: 120 s, 12 turns, 0 crashes (RSS peak 31.72 MiB, CPU peak 32.1%).
- Test-ordering failure found and fixed during close-out (`PETER_PROFILE_DIR` leak from `make_assistant` in the new benchmark test); full suite green.
- Full suite (coordinator re-run): **1,802 passed, 9 skipped, 0 failed** (1,811 collected). Tracker: 48 verified / 11 not-verified / 81 partial / 21 missing / 29 blocked; implementable remaining 113.
- Also carried in this push (disclosed): the 4 scripts/ F401 fixes from P0 that the P0 push manifest omitted (verified local ≠ remote; diffs are exactly the one-line unused-import removals).

## 4.1.0 — P0 Foundation complete (1 Dec 2026)

- Date-dependent test fixed (test-only): `test_expenses_store_parity` now uses the current date; full suite green.
- 2 Kotlin Alex comments reworded generically; zero "Alex" hits remain in Kotlin/XML.
- Stale `docs/v40-tracker.md:366` corrected (Phase 4–8 push LANDED, commit `3249ce65`); stale F401 parenthetical and stale desktop docstring corrected.
- Stale `build/lib/peter/` copy removed; 4 ruff F401s fixed in `scripts/` (audit said 5 — miscount); `ruff check scripts/` clean.
- `requirements.txt`: added `setuptools<81` (load-bearing cap — setuptools ≥ 81 removed `pkg_resources`, breaking the `webrtcvad` import in fresh venvs; verified by import); stale "not needed for the test suite" comment corrected.
- Fresh-clone install test: first run found 12 failures; all fixed (skip-guards for local-only files and optional deps; benchmark fixture renamed `knowledge.json` → `fictional-profile.json` so it ships in a clone; desktop headless test fixed to match shipped requirements). Re-run: **1,754 passed, 19 skipped, 0 failed**.
- Main repo full suite (coordinator re-run): **1,764 passed, 9 skipped, 0 failed** (1,773 collected — one new companion test).
- CI file verified locally (valid YAML; one `test` job with ruff, pytest+coverage, eval-gate steps) — still NOT on GitHub; needs the browser route. Git history rewrite and credential rotation still blocked on the user.
- Tracker: 45 verified / 11 not-verified / 81 partial / 24 missing / 29 blocked; implementable remaining 116.

## 4.1.0 — Audit baseline (1 Dec 2026)

- Complete repository audit of the 190-item PETER 4.1 roadmap (P0–P9).
  Result: 40 already implemented and verified (21.1%), 11 implemented but not
  verified (5.8%), 86 partially implemented (45.3%), 24 missing (12.6%),
  29 blocked by hardware, API, or user permission (15.3%). Full evidence:
  `docs/v41-tracker.md`; analysis: `PETER_41_AUDIT.md`; plan:
  `PETER_41_ROADMAP.md`.
- Baseline test suite re-run by the coordinator (venv Python 3.12, 207 s):
  **1,762 passed, 1 failed, 9 skipped** (1,772 collected). The single failure is
  `tests/test_store_migration.py::test_expenses_store_parity`, a date-dependent
  test (passes 30 Nov, fails from 1 Dec). The 4.0 figure "1,763 passed + 9 skipped,
  0 failed" was true on 30 Nov. See `PETER_41_TEST_REPORT.md`.
- Audit corrections: `docs/v40-tracker.md:366` still says the Phase 4–8 push
  "NOT LANDED" — stale text; the sync record (26 entries) and a live read confirm
  remote head `51a6ea70`. True counts measured: 257 `except Exception` blocks
  (not ~170); `peter_android.py` 9,887 lines; benchmark prompts 30 (not 200+).
- No source code changed in this release (audit only). Implementation follows in
  phase order P0 → P9; each phase reports features, files, tests, security issues,
  remaining work, and the next phase.

## 4.0.0 — PETER 4.0 (30 Nov – 1 Dec 2026)

- All 8 phases implemented and tested locally; 196/205 tracker rows done (95.6%);
  1,763 tests passed + 9 skipped, 0 failed (measured 30 Nov); 77 tools.
- Pushed to the public repo: commit `3249ce65` (Phases 4–8, 180 files), then
  `71ca7e5a` (README restructure) and `51a6ea70` (PETER logo). Remote head `51a6ea70`.
- Agent loop + 77 tools; 10 specialised agents; embedding-based long-term memory;
  computer automation; streaming voice (Hindi/English/Bhojpuri); Android ecosystem;
  proactive planner; plugin system with sandbox; production readiness (benchmark
  24/24, quality eval traps 13/13 refused, hallucination 0.0 measured).
- Full 4.0.0 entry: `docs/CHANGELOG.md`.
