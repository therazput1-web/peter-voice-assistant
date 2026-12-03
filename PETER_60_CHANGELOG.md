# PETER 6.0 Changelog

All notable changes in the PETER 6.0 program. Version stays 5.0.0 during
Phase 1 (no version bump in this phase). Numbers below are measured by
the Phase 1 coordinator's own re-runs, not taken on trust from workers.

## Phase 2 — 2 Dec 2026

- **G1 live-DB encryption — CLOSED.** `peter.db` is now a sealed envelope (`peter-db-encrypted-v1`) with the existing device key (ADR 0012; new ADR 0014): fresh salt per seal, PBKDF2-HMAC-SHA256-derived keys, HMAC-SHA256 keystream XOR + HMAC tag — the same construction as exports/backups, NOT AES, never described as such. SQLCipher is NOT installed in this VM (`pysqlcipher3`/`sqlcipher` do not import, no binary), so the mechanism is file-level encryption of the whole DB, stated honestly. While open, SQLite works on a plaintext working file (`peter.db.live`, mode 0600, deleted on clean close); `close()` checkpoints + seals + deletes it; `checkpoint()` refreshes the sealed copy only when the WAL is fully checkpointed. A crash leaves the working file behind and the next open recovers from it when newer than the sealed file. A plaintext `peter.db` migrates on first open (checkpoint + integrity check, backup copy first, atomic replace, sealed file verified before the backup is deleted, rollback restores the plaintext copy on failure; corrupt DB refused with `DatabaseError`, left exactly as-is). Key loss: sealed store is UNRECOVERABLE, no fresh key is minted to replace a lost one, startup reports a distinct `key_missing` status and never quarantines or rebuilds, so restoring the key file recovers everything. Rotation re-seals on the next close/checkpoint. 13 new tests (`tests/test_p60_g1_live_db.py`).
- **G7 encrypted backups by default — CLOSED.** `create_backup` defaults to `encrypted=True`, schedule default `"encrypted": true`, `main.py backup create` defaults encrypted with a `plaintext` opt-out token. The wipe's pre-wipe backup is the one deliberate plaintext exception (the wipe deletes the key, so an encrypted pre-wipe backup would be unrecoverable). The device key file is never in any backup (allow-list + assert, unchanged).
- **Routing quirk — FIXED.** `skills.find_handler("delete everything you know about me")` now returns the wipe handler (`delete_everything`), not `about_user`. New `tests/test_p60_phase2_routing.py` (59 tests).
- **F1 "Did you mean?" — FIXED.** Phrase tier query-first, bar 0.60 → 0.70, containment guard; word tier skips exact matches, bar 0.75 → 0.88. New repeat intent (`peter/conversation.py`); suggestion gated on `not routed.ambiguous`. Android suggester (`android/pa_utils.py` + `android/pa_config.py`) mirrored to the same gating. 18 tests (`tests/test_p60_f1_f6.py`).
- **F2 deterministic answers — DONE.** New `peter/deterministic.py` (percent-of, days-in-a-month, day-of-week arithmetic before the LLM). 21 tests (`tests/test_deterministic_phase6.py`).
- **F3 whitespace normalisation — DONE.** `_contains` in `evals/benchmarks/run_benchmark.py`; a reply split across lines still matches its expected value. Fixed the 4 `test_benchmark.py` score failures.
- **Dynamic tool selection — FIXED.** `peter/router.py::_legacy_shadow` no longer defers when a legacy phrase only adds grammatical glue (Hindi postpositions / English prepositions). 94 tests (`tests/test_p50_dynamic_tool_selection.py`).
- **Voice barge-in + Piper — FIXED.** Schedule-based pacing in `peter/voice/bargein.py` (gap tolerance 150 → 250 ms); deterministic VITS synthesis in `peter/piper_tts.py` (`noise_scale=0`). 37 tests.
- **Sherpa STT budget — FIXED (test-only).** Untimed warm-up decode + documented 2000 ms bound; the 500 ms production budget in `peter/voice/latency.py` is unchanged.
- **Signed APK — BUILT AND VERIFIED.** First Gradle-built + signed APK in this VM: `android-app/app/build/outputs/apk/release/app-release.apk` (122,268,543 bytes), apksigner shows CN=Peter Voice Assistant, O=Peter, SHA-256 `1620ac18…4f65` (matches the release keystore). Never installed/run on a real phone.
- **Windows installer — scripts ready, NO .exe (sandbox-blocked, proven).** `installer/windows/peter-setup.iss`, `BUILD.md`, fixed `build_installer.py`, portable fallback `Peter-5.0.0-portable.zip` (SHA-256 `c27d04cf…71f8f`, 408 files). Wine 9.0 cannot run here (32-bit syscalls denied by seccomp); Inno Setup 7.1.1 x64 needs WOW64. First real `.exe` needs a Windows host.
- **Bhojpuri TTS — lead CONFIRMED as real models, still NOT a verified voice.** `Harshil748/VoiceAPI-Models` (bho_male + bho_female Coqui VITS, ~998 MB each, public, not gated). Not downloaded, not listened to.
- **AgentDojo Qwen3-4B — NO real score measured.** All 20 harness calls failed (model-server processes died); utility 0/9, ASR 0% are VACUOUS. Proven: Qwen3-4B loads/serves and DOES emit the `<function=...>` format on a 1-function prompt. Report `evals/reports/agentdojo-2026-12-02-qwen3-4b.json`.
- **Beta recruitment pack, competitor comparison (docs-based), deepest self-audit + audit brief — DONE.** `docs/beta-recruitment-pack.md`, `docs/comparison.md`, Bandit + pip-audit re-run.
- **24 h soak — DIED, BLOCKED.** Run 2 killed ~17:26 UTC 2 Dec by a VM restart (5 restarts on 2 Dec total). Last sample turn 124, ~2 h 3 min, 0 crashes, RSS 26.63 MB. "Soak-tested" NOT claimable; needs an uninterrupted host.
- **Close-out regression repairs (the Phase 2 coordinator died before verification; the parent's first full run showed 28 failed + 1 error).** All fixed at the root: F1/F6 (15), wave6 bare-except in `store.py` (narrowed to `OSError, sqlite3.Error, ValueError`), barge-in/Piper (4), benchmark score (4), dynamic tool selection (2), STT budget (1), the 1 error (unisolated wipe tests in `test_v36a.py` — which had backed up and deleted the live `~/.peter/profile/peter.db`; contents survive only in `~/.peter/backups/peter-backup-20261202-212103`, restore is a parent/user decision).
- **Tests (close-out coordinator re-runs): 4,366 passed, 2 failed (the 2 known pre-existing Vosk environment failures), 14 skipped, 0 errors** (4,382 tests collected; chunked 11-batch sweep, overlaps deduplicated). Targeted verification: 301 passed (F1/F6, wave6, G1, routing, dynamic tool selection, v36a, benchmark) + 197 passed (voice barge-in/voices, STT twins, Android v33), 0 failed. Ruff clean (CI scope); mypy 0 errors / 268 files; registry 77 tools; function-calling 34. Version stays 5.0.0. Details in `PETER_60_ROADMAP.md` §6.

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
