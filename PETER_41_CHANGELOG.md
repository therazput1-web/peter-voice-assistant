# PETER 4.1 Changelog

## 4.1.0 — P8 Advanced Expansion complete (1 Dec 2026)

- Docker (item 171): stale "Dashboard not yet reachable from the host" note fixed (Phase 7 bind-host fix verified in code: `--dashboard-host 0.0.0.0`, port 8765 mapping makes it reachable, token-gated). Statically verified (`tests/test_p8_docker.py`, 9 tests: pinned `python:3.12-slim` base, non-root uid 10001, healthcheck == `DASHBOARD_PORT`, COPY sources exist, compose parses as YAML). `docs/docker.md` now documents the exact `docker build` / `compose up` verification steps. Honest gap unchanged: `docker build` has still NOT been run (no Docker in this VM); no published image, no GPU image, no multi-service setup.
- Plugin ecosystem (item 172): 2 more real example plugins (`notes` — add/list/delete in its own data file; `calculator` — safe AST arithmetic, never `eval`, zero filesystem/network/shell permissions), both tested through the harness. Local `plugin publish` flow (`publish_plugin` + `plugin publish` CLI): package + sign into a distributable `.zip`, self-verified before hand-out, tampered zips refused on install; verified live end-to-end (gen-key → publish → verify → install). Documented in developer-guide §10. Still missing: no hosted marketplace, no external developers, no published third-party plugins.
- Benchmark (item 164): Peter-only benchmark re-run 1 Dec 2026 (205 prompts, 3 runs/prompt, LLM enabled, ~7.5 min): **164/205 passed, task success 0.80** — reproduces the v2 baseline exactly on every pass count (identical per-category/per-path/failures; latency only in expected VM noise). Published in `docs/benchmarks/results.md` with the 41 failures and the environment. No comparison numbers exist or were invented (162–163 stay BLOCKED: no real phones).
- Full suite (coordinator re-run): **2,394 passed, 9 skipped, 1 failed** (2,404 collected, 261.79 s). The single failure is the known live-network flake `test_speed_and_cricket_live_android` (no "download speed" line under full-suite load; passes standalone, re-run twice: 3.94 s and 2.29 s) — not a P8 regression. Tracker: 82 verified / 9 not-verified / 67 partial / 8 missing / 24 blocked; implementable remaining 84.

## 4.1.0 — P7 Plugin Ecosystem and Community complete (1 Dec 2026)

- Plugin signing (item 149): HMAC-SHA256 signing built, stdlib only, no new dependency (`peter/plugins/signing.py` — `sign_plugin` over canonical manifest-minus-signature + SHA-256 of every plugin file, `verify_plugin`/`verify_plugin_zip`, keyring `~/.peter/plugin-keys.json` mode 0600). Manifest `signature` field validated; install = full check (tampered refused, nothing copied), load = manifest-HMAC check; unsigned installs/loads warn, local sources only. CLI `plugin gen-key/sign/verify`. Trust model documented: proves integrity + key-holder origin only — not author identity, not safety. Ed25519 not done (needs a `requirements.txt` decision; `cryptography` 50.0.2 verified installable but not added).
- Plugin isolation (item 150): real process-level **fault** isolation (`peter/plugins/runner.py` + `PluginLoader.call_tool_isolated()`) — separate process, JSON-only IPC, no shared memory, parent timeout with child kill, POSIX CPU 120 s / 512 MiB rlimits, scrubbed env. Crash (`os._exit(3)`) and hang in the child leave the parent alive. Documented limit: NOT a security boundary — same OS user, no seccomp/namespace confinement in this VM. Permissions unchanged (real + verified, 34 tests).
- Marketplace hardened (item 148): downgrades refused, safe zip extraction (Zip Slip refused, 1000 files / 50 MiB caps); fixed latent bug — `_entry_from_zip` read the archive after its `with` block closed it, so zip entries in `list_available` never worked. Entries carry `signature_status`/`signature_key_id`. Still local directory/`.zip` only — no hosted store, remote download, search/discovery/ratings.
- Hindi docs (item 152): real docs under `docs/hi/` — `getting-started.md` (371 lines, full translation of the corrected v4.0.0 guide) + `commands.md` (210 lines, all 107/107 command rows translated, verified by diffing). Scope stated honestly in both files: developer guide, architecture, security, plugin docs, `android/README.md`, `installer/windows/README.md` remain English-only.
- README/install guides (item 155): 6 real defects fixed and verified (v3.8.1 → v4.0.0, bogus `pipx install peter-assistant` → `pipx install .`, real `--check-update` documented, webrtcvad manual-install warning, broken `docs/commands.md` link, README now states the installer gap). One-click installer still unbuilt/unverified — no fake installer.
- Contribution guidelines (item 156): `CONTRIBUTING.md` confirmed LIVE on GitHub main (SHA `dcf687b0…`, verified via `get_file_contents`). Issue/PR templates (item 157) stay NOT-VERIFIED — all three exist locally but are ABSENT from GitHub main; the browser route must push the `.github/` files (snapshot-push cannot push them, same as `ci.yml`).
- P6 follow-up (fresh-clone triage): a fresh clone of the P6 head ran 2,973 passed / 36 failed / 14 skipped + 1 collection error. Fixed the 4 failures that live in the working copy (exec-bit assertions ×3 → shebang + `bash -n` parse; tile-icon test now asserts on the shipped `.b64` icons) and verified the 30 canonical-copy fixes in the reorganised tree all pass. The other 32 failures + collection error sit in 31 stale flat test files the P7 reorg deleted from the working copy but the snapshot push cannot delete from the remote — they need browser-route deletion (list in `PETER_41_TEST_REPORT.md`). Coordinator close-out fix: the 2 STT measurement tests now skip (with reason) when `evals/voice/audio/` is absent instead of failing — the 39 WAVs are not shipped in the repo.
- NOTE: `tests/test_benchmark.py:221` and `tests/test_benchmark_p1.py:273` still contain the literal forbidden tuple `("__real_person_name__", "__real_person_hometown__", "__real_person_university__")` — the rewrite worker's sentinel replacement was never pushed to the working copy. Flagged to the parent as a decision, not silently edited.
- Full suite (coordinator re-run): **2,370 passed, 9 skipped, 0 failed** (2,379 collected, 231.02 s). Tracker: 82 verified / 9 not-verified / 67 partial / 8 missing / 24 blocked; implementable remaining 84.

## 4.1.0 — P6 Code Quality and Engineering complete (1 Dec 2026)

- Broad `except Exception` pass (item 132): `peter/` 220 → 102 (in-scope 170 → 52, 118 narrowed); the remaining 52 in scope are 50 documented DELIBERATE broad keeps (each with its reason in a comment) + 2 docstring mentions in `peter/errors.py`; excluded files still hold 50 (assistant.py 28, skills.py 22). The tracker's "257 remain" did not reproduce from the current tree (measured 220 at start). Taxonomies probed and found un-narrowable: vosk bare `Exception`, `webrtcvad.Error` (not exported by the public package), onnxruntime errors (no common base, none reachable as `ort.<Name>`); pypdf `PdfReadError` fixed properly by importing it in `secondbrain.py`. `tests/test_p6_errors.py` (7 passed).
- Error contracts (item 133): `peter/agent.py` `_run_step` catches `ToolError` first (structured `ToolError[<tool>:<code>]: <message>` detail); `ChannelError`, `GoogleApiError`, `BrowserUnavailableError` joined `PeterError` (dual `RuntimeError` base for the last, so every existing catch keeps working). No tool raise was converted — tools report failure via result dicts / `ctx.say`, and the existing raises are pinned by tests as ValueError/PermissionError; converting them would change behaviour.
- Lint gate unblocked (item 4): ruff clean (`All checks passed!`) — 6 F401 + 1 F841 fixed across 7 test files; the "22 F401s" from the failed CI run were in the pre-reorg flat `tests/` layout. A latent second CI break was found + fixed: `pytest-cov` was installed nowhere, so the Tests step would have failed on `--cov` even after the lint fix.
- Type hints (item 134): `peter/` + `main.py` return 82.2% (1,563/1,902), args 76.4%; `tests/` return 1.4% → 74.1% after adding `-> None` to 2,139 test functions in 154 files (53 value-returning + 2 generator tests skipped as unsafe to annotate). `peter/` source annotations untouched per scope.
- mypy (item 135): mypy 2.4.1 configured (`[tool.mypy]` in `pyproject.toml`, lenient); first run 150 errors in 38 files — CI Type-check step prepared as `continue-on-error` report-only; a hard gate only once the count reaches zero.
- Coverage (items 136–137): real baseline **76.98%** (16,988/22,069 lines, `peter/` only); `[tool.coverage]` added with `fail_under = 76` (below the baseline, margin for flaky-test variation; verified passing on the measured run data). Coverage-XML artifact upload prepared in CI.
- Vulnerability scanning (item 143): pip-audit 2.10.1; 4 findings — setuptools 80.10.2 ×3 (fixes blocked by the load-bearing `setuptools<81` cap, webrtcvad needs `pkg_resources`; both vulns platform-scoped, setuptools is build-time-only here) + pytest 8.3.4 ×1 (fix needs a pytest 8 → 9 upgrade + full-suite verification). Neither fix applied; nothing hidden with `--ignore`.
- Modularization (items 129–131): `android/peter_android.py` 9,887 → 8,061 lines (4 pure extractions, all test-guarded); `skills.py` 2,496 → 2,222 (registry + 3 handler groups); 8 new real modules. The monoliths remain, so all three items stay PARTIAL.
- Test organization (item 139): `tests/voice/` created, 15 files / 200 tests moved; 1,598 tests still collected flat. Kotlin tests (item 138): harness verified 201 checks / 0 failed (kotlinc 1.9.24 + Temurin JDK 17.0.21.1); CI step text reported only, not applied — `ci.yml` is browser-route owned.
- WAL reliability (item 141): `integrity_check()` + `checkpoint()` on `PeterStore` + module-level `check_db_integrity()`; 10 tests pass, including a genuine `os._exit` crash-recovery test (uncheckpointed WAL frames replay on reopen) and corruption detection (a byte-flip in a page's cell-pointer area is detected; a mid-payload flip is NOT — SQLite has no per-page checksums).
- Profiling (item 142): baseline `evals/reports/profile-2026-12-01.json` — mean 7.3 ms, median 2.7 ms, max 64.7 ms per command; peak RSS 31.54 MiB; hottest work is history persistence (`append_history` → whole-history JSON rewrite, ~56% of time). No thresholds asserted (first baseline — candidates listed in the report only).
- Architecture docs (item 145) + ADRs (item 146): figures corrected (77 tools, version 4.1.0, `tests/voice/` listed); `docs/adr/` now 11 ADRs (0005–0011 for Phases 2–8). Reproducible build (item 147) stays PARTIAL: no lockfile, `requirements-dev.txt` still leaves `numpy`/`pypdf` unpinned, `docker build` never run (no Docker in this VM).
- Triage, same push: item 80 MiniLM VERIFIED — tokenizer files landed on the user-approved retry and a load-path bug was fixed (`_local_snapshot_dir()`); real 384-dim MiniLM embedding measured (related paraphrase 0.9171 vs unrelated 0.0774). Item 12 credential rotation RESOLVED — no live key/token/secret found in the working copy or the old remote history. Item 154 website built (PARTIAL — verified locally via http.server; GitHub Pages enablement is a browser-route step).
- NOTE: the 15 moved voice test files' old flat paths remain on GitHub — the snapshot-push route cannot delete files. The same limitation already left flat duplicates from earlier reorganizations (e.g. `tests/test_v37_apk.py` still exists remotely alongside `tests/android/test_v37_apk.py`). Deletion needs a browser/git route; flagged to the parent.
- Full suite (coordinator re-run): **2,339 passed, 9 skipped, 0 failed** (2,348 collected, 590.60 s). Tracker: 80 verified / 10 not-verified / 67 partial / 9 missing / 24 blocked; implementable remaining 86.

## 4.1.0 — P5 Advanced Android and Phone Ecosystem complete (1 Dec 2026)

- Real Google OAuth2 (stdlib-only — no Google client libraries exist in the venv) + Calendar `list_upcoming` (read-only scope) and Drive `list_files`/`create_file` behind opt-in gates; `available()` False until the user completes OAuth with their own credentials. No live Google call made.
- Gmail send added (`send_email` via SMTP SSL + `propose_send`/`send_confirmed` on the existing nonce flow). Live login/send still unverified (needs the user's app password).
- Kotlin phone surface (never compiled — no Gradle build, no device): `NotificationListenerService` (three-gate opt-in, OTP-like content dropped, nothing leaves the device), home-screen widget (next reminder/nudge from existing stores; no deadline shown — no local deadline store), Quick Settings tile (toggles listening, state re-read from the real service; icon reuses the launcher mipmap).
- Smart replies (`peter/smart_replies.py`): templates + LLM fallback, proposed only — sending needs `yes <nonce>`; the module never sends itself.
- Screen understanding: OCR text + node tree to the existing (text) brain for a plain-words description — the brain reads text, NOT image pixels; no on-device VLM.
- NL form-fill: `parse_form_values` (incl. Hindi aliases) + `plan_form_fill` + per-field `yes <nonce>`; password/payment fields refused, no exceptions.
- Notification management: dismiss / act-on (only the notification's own actions) / reply-with-confirm over the paired-phone channel; loopback-tested over real TLS.
- Offline maps (`peter/offline_maps.py`): OSM tile cache (256 MiB cap, LRU eviction, PNG validation, attribution) + cached-area manager. NO offline routing — no routing engine exists; item stays PARTIAL on the coordinator's call.
- Fall detection validated on REAL data (UniMiB SHAR, 4,192 falls + 7,579 ADLs): unmodified `detect_fall()` detects **0/4,192 falls** (sensitivity 0.0000, specificity 1.0000). The 2.0 s stillness phase is the binding failure. Thresholds NOT retuned; prototype NOT removed (parent decision). It must not be presented as a safety feature.
- Full suite (coordinator re-run): **2,308 passed, 9 skipped, 0 failed** (2,317 collected). Tracker: 71 verified / 10 not-verified / 67 partial / 13 missing / 29 blocked; implementable remaining 90.

## 4.1.0 — P4 Voice, Speech and Indian Languages complete (1 Dec 2026)

- File-backed mic barge-in demo: `WavMicAdapter` (WAV as mic stream, real-time paced, RMS VAD) + pipeline monitoring while speaking; `scripts/demo_bargein.py` proves interruption with a real Piper utterance ("रुको, रुको, बस करो", interruption at 2,059–2,457 ms, reply stopped after 3 of 4 chunks, 3/3 runs). Controller gained a 150 ms gap tolerance (natural Piper Hindi word gaps are 40–200 ms). No live microphone exists in this VM — item stays PARTIAL.
- Mic-failure recovery (`peter/speech.py`): `open_mic_with_recovery` (retry + exponential backoff, then next-device reselection), `ResilientMic` (mid-listen recovery), `mic_failure_prompt` (names tried devices + attempts, text fallback). Verified only against scripted fake mic sources.
- Latency first-chunk fast path (`split_first_chunk`, danda-aware — `split_sentences` does not recognise "।" — + `FirstChunkCache` of exact-sentence Piper audio): 2-sentence Hindi reply first audio 593/494 ms → 418/498 ms (cache miss), ~0 ms (cache hit). Budgets NOT weakened (300 ms / 1 s) and still NOT met for any novel sentence (best novel median 418 ms).
- Speaking rate: `speech_rate` (1.0 default, clamped [0.5, 2.0]) via `SynthesisConfig(length_scale=1/rate)`, measured on real Piper (rate 1.5 → 30,464 frames; 1.0 → 39,936; 0.67 → 58,112); wired through `PiperSpeaker` + `StreamingSpeaker` + main `Speaker` path (`config.speech_rate`, `PETER_SPEECH_RATE`). Only ONE Piper voice exists (hi_IN-pratham-medium) — no other accent exists to select.
- SSML/prosody for Piper: verified installed Piper does NOT honour SSML (phonemiser speaks tags as words), so `parse_ssml` pre-processes — `<prosody rate>` honoured per segment, `<break time>` inserts real silence (capped 5 s), `<emphasis>` stripped + logged. `<break time="2s"/>` adds 2,058 ms of frames. No second TTS engine.
- Noise cancellation (`peter/voice/denoise.py`, new): spectral subtraction, numpy only. Measured on deterministic white-noise audio: +8.13 dB @ 5 dB, +8.05 dB @ 10 dB, +7.63 dB @ 20 dB (noise-profile mode). White-noise-measured only.
- Telugu groundwork added to the Indic registry (same footing as mr/ta/bn; model-card WER 11.5% quoted, not measured); `validate_registry()` + `detect_language()` returns `"te"`. No model downloaded.
- Bhojpuri STT measured for the first time as an explicit synthetic proxy: 24 Bhojpuri sentences via gTTS Hindi → Hindi acoustic model, mean WER 0.296; Hindi set expanded 5 → 15 phrases, mean WER 0.033. Code-mixed text eval: 26 Hinglish turns, intent-routing 26/26, but replies stay in English templates (the real finding).
- Bhojpuri TTS research (1 Dec 2026): `facebook/mms-tts-bho` still HTTP 401; no Piper `bho` voice; leads listed unverified (Harshil748 VITS most concrete — needs a decision before any download). Item stays MISSING.
- NOTE: the 39 STT measurement WAVs (`evals/voice/audio/`, 2.5 MB) are NOT in this push — the snapshot-push tool accepts UTF-8 files only, no binary contents. The phrase lists, measurement scripts and results JSONs are pushed, so the measurement is reproducible from them; the WAVs remain locally for re-verification.
- Full suite (coordinator re-run): **2,150 passed, 9 skipped, 0 failed** (2,159 collected). Tracker: 67 verified / 10 not-verified / 65 partial / 19 missing / 29 blocked; implementable remaining 94.

## 4.1.0 — P3 Advanced AI Brain complete (1 Dec 2026)

- Claude provider added (`peter/claude.py`, Messages API) behind the same opt-in + own-key gate as Gemini, per-provider; registered in the router and selector. No live Claude call made yet — model id `claude-haiku-4-5` and API shape verified from docs write-ups only.
- Qwen2.5-3B and Gemma 2B registered as local model options with honest phone headroom notes; 7B explicitly ruled out on the 6 GB phone. No model downloaded. Also fixed a latent 0.5B filename case mismatch in the selector.
- Task-aware model routing shipped (`classify_task` / `score_providers` / `route_for_task` / `TaskAwareRouter`): complexity/cost/latency/privacy scoring (weights 0.35/0.30/0.20/0.15); stored mode replaced as decision-maker. Brain cloud gate generalised in close-out: `cloud_allowed` now passes for either provider's key + opt-in.
- Function calling shipped set expanded 6 → 14 tools (grouped prompt + British-spelling validator normalisation), re-measured on the real Qwen2.5-1.5B (120 attempts, `evals/reports/tools-2026-12-01.json`): F6 94.4%, A8 95.8%, C12 97.2%, D14 100%; action-correct 100% in all configs. 30+ tools in the prompt NOT reached.
- AgentLoop: pause/resume (`pause()` / `resume()` / `resume_run()`, `AgentRun.pending`) and a live progress hook (`on_progress` / listeners; `run_started` / `step_*` / `run_finished`). 3-, 4- and 5-step runs proven end-to-end; >5 stays refused by design (`MAX_STEPS = 5`, documented).
- Hybrid retrieval: unified `hybrid_retrieve` (FTS5 + RealEmbedder vectors, `vector_source` on every row) wired into assistant grounding. Re-measured honestly: Qwen vectors barely discriminate (related 0.846 vs unrelated 0.808); top-1 7/12 vs FTS-only 6/12 — retrieval-quality gap NOT closed.
- Generic "delete that" resolution (`resolve_bare_delete`): bare follow-ups resolve against the last mentioned entity, only ever proposed through the nonce confirmation flow; ambiguous or no entity → clarify, never guess.
- Token usage + monthly cost controls (`peter/tokens.py::TokenLedger`): per-call recording, monthly totals, configurable cap + 80% alert + enforcement. No rates built in (cost unpriced until configured). Gap: no provider exposes token usage today, so live calls record unknown counts and the cap only bites on recorded tokens.
- Close-out fix: worker C's `hybrid_retrieve` added 3 broad `except Exception` handlers to `peter/embeddings.py`, tripping the F1.12 no-bare-except test — narrowed to typed exceptions (`sqlite3.Error` / model-load tuple), suite green again.
- Full suite (coordinator re-run): **2,050 passed, 9 skipped, 0 failed** (2,059 collected). Tracker: 66 verified / 11 not-verified / 64 partial / 20 missing / 29 blocked; implementable remaining 95.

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
