# PETER 4.1 Changelog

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
