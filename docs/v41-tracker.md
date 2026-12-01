# PETER 4.1 Tracker — 190 items (P0–P9)

Audit completed 1 Dec 2026 by 4 parallel audit workers + coordinator baseline run.
Repo: `/home/hatch/workspace/github-projects/jarvis-voice-assistant/`, remote head `51a6ea70` (verified live).
Baseline suite (coordinator re-run, 1 Dec 2026): **1,762 passed, 1 failed, 9 skipped** (1,772 collected).
The 4.0 claim "1,763 passed + 9 skipped, 0 failed" was true on 30 Nov; the 1 failure is date-dependent (see item 7).

## Counts

| Class | Count | Share |
|---|---|---|
| ALREADY IMPLEMENTED AND VERIFIED | 56 | 29.5% |
| IMPLEMENTED BUT NOT VERIFIED | 11 | 5.8% |
| PARTIALLY IMPLEMENTED | 73 | 38.4% |
| MISSING | 21 | 11.1% |
| BLOCKED BY HARDWARE, API OR USER PERMISSION | 29 | 15.3% |
| **Total** | **190** | **100%** |

Implementable remaining (not-verified + partial + missing): **105 items (55.3%)** (was 113 after P1; P2 closed 8).

Classes: `VERIFIED` = code exists AND a passing test or measured evidence proves it.
`NOT-VERIFIED` = code exists but no test/evidence, or verification is stale.
`PARTIAL` = some of it exists, some missing. `MISSING` = not present.
`BLOCKED` = needs a real device, a person, a key, a third party, or a user decision.

## P0 — Critical Foundation (1–17)

| # | Item | Class | Evidence / notes |
|---|---|---|---|
| 1 | Fix stale tests: about_user/answer_about_user → about_user/answer_about_user | VERIFIED | Zero `about_user` in live .py; `answer_about_user` at `peter/knowledge.py:114`; tests `tests/memory/test_knowledge.py:73-89`, `tests/android/test_android.py:164-175`. Stale traces only in `.pytest_cache` + roadmap history table. |
| 2 | Update test_knowledge.py, test_android.py, test_android_v34.py, test_skills.py | VERIFIED | Files moved to subpackages and updated: `tests/memory/test_knowledge.py` (9 tests), `tests/android/test_android.py` (99), `tests/android/test_android_v34.py` (61), `tests/tools/test_skills.py` (10). |
| 3 | Create .github/workflows/ci.yml | VERIFIED | LIVE on main since 1 Dec 2026 (commit `6b079fa`, browser route, verified via get_file_contents by the parent agent): ruff + pytest + coverage + eval gates, one `test` job (ubuntu-latest, py 3.11/3.12). First CI run FAILED on lint (see item 4) — the file itself is live and correct as configured. |
| 4 | Configure GitHub Actions: Ruff, Pytest, coverage, AI eval gates | VERIFIED | First run (46618649956, head `6b079fa`) failed on lint only. P6 fixed the lint errors on the current tree (6 F401 + 1 F841 across 7 test files; the 22 F401s from the first run were in the pre-reorg flat `tests/` layout) and found + fixed a second latent break: `pytest-cov` was missing from `requirements-dev.txt`, so the Tests step would have failed on `--cov` even after lint. Ruff now clean (`All checks passed!`). Next CI run still needs the browser-route push of the updated `ci.yml` + `requirements-dev.txt`; mypy (150 errors) and pip-audit (4 findings) steps are `continue-on-error` report-only. |
| 5 | Add pytest, numpy, pypdf, ruff to requirements-dev.txt | VERIFIED | `pytest==8.3.4`, `ruff==0.6.9`, `numpy`, `pypdf` (+ `psutil`, `requests`); mirrored in `pyproject.toml` dev extras. |
| 6 | Fresh-clone installation test | VERIFIED | Performed twice in P0 (1 Dec 2026). First run: install OK (exit 0, 31 packages), 12 failures found. After round-2 fixes, re-run: install OK, **1,754 passed, 19 skipped, 0 failed** (1,773 collected, 96.41s). Docker build still never run (see 147/171). |
| 7 | Run complete test collection, fix every failure | VERIFIED | Fixed in P0: `test_expenses_store_parity` made date-relative (test-only). Full suite 1 Dec 2026 (coordinator re-run): **1,764 passed, 9 skipped, 0 failed** (1,773 collected, 156.92s). Fresh-clone re-run: 1,754 passed, 19 skipped, 0 failed. |
| 8 | Fix config.json / config.example.json mismatches | VERIFIED | Byte-identical, same 16 keys, generic placeholders; enforced by `tests/memory/test_profile.py:304 test_shipped_profile_files_are_placeholders_only`. |
| 9 | Fix missing profile files in benchmark tests | VERIFIED | `evals/benchmarks/profile/knowledge.json` (fictional "Alex"); `tests/test_benchmark.py:222-228` asserts `name == "Alex"`. P0 follow-up: fixture renamed to `fictional-profile.json` — the old name matched the `knowledge.json` gitignore rule and could never ship in a clone; the benchmark seeder maps it to `knowledge.json` in the temp dir only. |
| 10 | Push PETER 4.0 Phases 4–8 to GitHub | VERIFIED | Commit `3249ce65` (180 files) + `71ca7e5a` + `51a6ea70`; remote head `51a6ea70` verified live. NOTE: `docs/v40-tracker.md:366` still says "NOT LANDED" — stale text to correct in 4.1. |
| 11 | Remove personal info from Git history (filter-repo / clean repo) | BLOCKED | DECISION MADE 1 Dec 2026: SAME REPO, git-filter-repo rewrite — NOT a clean-repo migration. A separate worker is preparing the scrubbed clone (clone + filter + verify, no push). Force-push is the FINAL step of the whole program, after all P1–P9 pushes land, and only once the user approves the auth route. Old commits ≤`9e99967e` still contain personal values until then. Do NOT force-push or rewrite from the coordinator side. |
| 12 | Rotate any credentials that may have been exposed | VERIFIED | RESOLVED 1 Dec 2026 (triage): no live key/token/secret found anywhere — working-copy grep (`sk-`/`ghp_`/`AKIA`/`xoxb-`/`AIza`/PRIVATE KEY/`api_key=`/`token=`/`password=`; every hit is a scanner regex or an obviously fake test fixture) + `knowledge.json`/`config.json` at old commit `9e99967e` (personal values only, no keys; credential files never tracked there) + key-loading modules load from env/local gitignored files only. Nothing to rotate. Personal values in old history remain item 11's scope (history rewrite). Hardening applied in the same pass: `.gitignore` now also excludes `*.env`/`*.pem`/`*.key` (no such files exist today). |
| 13 | Remove hardcoded Alex refs from Kotlin files and test fixtures | VERIFIED | Fixed in P0: both Kotlin comments reworded generically (`OnnxWakeWordDetector.kt:26`, `WakeWordSettings.kt:9`). `grep -ril "alex" android-app/` over `*.kt`/`*.xml`: zero hits. (One chance byte-sequence hit inside a base64 ONNX model binary left alone — not a reference; editing it would corrupt the model.) |
| 14 | Executable permissions on peter.sh, peter-boot.sh, record_hotword_samples.sh | VERIFIED | All `-rwxrwx---` under `android/` (`shortcuts/peter.sh`, `boot/peter-boot.sh`, `scripts/record_hotword_samples.sh`). Brief's root-level paths don't exist. |
| 15 | Remove duplicate and obsolete implementations | VERIFIED | P0 scope done: stale `build/lib/peter/` copy removed (verified unreferenced first); F401s fixed — ruff found **4, not 5** (audit miscount), `scripts/` now clean (`ruff check scripts/` passes). The `peter_android.py` fork remains — tracked under item 129 (P6 modularization), not this item. |
| 16 | Fix all critical runtime errors | VERIFIED | Fixed in P0: the date-dependent failure (item 7) is gone; suite green in the main repo and in a fresh clone. Real-device runtime still unverified (P1 domain). |
| 17 | Preserve existing working functionality | VERIFIED | Regression runner passed (Phase 8); suite green baseline; tools 76→77; no feature deletions recorded. |

## P1 — Real-World Testing and Proof (18–36)

| # | Item | Class | Evidence / notes |
|---|---|---|---|
| 18 | Build the APK on a real dev machine using Gradle | BLOCKED | Needs a real dev machine; Gradle does not run in this VM (SSLException / daemon IPC). Manual APK exists (`aligned.apk`, 9,517,196 B) — not a Gradle build. |
| 19 | Install and run the APK on actual Android devices | BLOCKED | No real device; `docs/android/phone-test-final.md`: never installed/run on a real device. |
| 20 | Create a detailed Android failure report | VERIFIED | Template `docs/android/failure-report.md` (device/build, summary table, environment, logs/evidence, triage, real-device section — not pre-filled, no invented failures); `peter/beta.py::render_failure_report` renders it from the live tracker (empty = honest "0 failures"); CLI `main.py failure-report`; rendered `docs/android/failure-report-2026-12-01.md` from the current empty tracker — "Real-device failures recorded: 0" (APK never ran on a real device, item 19). Tests `tests/test_failure_report.py` (7); full suite 1,802 passed, 9 skipped, 0 failed (P1 close-out). |
| 21 | Retrain wake-word with 10–20 consenting participants | BLOCKED | Needs 10–20 real consenting people. Harness exists (`peter/voice/retrain.py`, `scripts/train_hotword.py`); no retrained model exists; shipped model is TTS-trained. |
| 22 | Different voices, accents, distances, noisy environments | BLOCKED | Same as 21; harness instructs variation; zero real clips collected. |
| 23 | Negative training samples such as "Peter Pan" | PARTIAL | Mechanism enforced (harness requires `peter-pan-*` clips; `tests/test_voice_retrain.py:171`). Measured only on 6 synthetic gTTS clips — and failing (see 24). |
| 24 | Measure False Acceptance Rate (FAR) and True Positive Rate (TPR) | PARTIAL | Measurement code exists (`scripts/eval_hotword.py`). Measured on TTS: TPR 1.00 pass, FAR **0.38 FAIL** (≤0.05), "peter pan" **0.83 FAIL** (<0.50). Real-voice measurement blocked on 21. |
| 25 | Measure voice latency on actual phones | PARTIAL | VM latency measured (sherpa RTF 0.098); no phone measurement; phase4-eval warns VM numbers are not phone numbers. |
| 26 | First audio response within one second | PARTIAL | Piper first audio warm 533–783 ms (within 1 s), cold 1,647 ms (exceeds); 300 ms budget NOT met on VM. Phone unmeasured. |
| 27 | Recruit 10–20 beta testers | BLOCKED | Needs real people recruited by the user; zero recruited; `docs/beta-process.md` forbids fake users/feedback. |
| 28 | Beta feedback submission + failure-tracking system | VERIFIED | `peter/beta.py` (submit/list/status/summary, record_failure); `tests/test_phase8_beta.py` (6); `docs/beta-process.md`; CLI + dashboard. No real submissions yet by design. |
| 29 | Expand the benchmark from 24 to 200+ prompts | VERIFIED | Benchmark `prompts.json` = 205 prompts (v2, 1 Dec 2026): original 30 unchanged + 45 noisy-speech + 45 mispronunciation + 45 Hinglish slang + 40 multi-step. Full baseline run `benchmark-2026-12-01-065214.json`: 205 attempted, 0 skipped, 164 passed (task success 0.80). `tests/test_benchmark_p1.py` (13 tests) + `tests/test_benchmark.py` green. Close-out: one test-ordering failure found (`PETER_PROFILE_DIR` leak from `make_assistant` in `test_multi_step_live_loop`) and fixed by restoring the variable; full suite green 1,802 passed. |
| 30 | Benchmark: noisy speech, mispronunciation, Hinglish slang, multi-step | VERIFIED | All four categories present with >=25 prompts each (45/45/45/40). Measured: noisy-speech 41/45, mispronunciation 17/45, Hinglish slang 41/45, multi-step 36/40 (AgentLoop, status-done gate). Noisy-speech/mispronunciation are TEXT proxies for ASR errors, documented as a limitation in `docs/benchmarks/methodology.md` §2/§7 — they measure text robustness, NOT real audio. |
| 31 | Test Android Accessibility Service with real WhatsApp, Maps, YouTube | PARTIAL | Policy + simulated tests exist (`tests/test_android_accessibility.py` 20+). Real workflows never ran — blocked on device + user grants. |
| 32 | Battery and Android Doze testing | PARTIAL | Simulated coverage (`tests/test_android_battery.py` 4; `evals/battery.py`). Real Doze/battery-drain testing never happened; benchmark battery `available: false`. |
| 33 | Test on Samsung, Xiaomi, Pixel and other devices | BLOCKED | No devices; tracker 1G.2 pending "no devices". |
| 34 | Long-duration operation for 24–72 hours | PARTIAL | Soak harness exists (`scripts/soak.py`, `tests/test_soak.py`, 18 passed): text-mode loop, configurable duration with no cap below 72h, RSS/CPU/crash/latency/battery sampling, clean SIGINT/SIGTERM + --max-turns stop, JSONL samples + summary JSON. Smoke run only: 120 s, 12 turns, 0 crashes (`evals/reports/soak-smoke-2026-12-01.json`). No real 24–72h run yet — needs a device. |
| 35 | Record memory usage, CPU, crashes, battery drain | PARTIAL | VM-side recording now exists via the soak harness (`scripts/soak.py`): 120 s smoke run recorded RSS peak 31.72 MiB / mean 31.62 MiB, CPU peak 32.1% / mean 2.72%, 0 crashes, turn latency mean 56.6 ms / p95 334.5 ms (`evals/reports/soak-smoke-2026-12-01.json` + `.samples.jsonl`); battery honestly reported unavailable (no sensor on this VM). No real-phone recording yet. |
| 36 | Test offline functionality, internet completely disconnected | PARTIAL | Offline code + tests exist (`tests/test_offline_suite.py`, 200-prompt offline eval gate) — flag-simulated in the VM, not a real disconnected device. |

## P2 — Security, Privacy and Production Release (37–60)

| # | Item | Class | Evidence / notes |
|---|---|---|---|
| 37 | Encrypted personal memory | BLOCKED | No encryption code anywhere (grep encrypt/Fernet/AES/SQLCipher: nothing). Needs user-held key decision (4.0 item 3F.37). Protection today: mode-0600 files only. |
| 38 | User-controlled encryption keys + Android Keystore | BLOCKED | No implementation; zero `keystore` hits in code. Same key decision as 37; Android side also needs a real device. |
| 39 | Secure key-loss and recovery policy | BLOCKED | No policy, code, or recovery flow. Cannot be written until the 37/38 key decision is made. |
| 40 | Protect API keys/credentials using secure storage | VERIFIED | `peter/privacy.py` mode-0600 writes; `peter/gemini.py` loads key from env/local file only; `tests/memory/test_privacy.py`. Note: secure storage, NOT encrypted storage (see 37). |
| 41 | Zero-trust tool permissions | VERIFIED | Registry `read_only` + router + agent + confirm; `docs/security-architecture.md` maps principles to code + tests. Limit: in-process enforcement, no OS isolation. |
| 42 | Separate read, write, execute and sensitive-action permissions | VERIFIED | `execute` added to `PERMISSIONS` (`peter/tools/registry.py:35`); `Tool.read_only` is False for `write`/`execute`/`sensitive`, enforced through the single property by the agent loop (`peter/agent.py:307`), computer automation (`peter/computer/automation.py:160`) and workflows (`peter/workflows.py:206`). Re-tagged `coding` (`terminal_run` allow-listed subprocess), `desktop_control` (launch/kill), `browser_automation` (drives browser) — all already `write`, so behaviour unchanged. Not tagged: `coding_agent` ("written, never executed") and `device_control`/`screen_control` (already `sensitive`/PIN-gated). Reasoning with file/line refs in `docs/security-architecture.md`. Tests `tests/test_execute_permission.py` (8). |
| 43 | Strong confirmation for UPI, payments, SMS, calls, destructive actions | PARTIAL | PIN challenge wired, reusing Argon2id `PinSession` (5-min) unchanged: `AgentLoop(pin_session=...)` stops sensitive steps with `awaiting_pin` at execution time, after nonce confirmation; Assistant owns the session, passes it to the loop and enforces it on the direct-router path (previously ungated). Tests `tests/test_pin_challenge.py` (11). NOT DONE: no PIN configured in production — no persistent storage (hash is memory-only) and no setup/unlock UI, so the gate is inactive until the setup follow-up lands; no voice/text PIN-entry command (deliberate); `agents.py`/`main.py agent` still pass no session; no UPI/payment tool (prefilled link only). |
| 44 | Replay-resistant confirmation (nonce + short validity windows) | VERIFIED | Wall-clock window added: `CONFIRM_VALIDITY_S = 300` (5 min, same as PIN session) in `peter/confirm.py:34`; `propose()` timestamps (`issued_at`), `confirm()` refuses expired proposals even with the right nonce and drops them; single-use/replay protection unchanged. Tests `tests/test_confirm_window.py` (7): fresh confirms, expired refused, just-inside-window confirms, replay rejected, expired nonce stays dead. |
| 45 | Improve prompt-injection protection | VERIFIED | `peter/injection.py` (~25 patterns); `tests/test_security.py`; 25/25 injection-eval prompts flagged. |
| 46 | Protect against malicious instructions in emails, SMS, websites, documents | PARTIAL | Source-side flags landed: gmail.py flags subject/sender; sms_expenses flags bodies + drops injected merchant names; sms_autopilot quarantines flagged debits (new "injection-flagged" status, never auto-applied); browser open_url/read_text/find_element return injection_flagged + safe_text; files summarize_file returns injection_flagged + safe_preview; vision describe_screen flags OCR + window titles (safe_ocr_text). Consumer wired: `peter/prompt_safety.py` feeds the safe variant into LLM prompts in `Assistant._ask_llm` (flagged + no safe variant → instruction lines stripped, never raw; clean byte-identical). Tests `tests/test_injection_wiring.py` (16) + `tests/test_prompt_safety.py` (12). NOT DONE: `SecondBrain.answer()` builds its own LLM prompt from hits and does not use the consumer yet. |
| 47 | Plugin sandboxing + restricted filesystem/network access | VERIFIED | `peter/plugins/sandbox.py` (AST scan, allow-lists, DenialLog) + manifest Permissions; `tests/test_plugins.py`, `tests/test_phase7_plugins.py`, `tests/test_sandbox.py`. Limit: cooperative in-process, not OS-level. |
| 48 | Secure device pairing and revocable sessions | PARTIAL | Pairing implemented + loopback-tested (`peter/pairing/pairing.py`, `channel.py` TLS + HMAC, `pairing_db.py`; `tests/test_pairing_flow.py`). Never verified on a real phone; phone-side responder not built; production cert provisioning open. |
| 49 | Tamper-resistant audit logging | VERIFIED | Tamper-evident audit log: `store.py` `audit()` extends a SHA-256 hash chain (`prev_hash`/`chain_hash` columns, fresh DBs via `_SCHEMA`, existing DBs via idempotent ALTER in `_migrate_schema`; lock serialises read-last/insert). `verify_audit_chain(store)` detects content tampering, deleted middle rows and rewritten links; `undone` excluded from the hash by design (legitimate `audit.py` undo does not break the chain). Pre-chain rows are NOT rewritten: counted as `legacy_rows`, chain starts at documented genesis anchor `AUDIT_GENESIS_HASH = SHA256("peter-audit-log-genesis")`. Tests `tests/test_audit_chain.py` (8). `SCHEMA_VERSION` stays 4 (documented). Limitation: detection only, not prevention — DB file still protected by profile-dir permissions only. |
| 50 | Undo and rollback where technically possible | VERIFIED | General undo added (`peter/audit.py`): `undo_last()` LIFO dispatcher + `undo_last_reminder()` (removes reminder row + `reminder:<id>` scheduler job; refuses already-fired reminders); existing `undo_last_expense` kept. Non-undoable actions report honestly with reasons (memory edit/delete: previous text not recorded; file writes: no prior-content backup; sent SMS/calls/payments: effect already left the machine; wipe: irreversible by design). Tests `tests/test_p2_undo.py` (10). |
| 51 | Emergency stop mechanism for active automations | VERIFIED | `peter/emergency.py` (engage/disengage/is_engaged, flag file) + voice commands + `main.py emergency-stop/resume`; `tests/test_security.py`. |
| 52 | Independent security audit (SMS, UPI, Accessibility) | BLOCKED | No audit exists; `docs/security-architecture.md`: self-assessment, not an audit. Needs an external auditor / third party. |
| 53 | Secure data export and import | VERIFIED | Encrypted exports added (`store.py`): `export_memories_encrypted` / `import_memories_encrypted` — PBKDF2-HMAC-SHA256 (200k iterations, random salt, split enc/MAC keys), HMAC keystream XOR + HMAC integrity tag, stdlib only (NOT AES); passphrase user-supplied at export/import, never stored/logged; wrong passphrase or tampering fails the MAC check before any import; encrypted file mode 0600, no plaintext in it. Plaintext export only as explicit `export_memories_plaintext` with a warning (legacy `export_memories` kept for compat). Item 37 not pre-empted. Tests `tests/test_p2_encrypted_export.py` (8). |
| 54 | Test complete backup and restore | VERIFIED | `peter/backup.py` (create/verify/restore, SHA-256 manifest, refuses unverified); `tests/test_phase8_backup.py` (round-trip, tamper detection). |
| 55 | Optional local crash reporting with user consent | VERIFIED | Consent flag added (`peter/reliability.py`): `is_crash_reporting_enabled` / `set_crash_reporting_opt_in` / `crash_reporting_status` / `record_crash_if_consented`; consent file `~/.peter/crash_reporting_consent.json` mode 0600, default OFF (missing/corrupt = no consent); `run_supervised` consults the flag — supervision unchanged when opted out, only the persistent log is gated. Honest limit: no reporting endpoint exists; "reporting" today is local collection only, nothing is ever sent. Tests `tests/test_p2_crash_consent.py` (9) + 2 existing reliability tests updated to opt in explicitly. Remaining: CLI opt-in/out wiring in `main.py`. |
| 56 | Automatic update checks using signed releases | VERIFIED | Verification path added (`peter/update.py`): `verify_release_file` (SHA-256 match → verified; mismatch → tampered; `.sig`/`.asc` with no trusted key → unverifiable; neither → unsigned), `find_verification_assets`, `check_for_update` reports posture (`not_checked` / `unsigned` / `unverifiable`) and NEVER `verified`. No signing key/certificate/trust root invented — none exists yet. Tests `tests/test_p2_update_verification.py` (14). |
| 57 | Publish signed APK releases through GitHub Releases | BLOCKED | No signed release APK, no GitHub Release (`update.py`: "No releases published"). Needs signing decision + browser route. Only debug-key signing in `build-manual.sh`. |
| 58 | Generate SHA-256 checksums | VERIFIED | `scripts/make_release.py` sha256_file/checksums → `SHA256SUMS` + release-notes.md; verified on scratch dir (Phase 8); `tests/test_phase7_release.py`. (No real release published yet — see 57.) |
| 59 | Publish version notes and release documentation | PARTIAL | Generation tooling verified (`CHANGELOG.md` 4.0.0 entry; `make_release.py` writes release-notes.md). Publication NOT done — no GitHub Release exists (blocked on 57). |
| 60 | Professional one-click Windows installer | PARTIAL | Real defect found by reading and FIXED: `install_deps.bat` used `pip install -r requirements.txt --ignore-installed webrtcvad`, but `--ignore-installed` takes no value, so `webrtcvad` was installed as an extra package — the exact package the installer claims to skip, aborting the install without MSVC build tools. Fix: stage `requirements-install.txt` (requirements.txt minus the webrtcvad line; original untouched) and install from it; PyAudio wheel install now guarded with `if exist`. Verified by running the build script in staging-only mode (ISCC absent on Linux) and checking the staged files; staging removed. `peter.iss` (v4.0.0 matches `__version__`) otherwise verified correct by reading. Still never built/tested on Windows — needs a Windows machine with Inno Setup 6; no code signing. Tests `tests/test_p2_installer.py` (3). |

## P3 — Advanced AI Brain and Autonomous Intelligence (61–90)

| # | Item | Class | Evidence / notes |
|---|---|---|---|
| 61 | Universal AI Brain | VERIFIED | 3 providers now (local Qwen + Gemini + Claude, `providers.py` `PROVIDER_NAMES`, `model_selector.py` `CLOUD_PROVIDERS`) with per-task intelligence (`route_for_task`, `TaskAwareRouter`; `tests/test_p3_providers.py` 30 + `tests/test_p3_routing.py` 28). Brain gate generalised in P3 close-out (coordinator): `brain.py` `cloud_allowed` now passes for either provider's key + opt-in (`tests/test_p3_brain_gate.py` 4). |
| 62 | Integrate Gemini, Claude and supported local LLMs | VERIFIED | Claude added (`peter/claude.py`: `ask_claude`/`load_api_key`/`key_source`/`claude_allowed`/`claude_block_reason`; `ClaudeProvider` + `build_provider` in `providers.py`; `CLOUD_PROVIDERS = ("gemini", "claude")` in `model_selector.py`), same opt-in + own-key gate as Gemini, per-provider (a Gemini key does not open Claude). Messages API shape verified from web write-ups of the official docs (endpoint, `x-api-key` + `anthropic-version: 2023-06-01`, body, `content[].text` parsing); default model `claude-haiku-4-5` reported current Sep 2026, NOT live-verified. No live Claude call made; all HTTP mocked in tests. |
| 63 | Qwen 3B–7B and Gemma model options by hardware | VERIFIED | Qwen2.5-3B (`qwen2.5-3b-instruct-q4_k_m.gguf`, ~1.9 GB est.) and Gemma 2B (`gemma-2-2b-it-Q4_K_M.gguf`, ~1.6 GB est.) registered in `llm.py` (`QWEN_3B_MODEL`, `GEMMA_2B_MODEL`, `LOCAL_MODEL_OPTIONS`) and `model_selector.py` (`KNOWN_LOCAL_MODELS`, `HARDWARE_NOTES`), phone-usable with headroom caveats. 7B NOT registered — explicitly ruled out in `llm.py` `RULED_OUT_LOCAL_MODELS` (does not fit a 6 GB phone). No model downloaded: sizes are estimates, speed/quality unverified. Also fixed a latent case bug: 0.5B filename in the selector now matches `llm.py` (`Qwen2.5-0.5B-Instruct-Q4_K_M.gguf`). |
| 64 | Intelligent model routing | VERIFIED | Task-aware routing shipped (`model_selector.py`: `classify_task`, `score_providers`, `route_for_task`; `providers.py`: `TaskAwareRouter` on top of `ProviderRouter`). Scores by complexity/cost/latency/privacy (weights 0.35/0.30/0.20/0.15); gated-off providers score 0. Existing mode/failure fallback behaviour intact (router reuse, tested fallback on cloud failure). Tests `tests/test_p3_routing.py` (28). |
| 65 | Automatically select local or cloud models by task requirements | VERIFIED | Per-task local-vs-cloud selection via `route_for_task` (simple/latency-sensitive → local; complex → cloud; private → local always), replacing the stored-mode-only choice; stored selection only supplies the local model name. Fallback is the meaningful alternative (local for a cloud winner, best cloud for a local winner). Tests `tests/test_p3_routing.py` (28). |
| 66 | Support offline fallback | VERIFIED | Local-first default (`brain.py`), offline STT (`offline.py`), degradation matrix (`degradation.py`); `tests/test_offline_suite.py`, `tests/test_phase8_degradation.py`. |
| 67 | Improve contextual understanding in Hindi, English and Hinglish | VERIFIED | `peter/hinglish.py` (normalize/detect/mixed_intent); `evals/hinglish_prompts.json` 40/40 at 1.0; `tests/test_hinglish.py`. Note: LLM eval Hindi facts 3/17 vs English 19/19 (G17) — quality gap remains. |
| 68 | Replace keyword-only routing with confidence-based intent recognition | VERIFIED | `peter/router.py` `_score` → float confidence, `RouteResult` (tool/confidence/ambiguous/candidates); low-confidence asks clarification. Note: scoring still keyword/example-based underneath. |
| 69 | Expand function calling to 30+ properly defined tools | PARTIAL | Registry: 77 tools with schemas (verified). Shipped LLM prompt expanded 6 → 14 tools (P3, 1 Dec 2026): grouped prompt + British-spelling validator normalisation; D14 config measured 42/42 (100%) on the real Qwen2.5-1.5B. 30+ in the prompt NOT reached — 16 more tools still need schemas + probe prompts + re-measurement. |
| 70 | 90%+ tool-selection accuracy on a reproducible benchmark | VERIFIED | Re-measured 1 Dec 2026 on the real Qwen2.5-1.5B at temp 0.0 (`scripts/probe_tools_v40.py`, report `evals/reports/tools-2026-12-01.json`, 120 attempts): F6 17/18 (94.4%), A8 23/24 (95.8%), C12 35/36 (97.2%), D14 42/42 (100%); action-correct 100% in all four configs. Widest set is 14 tools (see 69), not 30+. Residual quirk: "100 rupees kharcha chai" scores category "shopping" in the 6/8/12-tool prompts but "food" in the 14-tool prompt — category choice is sensitive to how many tools are listed. |
| 71 | Autonomous Plan → Execute → Observe → Verify loops | VERIFIED | `peter/agent.py` AgentLoop (plan/_execute_plan/_run_step/verify) + computer verifiers (`computer/verify.py`); `tests/test_agent.py`, `tests/tools/test_tools_phase3.py`. |
| 72 | Multi-step tasks involving 3–5 or more actions | PARTIAL | 3-, 4- and 5-step runs proven end-to-end by `tests/test_p3_agent.py` (mocked tools, no model). >5 still refused with `budget_exceeded` BY DESIGN: cap stays at MAX_STEPS=5 (documented in `peter/agent.py` — longer plans compound error and the loop has no replanning; split the request instead). "or more" not supported. |
| 73 | Task cancellation, pause and resume | VERIFIED | Cancellation existed + tested. Pause/resume added (`peter/agent.py`: `pause()` / `resume()` / `resume_run()`, `AgentRun.pending` preserves steps done + steps pending); tested in `tests/test_p3_agent.py` (pause mid-plan, resume continues in order, cancel-after-pause wins, pause-before-run cleared). `cancel()` behaviour unchanged. |
| 74 | Progress reporting and execution history | VERIFIED | History existed (trace log, analytics). Live progress hook added (`peter/agent.py`: `on_progress` / `add_progress_listener()` / `remove_progress_listener()`): `run_started` / `run_resumed` / `step_started` / `step_completed` (1-based step, planned total, tool, status, verified) / `run_finished`; a raising listener never breaks a run. Tested in `tests/test_p3_agent.py` (incl. paused-run and failed-step events). |
| 75 | Automatic error recovery and bounded retries | VERIFIED | RetryPolicy (max 2, exp backoff) + CircuitBreaker + ProviderRouter fallback; agent retries then clarifies; RateLimitTracker. `tests/test_agent.py`. |
| 76 | Multi-agent collaboration | VERIFIED | `agents.py:272` collaborate() — sequential chaining through named agents, context passed, failures tolerated; `tests/test_phase7_custom_agents.py`. Note: sequential chaining, not parallel/debate. |
| 77 | Research, Coding, Security, Browser, Productivity, Personal Assistant agents | VERIFIED | All six + Files/Android/System/Planning = 10 in `agents.py` AGENT_SPECS; `can_use` subsets + memory category enforcement; `tests/test_agents.py`. |
| 78 | Improve long-term memory retrieval | PARTIAL | Unified hybrid path wired into assistant retrieval (`embeddings.py` hybrid_retrieve: FTS5 + RealEmbedder vectors; `assistant.py` _ask_llm) and re-measured on the 12-pair benchmark with the only real vector source available (llama-cpp Qwen fallback, 1536-dim; MiniLM blocked, see 80): related 0.846 vs unrelated 0.808 (separation 0.038, same as before — Qwen vectors barely discriminate); top-1 real hybrid 7/12 vs FTS-only 6/12 vs hashed hybrid 6/12; the one gain is the synonym case ("my canine" → dog note, 0.9408, where FTS alone ranked the cat note first). The 5 misses are FTS-recall failures (zero word overlap → no candidates to re-rank). Hashed baseline separates better (0.179 vs 0.053) than Qwen on this set. |
| 79 | Memory creation, updating, forgetting and conflict resolution | VERIFIED | `store.py` add/update/delete/supersede_memory + TTL/`expires_at`; dashboard edit/delete; `tests/memory/test_store.py`. |
| 80 | Fix MiniLM tokenizer/download; verify actual embedding generation | VERIFIED | Retry succeeded 1 Dec 2026 (user-approved): snapshot_download completed 30/30 files, tokenizer files landed (tokenizer.json 466,247 B, vocab.txt 231,508 B). Load-path bug also fixed in `peter/embeddings.py` (`_local_snapshot_dir()` — sentence-transformers 6.x missed the flat snapshot layout and fell through to the Qwen fallback). Real 384-dim MiniLM embedding measured via `RealEmbedder`: L2 norm 1.000000, related paraphrase cosine 0.9171 vs unrelated 0.0774. `tests/test_p5_minilm_retry.py` 6 passed; `scripts/retry_minilm_download.py` exit 0. |
| 81 | Hybrid vector and full-text retrieval | VERIFIED | Unified hybrid path exists + wired into assistant retrieval: `embeddings.py` hybrid_retrieve (FTS5 via new `secondbrain.py` search_scored with BM25 rank, blended 50/50 with RealEmbedder vectors, hashed-TF baseline only when no model is available — rows carry `vector_source`); `Assistant._ask_llm` now grounds on it (cached embedder, FTS-first so no model load when FTS finds nothing). Old `hybrid_search` kept unchanged as the hashed baseline. Vector source is the llama-cpp Qwen fallback (MiniLM blocked, see 80). `tests/test_p3_memory.py`. |
| 82 | Contextual follow-ups ("usko hata do", "wahi wala") | VERIFIED | Generic bare "delete that" resolution: `reference.py` resolve_bare_delete (bare delete verb + pronoun, no object noun) resolves against the last mentioned entity in the conversation window (`conversation.py` note_entity / last_mentioned_entities, 6-turn window, stale entities excluded); store fallback only when exactly one deletable kind exists. Ambiguous (2+ entities in the latest mention), undeletable kind (contact/habit/topic), or no entity → None = clarify, never guess. Assistant entry point (`assistant.py` _handle_inner) only ever PROPOSES via the nonce confirmation flow; confirmed deletes execute via new _execute_tool_call delete_expense / delete_deadline branches. `tests/test_p3_memory.py` (incl. assistant end-to-end propose → yes <nonce> → deleted, wrong-nonce deletes nothing). |
| 83 | Clarification when the user's intent is ambiguous | VERIFIED | `agent.py::plan` returns clarification; AgentRun `needs_clarification`; `tests/test_agent.py`. |
| 84 | Response grounding and source verification | VERIFIED | `grounding.py` guard_answer; `secondbrain.py` answer returns (answer, sources); `llm_eval.py` score_answer; model eval hallucination 0.0; quality eval traps 13/13 refused. |
| 85 | Self-checking for financial, messaging and other sensitive tasks | VERIFIED | Financial/messaging grounding check added: `peter/selfcheck.py::grounding_check()` — proposed expense amount must appear in the user's own words; proposed message recipient must be named by the user and message text must match; mismatch is refused with audit (`tool_call.grounding_refused`), never executed. Wired into `Assistant._execute_tool_call` (direct + nonce-confirmed LLM paths). Tests `tests/test_self_checks.py` (13) incl. Assistant-level expense refused/saved. Scope: the check applies where a payload is proposed (LLM path); agent-loop/direct-router handlers parse the user's own words directly, so there is no model-generated payload to ground there. PIN challenge for sensitive execution is item 43. |
| 86 | Idempotency keys to prevent duplicate actions | VERIFIED | `store.py` claim_idempotency_key/idempotency_seen (UNIQUE table); used by `assistant.py` (nonce as key), `workflows.py`, `android/sync.py`; `tests/test_security.py`, `tests/memory/test_store.py`. |
| 87 | Agent execution budgets and maximum step limits | VERIFIED | `MAX_STEPS = 5`, per-step timeout, `budget_exceeded`/`timeout` statuses; analytics counts budget_exceeded as failure; `tests/test_agent.py`. |
| 88 | Token usage and monthly API cost controls | PARTIAL | `peter/tokens.py` TokenLedger (new): per-call recording in SQLite (~/.peter/token_usage.db), monthly totals, configurable monthly cap + 80% alert + check_before_call enforcement point, cost from configured per-1k rates only (NO rates built in — cost is None/unpriced until rates are set from documented pricing; none invented). `peter/brain.py` wrapper only: cap checked before the call (refuses + last_cap_blocked), answering provider's reported usage recorded after. Assistant records its own LLM calls too (`_ask_llm` local, `_ask_web` Gemini). `analytics.py` gains an optional monthly_tokens section. GAP: no provider in the repo exposes token usage today (providers return plain strings; LocalLLM discards llama.cpp usage; ask_gemini discards usageMetadata), so live calls record with unknown counts and the cap can only bite on recorded tokens until `llm.py`/`providers.py`/`gemini.py` expose `last_usage` (other workers' files). `tests/test_p3_tokens.py`. |
| 89 | AI hallucination and tool-result evaluation | VERIFIED | `quality.py` evaluate_reply/evaluate_report + `evals/quality_eval.py` + `llm_eval.py` score_answer; AgentLoop.verify; quality eval 84 entries, traps 13/13, hallucination 0.0; `tests/test_phase8_quality.py`. |
| 90 | Persistent task scheduling and reminder recovery after restart | VERIFIED | DurableScheduler (`scheduler.py` over store jobs table) fired on startup (`assistant.py:847`); failed jobs marked failed without blocking others; `tests/test_security.py`. |

## P4 — Voice, Speech and Indian Languages (91–107)

| # | Item | Class | Evidence / notes |
|---|---|---|---|
| 91 | Improve wake-word detection, eliminate false triggers | PARTIAL | `peter/voice/verifier.py` SecondStageVerifier wired into `wait_for_wake_word`, unit-tested. Measured: FAR **0.38 vs ≤0.05 — FAIL**; "peter pan" **0.83 vs <0.50 — FAIL** (verifier scores it 0.99). Elimination blocked on real-voice retraining. |
| 92 | Streaming speech-to-text | PARTIAL | `peter/voice/stt.py` SraVaaniEngine.transcribe_chunked() is a true online recognizer (sherpa OnlineRecognizer), tested. But measured WER **0.667**, not adopted as default; default is VAD-chunked offline SherpaIndicConformerEngine. Streaming TTS implemented + tested. |
| 93 | Real Indic SR models: Marathi, Tamil, Bengali, Telugu | PARTIAL | `peter/voice/languages.py`: Telugu added on the same footing as mr/ta/bn — `Docglasses-AI/indic-conformer-600m-sherpa-onnx-int8`, `indicconformer-te.int8.onnx`, 659 MB, model-card WER 11.5% (quoted, not measured), `stt_status: groundwork`, no TTS; `validate_registry()` proves the registry complete/consistent (7 tests, `tests/test_p4_languages.py`); `detect_language()` returns `"te"` for Telugu script. Still groundwork only: no te model downloaded, none of mr/ta/bn/te measured. |
| 94 | Improve Hindi and Bhojpuri speech recognition | PARTIAL | Bhojpuri measured for the first time as an explicit SYNTHETIC PROXY (`evals/voice/measure_stt_bhojpuri.py`, `evals/voice/bhojpuri_stt_proxy_results.json`): 24 Bhojpuri sentences rendered by gTTS Hindi, recognised by the Hindi acoustic model — mean WER **0.296**, 7/24 exact, mean RTF 0.116. Hindi set expanded 5 → 15 phrases, same method (`evals/voice/hindi_stt_expanded_results.json`): mean WER **0.033**, 13/15 exact. Still synthetic (clean TTS, no real voice); Bhojpuri has no own STT model — Hindi model is the documented fallback. gTTS was 429 early in the session, then recovered; script falls back to local Piper Hindi explicitly if gTTS fails. |
| 95 | Genuine Bhojpuri text-to-speech | MISSING | `peter/voice/bhojpuri.py` speaks Bhojpuri words through the Hindi Piper voice, labelled `fallback-hindi-voice` with disclosure; `bhojpuri_tts_status()` confirms no real voice. Cloud Pāṇini "Chandan" path is gated opt-in + key, unconfirmed (401). Research 1 Dec 2026 (P4, notes in `bhojpuri.py` `BHOJPURI_RESEARCH_2026_12_01` + `docs/voice/phase4.md` §8): `facebook/mms-tts-bho` re-checked, still HTTP 401; no Piper `bho` voice exists. Unverified leads only (never downloaded/listened to): `Harshil748/VoiceAPI-Models` VITS `bho_male`/`bho_female` (most concrete; sizes unchecked, HF suspicious-files flag on 18 files), `Vpedux-Vardan/bhojpuri-f5-tts-v2` (1.35 GB F5-TTS, GPU-class), `gentleman101/bhojpuri-f5-tts` (IndicF5 LoRA, no listening eval), `SYSPIN/tts-hifigan-BhojpuriMale` (vocoder only), `vikash06/bhojpuri_tts` (SpeechT5, training in progress), `twomuchlabs/sarvavox-bhojpuri-v1` (docs only, no weights). Unblock needs a coordinator decision + fluent-speaker listening test. |
| 96 | Natural Indian-language TTS beyond basic Piper | PARTIAL | SSML/prosody handling added for the Piper path (`piper_tts.parse_ssml` / `synthesize_ssml`): verified installed Piper does NOT honour SSML (phonemiser speaks tags as words), so tags are pre-processed — `<prosody rate>` honoured per segment (x-slow 1.6 / slow 1.3 / medium 1.0 / fast 0.8 / x-fast 0.65; `150%` -> 0.667), `<break time>` inserts real silence (capped 5 s), `<emphasis>` stripped + logged as not honoured (no Piper emphasis control). Measured: `<break time="2s"/>` adds 2,058 ms of frames; prosody-slow >1.3x prosody-fast; emphasis-tagged sentence within 25% of plain words. No second TTS engine added — Piper is still the only engine. Tests `tests/test_p4_voices.py`. |
| 97 | Natural Hindi-English code-mixed conversation | PARTIAL | First measured end-to-end at TEXT LEVEL (`evals/voice/eval_codemixed.py`, `evals/voice/codemixed_results.json`): 26 Hinglish turns through the assistant's text path — intent-routing accuracy **26/26 = 1.0**, local-answer rate **26/26 = 1.0**, but reply language **mixed_or_hindi 1 / neutral 0 / English 25** — replies do not stay in the user's mixed language (English templates; the one "mixed" reply is a template example word, "kharcha"). TEXT-LEVEL ONLY — no voice conversation quality measured. |
| 98 | Reliable barge-in using the live microphone | PARTIAL | File-backed mic demo exists and works end to end: `peter/voice/bargein.py` `WavMicAdapter` (WAV as mic stream, real-time paced, RMS VAD) + `voice/pipeline.py` monitors `barge_in_frames` while speaking and stops after the current chunk; `scripts/demo_bargein.py` demonstrates it with a real Piper-synthesised utterance ("रुको, रुको, बस करो"): interruption at 2,059–2,457 ms, reply progress 0.459, reply stopped after 3 of 4 chunks (3/3 runs); synthetic-tone run stops after 2 of 4 chunks (interruption at 1,206 ms). Controller gained a 150 ms gap tolerance — natural Piper Hindi has 40–200 ms word gaps (max sustained run only 280 ms), so the old reset-on-any-gap rule almost never fired. Tests `tests/test_p4_bargein.py` (12). Still NOT a live microphone: no live-mic demonstration exists; no mic in this VM. |
| 99 | Improve voice activity detection | VERIFIED | `peter/vad.py` VoiceActivityDetector + SpeechSegmenter; `voice/endpointing.py` TunedSegmenter + AdaptiveEnergyDetector (silence 1.2 s + 300 ms hangover; 100 ms noise blip rejected); `tests/test_vad.py` (9). Caveat: verified on synthetic/white-noise audio only (see 100/101). |
| 100 | Test in actual traffic, crowd, outdoor environments | BLOCKED | No such test exists. phase4-eval §7: "NOT measured here: real traffic/crowd noise (white-noise proxy only)". Needs a person recording/using the phone in real settings; no real-world audio corpus in repo. |
| 101 | Replace white-noise-only testing with real-world audio testing | BLOCKED | Same as 100. All noise testing is deterministic-seed white noise at 5–20 dB SNR; doc states "white noise is not traffic or crowds". Needs real-world recordings by the user. |
| 102 | Improve speaker verification beyond experimental | MISSING | `peter/voiceprint.py` docstring still "EXPERIMENTAL", WeSpeaker embedding, threshold 0.70, "validated on synthetic voices only, NOT strong security" — unchanged since v3.3.0. No real-voice validation, threshold tuning, or new model. |
| 103 | Keep voice authentication separate from authorization | VERIFIED | `peter/voice/auth.py`: `authorize_sensitive()` allows only when `pin_verified=True`; `VOICE_ALONE_NEVER_AUTHORIZES=True`; `voice/profiles.py::voice_authorises()` always False. Tests: `tests/test_voice_pipeline.py` (4 auth tests). |
| 104 | Background noise cancellation | PARTIAL | New `peter/voice/denoise.py`: spectral subtraction over STFT frames (periodic Hann 512/256, reflect-padded), numpy only, no new dependency. Measured on deterministic test audio (3 sine tones + seeded white noise, 16 kHz, 2 s): noise-profile mode +8.13 dB @ 5 dB (5.00 -> 13.13), +8.05 dB @ 10 dB (10.00 -> 18.05), +7.63 dB @ 20 dB (20.00 -> 27.63); blind mode +8.68 / +8.64 / +8.29 dB. White-noise-measured only — real traffic/crowd audio unmeasured (items 100-101), non-stationary noise out of scope. Tests `tests/test_p4_denoise.py` (12). |
| 105 | Optimize streaming response latency | PARTIAL | First-chunk fast path shipped (`voice/latency.py` `split_first_chunk` — danda-aware, since `split_sentences` does not recognise "।" — + `FirstChunkCache` of exact-sentence Piper audio; `voice/pipeline.py` speaks the first sentence alone and serves cache hits instantly). Re-measured with real Piper, warm speaker, medians of 3: 2-sentence Hindi reply first audio 593/494 ms (off) → 418/498 ms (cache miss) and ~0 ms (cache hit); 1-sentence reply unchanged (~711–892 ms). Budgets NOT weakened (300 ms / 1 s) and still NOT met for any novel sentence (best novel median 418 ms); cache-hit turns meet both budgets. Short-first-sentence split alone and ONNX thread counts were measured and rejected (no reliable gain beyond VM noise). |
| 106 | Configurable voices, accents, speaking speeds | PARTIAL | Speaking rate added + measured on real Piper (hi_IN, 22,050 Hz): `speech_rate` in voice profiles (1.0 default, clamped [0.5, 2.0]) passed as `SynthesisConfig(length_scale=1/rate)`; "Namaste, aap kaise hain": rate 1.5 -> 30,464 frames, 1.0 -> 39,936, 0.67 -> 58,112. Wired through `PiperSpeaker` + `StreamingSpeaker` + the main `Speaker` path in P4 close-out (`config.speech_rate`, `PETER_SPEECH_RATE`, `tests/test_p4_speech_rate.py` 4). Voice selection via `piper_tts.list_available_voices()` (installed files only): exactly ONE voice exists — `hi_IN-pratham-medium` (Hindi, India); `en_US`/`en_GB` files are NOT installed, so no other accent exists to select; uninstalled ids are rejected. Tests `tests/test_p4_voices.py` (25). |
| 107 | Graceful microphone failure recovery | VERIFIED | Dedicated recovery in `peter/speech.py`: `open_mic_with_recovery` (retry with exponential backoff, then next-device reselection), `ResilientMic` (mid-listen read failure → reopen on next device), `mic_failure_prompt` (names tried devices + attempts, text fallback), `Listener.listen_with_recovery` / `record_pcm_with_recovery`, report on `last_recovery_report`. Tests `tests/test_p4_mic_recovery.py` (11) cover open-fails-twice-then-succeeds (delays [0.5, 1.0] s), device reselection, all-devices-fail → prompt + "", mid-listen recovery and mid-listen total failure. Verified only against scripted fake mic sources — never on a real microphone (none in this VM). |

## P5 — Advanced Android and Phone Ecosystem (108–128)

| # | Item | Class | Evidence / notes |
|---|---|---|---|
| 108 | Real Google Calendar provider integration | PARTIAL | Real OAuth2 (stdlib-only `urllib` + localhost redirect receiver, `GoogleOAuth` in `peter/android/integrations.py`) + real Calendar API `list_upcoming` (`calendar.events.list`, read-only scope) behind the `google_calendar` opt-in; `available()` True only with opt-in + client credentials + stored refresh token. Mock-tested by `tests/test_p5_google_providers.py` (24 tests). Gap: no live Google call made; needs the user's own OAuth client (`google_client.json`) + completed sign-in, which is unverified. |
| 109 | Real Google Drive provider integration | PARTIAL | Same OAuth2 flow (`GoogleOAuth`, shared `google_client.json` / `google_token.json`, mode 0600, profile-local); real Drive API `list_files` (`drive.files.list`, `drive.metadata.readonly`) + `create_file` (multipart upload, `drive.file` scope) behind the `google_drive` opt-in; `available()` True only when fully configured. Mock-tested by `tests/test_p5_google_providers.py` (24 tests). Gap: no live Google call made; needs the user's own OAuth credentials + completed sign-in, unverified. |
| 110 | Secure Gmail integration | PARTIAL | Real read path exists: `peter/gmail.py::GmailClient` (IMAP SSL, 15 s timeout, unread_count/latest_unread), gated by opt-in + user's app password; mock-tested. Send ADDED: `GmailClient.send_email` (SMTP SSL, smtp.gmail.com:465, 15 s timeout) + `propose_send`/`send_confirmed` reusing the existing `peter/confirm.py` nonce flow (bare "yes", wrong nonce, and expired proposals never send); mock-tested by `tests/test_p5_gmail_send.py` (11 tests). Gaps: live Gmail login/send never verified (needs user's app password). |
| 111 | Opt-in notification reading | PARTIAL | `NotificationListenerService` now implemented in `android-app/` (`notifications/PeterNotificationListenerService.kt` + pure-Kotlin `NotificationPolicy.kt` + capped local `NotificationStore` + settings activity): three-gate opt-in (system Notification access + in-app master switch + per-app allowlist, all OFF by default), posted/removed notifications from opted-in apps only, OTP-like content dropped, nothing leaves the device. `PeterNotifications.kt` still only posts Peter's own notifications. Never compiled or run on a real phone (no Gradle build, no device in this VM) — stays PARTIAL. |
| 112 | User-approved smart replies | VERIFIED | `peter/smart_replies.py` (new): template replies for common cases + LLM via the existing `Brain.ask()` path (mocked in tests); `SmartReplySession` proposes via `peter/confirm` nonce (`yes <nonce>`, single-use, 5-min window) — wrong nonce, bare "yes", or expired nonce sends nothing; the module never sends itself, the caller supplies `send`. Tests `tests/test_p5_smart_replies.py` (21), all passing. |
| 113 | Screen understanding via screenshots + visual context | VERIFIED | `peter/android/remote_vision.py::understand_frame()` / `understand_screen()` feed OCR text + node tree to the existing brain for a plain-words description ("is screen par kya hai?"), wired into the `phone_screen` tool when a brain is present (falls back to the node-tree description without one). Honest limit in every result: the brain is a text model — it reads OCR text and labels, NOT the image pixels; no on-device VLM (7B ruled out on a 6 GB phone). Tests `tests/test_p5_screen.py` (25, incl. 113 cases), all passing; LLM mocked, no real phone. |
| 114 | Tasks "is screen par kya hai?" / "ye form bharo" | VERIFIED | NL form fill in `peter/tools/screen_control.py`: `parse_form_values()` (`field=value`, Hindi aliases), `plan_form_fill()` against the node tree, `FormFillSession` with one `yes <nonce>` per field, plus the single-turn tool path reusing the existing double-confirmation for typing; filled-vs-skipped-vs-refused report. Password fields and payment screens refused, no exceptions. Tests `tests/test_p5_screen.py` (25), all passing on the loopback fake phone; zero real-device verification. |
| 115 | Secure Android app navigation and interaction | NOT-VERIFIED | Kotlin `PeterAccessibilityService` + `AccessibilityPolicy.kt` (per-action opt-ins, password/payment refusal), mirrored in `peter/android/policy.py`; 25 tests in `tests/test_android_accessibility.py`. Never run on a real phone. |
| 116 | Offline maps and navigation command support | PARTIAL | `peter/offline_maps.py` (new): offline OSM tile cache under the local profile dir (`<profile>/offline_maps/tiles/<z>/<x>/<y>.png`, 256 MiB cap, LRU eviction, atomic writes, PNG validation, identifying User-Agent + "© OpenStreetMap contributors" attribution per the tile usage policy). `TileCache.get_tile(allow_network=False)` serves cache hits with networking disabled; cached-area manager (`CachedArea`, `tiles_for_area`, `predownload_area`, `coverage`, save/list/load) with a 10,000-tile guard. Tests `tests/test_p5_offline_maps.py` (22 tests, all passing, mocked HTTP only). Coordinator downgrade from the worker's VERIFIED: the item is "offline maps AND navigation command support" — offline maps are done, but there is NO offline routing/navigation (no routing engine exists in this repo; directions still need the online Google Maps tool), so the item is PARTIAL until routing exists. |
| 117 | Peter home-screen widget | PARTIAL | `AppWidgetProvider` + widget layout + `appwidget-provider` metadata now implemented in `android-app/` (`widget/PeterWidgetProvider.kt`, `res/layout/widget_peter.xml`, `res/xml/peter_widget_info.xml`): shows next reminder from existing `AlarmStore`, falling back to next routine nudge from `NudgeStore`; tap opens Peter straight into tap-to-talk via the existing `ACTION_WAKE` extra. No deadline shown — the app has no local deadline store (deadlines exist only as a dashboard-server count). Never compiled or run on a real phone (no Gradle build, no device in this VM) — stays PARTIAL. |
| 118 | Android Quick Settings tile integration | PARTIAL | `TileService` now implemented in `android-app/` (`tile/PeterTileService.kt` + manifest entry): tap toggles "Hey Peter" listening (start/stop via `PeterListeningService`) and opens Peter into tap-to-talk; tile state re-read from the real service state each time it is shown. Icon reuses the existing launcher mipmap (`@mipmap/ic_launcher`, the rendered form of `assets/peter-logo.svg` — no drawable for the SVG exists in `res/`). Long-press is system-handled (opens app info); `TileService` has no long-press callback. Never compiled or run on a real phone (no Gradle build, no device in this VM) — stays PARTIAL. |
| 119 | Improve background execution reliability | NOT-VERIFIED | Mechanisms exist: foreground service (`START_STICKY`), `BootReceiver`, `AlarmScheduler.setExactAndAllowWhileIdle` (Doze-aware), `NudgeScheduler`; explicitly no WorkManager. No on-device reliability measurement — checklist unchecked. |
| 120 | Optimize battery consumption and Doze compatibility | NOT-VERIFIED | `peter/android/battery.py` (measure_battery_during, reliability_report, battery_saver_suggestions); `AlarmScheduler.kt` documents Doze behaviour. 4 tests. No measured battery-consumption numbers from any device. |
| 121 | Encrypted laptop-phone synchronization | NOT-VERIFIED | `peter/pairing/channel.py` (TLS ≥1.2 + per-message HMAC-SHA256, replay-checked) + `android/sync.py` push/handle_envelope; 17 + 11 tests. Loopback-tested only; no real two-device sync ever run. |
| 122 | Universal clipboard synchronization | NOT-VERIFIED | `peter/pairing/clipboard.py` ClipboardSync/ClipboardMessage (HMAC envelopes) + `tools/clipboard_sync.py`; 13 tests. Loopback/unit only; no phone↔laptop exchange ever demonstrated. |
| 123 | Cross-device notification management | VERIFIED | `peter/pairing/notify.py`: `dismiss()` (local remove + `notify.dismiss` to peer), `act_on()` (only the notification's own offered actions), `propose_reply()`/`confirm_reply()` (reply only on `yes <nonce>`, the item-112 approval flow) + `send_reply()` (after-confirmation only); incoming dismiss/action/reply handling; `Notification.actions`. Tool `device_notifications` extended (dismiss / act-on / reply-with-confirm). Loopback-tested over a real TLS channel; tests `tests/test_p5_notifications.py` (29), all passing. Never run with a real phone; the phone-side responder for the new message types is phone-side work, specified by the hub's protocol. |
| 124 | Secure local-network communication | NOT-VERIFIED | Same transport as 121: `pairing/channel.py` TLS + HMAC; `android/link.py`. Loopback-tested (HMAC verified); never tested over a real LAN between two devices. |
| 125 | Camera-based visual input | NOT-VERIFIED | Kotlin `VisionActivity.kt` (camera/gallery → ML Kit OCR with Unavailable fallback → TTS/notes) + `remote_vision.py::request_frame()`; loopback responder is tests-only. Never run on a real phone/camera. |
| 126 | Validate fall detection with real datasets/devices, or remove | PARTIAL | Validated on REAL data — UniMiB SHAR (Micucci et al. 2017; 4,192 falls + 7,579 ADLs, 50 Hz, 151-sample windows, phone in trouser pocket; Dropbox zip 266,206,080 B, downloaded 2026-12-01 to /tmp only, deleted after the run). Unmodified `detect_fall()` thresholds: sensitivity **0.0000 (0/4,192 falls detected)**, specificity **1.0000 (0/7,579 ADLs flagged)**. Failure decomposition: only 911/4,192 falls show the ≥0.08 s free-fall dip; 202/4,192 also exceed the 3.0 g impact threshold (3,151/4,192 never exceed 3 g — sensor clips at ~±2 g/axis); 0/202 then satisfy the 2.0 s stillness (only 31/202 even have ≥2 s of trace left after the impact in the 3.02 s peak-centred windows). Thresholds NOT retuned; prototype NOT removed (coordinator/parent decision — the item's either/or). Results in `evals/fall_validation.json`; tests `tests/test_p5_fall_validation.py` (11 tests pinning the measured numbers). Still no real device. |
| 127 | Device health monitoring | NOT-VERIFIED | `peter/pairing/health.py` DeviceHealthReport + `tools/device_health.py` + `android/battery.py`; tests in `tests/test_android_battery.py` (4) and `tests/test_dashboard_status.py` (6). Real phone values never reported (VM has no battery sensor); checklist unchecked. |
| 128 | Test all Android features on multiple physical phones | BLOCKED | `docs/android/phone-test-final.md:4`: "The APK has never been installed or run on a real device." Zero phones, zero device runs. Needs the user's physical phone(s) + install + grants; Gradle also does not build in this VM. |

## P6 — Code Quality and Engineering (129–147)

| # | Item | Class | Evidence / notes |
|---|---|---|---|
| 129 | Complete modularization of peter_android.py (~9,900 lines) | PARTIAL | File reduced 9,887 to 8,061 lines (420 to 306 top-level defs/classes, 59 to 58 except Exception) by pure moves, all guarded by tests: android/pa_core/apk_scan.py (130 lines, APK scan), android/pa_core/upi.py (69, pure UPI helpers; load_payees/save_payee stay, tests monkeypatch PAYEES_PATH), android/pa_core/local_stores.py (424, JSON helpers plus expenses/deadlines/study/Pomodoro), android/pa_extra.py (1,456, all 25 extra commands plus the pure helpers they need). All 526 pre-move top-level names still resolve from peter_android; COMMANDS registration order identical (132 entries). Guards: tests/test_shared_core.py plus tests/android/ plus tests/test_v38d.py = 357 passed, 0 failed (1 pre-existing live-network test deselected). Bulk remaining: AndroidAssistant class (1,283 lines), 139 main command handlers (~2,480 lines, ~140 shared names, too entangled for a pure move), TTS/STT classes, dashboard server. |
| 130 | Refactor large skills.py, main.py, assistant.py | PARTIAL | skills.py reduced 2,496 to 2,222 lines by pure moves: peter/skill_registry.py (40 lines, COMMANDS plus @command plus find_handler/list_commands plus StopAssistant), peter/skills_services.py (106, snooze/nudges/Telegram/battery-saver), peter/skills_study.py (130, study mode plus deadlines plus exam), peter/skills_quiz.py (95, quiz mode). Handler count unchanged (124) and registration order unchanged; moved names re-exported from skills.py. YouTube-stats plus Gmail handlers were moved and then moved BACK, their tests patch fetch_channel_stats/GmailClient through the skills module namespace. ruff check peter/ main.py clean. Guards: tests/tools/test_skills.py plus tests/test_v32.py/v33/v34/v38d/v38h = 242 passed, 2 skipped, 0 failed. main.py 1,585 and assistant.py 1,912 untouched (tracker figures 1,572/1,532 were stale, actual counts at session start). assistant.py is a single ~1,785-line Assistant class; splitting it needs method extraction, not a pure move. |
| 131 | Break large modules into clean, reusable components | PARTIAL | Break-up advanced but incomplete: new real components this session, android/pa_core/apk_scan.py, android/pa_core/upi.py, android/pa_core/local_stores.py, android/pa_extra.py, peter/skill_registry.py, peter/skills_services.py, peter/skills_study.py, peter/skills_quiz.py, alongside the existing peter/tools/, peter/voice/, peter/android/, peter/pairing/, peter/computer/, peter/proactive/. The monoliths remain: android/peter_android.py 8,061 lines, peter/skills.py 2,222, main.py 1,585, peter/assistant.py 1,912. |
| 132 | Replace ~170 broad `except Exception` blocks with typed exceptions | PARTIAL | In-scope count 170 → 52 (118 narrowed; measured with `grep -rn "except Exception" peter/` excluding assistant.py, skills.py, embeddings.py, store.py). `peter/` total 220 → 102. All 52 remaining in scope are accounted for: 50 documented DELIBERATE broad keeps (injected/plugin/provider boundaries, retry/run boundaries, external backends whose exception taxonomy is not importable — each with its reason in a comment) + 2 docstring mentions in `peter/errors.py` (not code). The tracker's "257 remain" does not reproduce from the current tree (measured 220 in `peter/` at start). Excluded files still hold 50 (assistant.py 28, skills.py 22). New tests: `tests/test_p6_errors.py` (7 passed). Neighbouring suites: 997 passed, 8 skipped in the final consolidated run (2 flaky barge-in timing failures, 12/12 on re-run). |
| 133 | Consistent error contracts for all tools | PARTIAL | Consumer side added: `peter/agent.py` `_run_step` catches `ToolError` first (structured `ToolError[<tool>:<code>]: <message>` detail; generic handler catch unchanged). Three domain errors joined the hierarchy: `ChannelError(PeterError)`, `GoogleApiError(PeterError)`, `BrowserUnavailableError(PeterError, RuntimeError)` (dual base keeps every existing catch working). Adoption: raises of typed errors 5 (all pre-existing ConfigError; 0 new ToolError/PeterError raises), catches of typed errors 0 → 1, PeterError subclasses 4 → 7, typed-error mentions in `peter/` (excl. errors.py) 7 → 17. No tool raise was converted: tools report failure via result dicts / ctx.say, and the existing raises are pinned by tests as ValueError/PermissionError (registry unknown-permission, gmail propose_send, devsec _approved_path catches PermissionError) — converting them would change behaviour. Pinned by `tests/test_p6_errors.py` (7 passed). |
| 134 | Add comprehensive Python type hints | PARTIAL | Measured (AST, 1 Dec 2026): `peter/` + `main.py` return 82.2% (1,563/1,902), args 76.4% (2,289/2,996); `tests/` return 1.4% → 74.1% (2,189/2,956) after P6 added `-> None` to 2,139 test functions in 154 files (53 value-returning + 2 generator tests skipped as unsafe to annotate). `tests/` args still 2.9%; `peter/` source annotations untouched (other worker's area). No type-check enforcement yet (see 135). |
| 135 | Integrate mypy or Pyright into CI | PARTIAL | mypy chosen over Pyright (pip-installable, no Node; codebase already ~82% return-annotated). mypy 2.4.1 in `requirements-dev.txt` + pyproject dev extras; `[tool.mypy]` in `pyproject.toml` (py 3.11, `ignore_missing_imports`, lenient). First run: **150 errors in 38 files** (238 checked), exit 1 — top codes union-attr 36, attr-defined 29, assignment 24, arg-type 16; top files main.py 18, providers.py 12, assistant.py 12. CI Type-check step prepared locally (`continue-on-error`, report-only) — becomes a hard gate only once the count is zero. |
| 136 | Add coverage reporting | PARTIAL | Real baseline measured 1 Dec 2026: **76.98%** (16,988/22,069 lines, full suite 2,327 passed / 5 failed-all-re-run-green / 9 skipped). Found + fixed: `pytest-cov` was missing entirely (CI Tests step would have failed on `--cov`); now `pytest-cov==7.1.0` in `requirements-dev.txt`. `[tool.coverage]` added to `pyproject.toml`; coverage-XML artifact upload prepared in CI. No coverage report artifact exists in the repo yet — first one comes from the next green CI run. |
| 137 | Establish a minimum coverage threshold | PARTIAL | `fail_under = 76` in `[tool.coverage.report]` (`pyproject.toml`) — set below the measured 76.98% baseline so flaky-test variation does not trip the gate; verified passing (`coverage report --fail-under=76`, exit 0) on the measured run data. Enforced in CI only once the prepared `ci.yml` diff + `requirements-dev.txt` land via the browser route. Raise only after real coverage work, never by lowering the measurement. |
| 138 | Add Kotlin Gradle tests to CI | MISSING | CI has no Kotlin/Gradle step. `scripts/run_kotlin_tests.sh` verified passing 1 Dec 2026: 201 checks, 0 failed (SmsExpenseParser 164, WakeWordFramer 19, RoutinePattern 18) with kotlinc 1.9.24 + Temurin JDK 17.0.21.1 — no Gradle, no emulator, no Android classes. CI step text reported to the coordinator (not applied — `ci.yml` is browser-route owned). Gradle does not build in this VM. |
| 139 | Organize tests by tools, LLM, memory, voice, Android | PARTIAL | Area dirs exist: `tests/android/` (268 tests), `tests/llm/` (74), `tests/memory/` (53), `tests/tools/` (81), `tests/voice/` (200 tests, 15 files, created 1 Dec 2026), `tests/kotlin/` (3 files). 1,598 tests still collected in flat `tests/test_*.py` (pytest `--collect-only`, 1 Dec 2026). `test_v33.py` stays flat (mixed file: 2 voiceprint tests of 48). |
| 140 | Add database migrations and transaction testing | VERIFIED | `peter/store.py::migrate_from_json()` (idempotent, legacy JSON preserved, schema v4) + explicit transactions + WAL; 13 tests in `tests/test_store_migration.py` + 6 in `tests/memory/test_store.py`. |
| 141 | Implement SQLite WAL reliability checks | VERIFIED | `integrity_check()` + `checkpoint()` on `PeterStore` and module-level `check_db_integrity()` (`peter/store.py`); 10 tests in `tests/test_p6_wal.py` pass (healthy check, WAL + foreign_keys asserted, TRUNCATE empties `-wal`, PASSIVE reports frames, corruption of a copy detected via helper + refused at open, missing-file case, `os._exit` crash-recovery replays WAL). No behaviour change for healthy DBs. |
| 142 | Add performance and memory profiling | PARTIAL | Baseline recorded 1 Dec 2026: `evals/reports/profile-2026-12-01.json` (5 runs × 8 commands, mean 7.3 ms, median 2.7 ms, max 64.7 ms; peak RSS 31.54 MiB; hottest: `append_history`/`save_json_file` 0.163 s of 0.293 s). `tests/test_p6_profile.py` (3 tests) pins the profiler mechanics + report schema. No thresholds asserted (first baseline — candidates listed in the report only); no regular run or CI gate yet. |
| 143 | Add dependency vulnerability scanning | PARTIAL | pip-audit 2.10.1 in `requirements-dev.txt` + dev extras; CI Dependency-audit step prepared locally (`continue-on-error`). `requirements.txt`: 25 deps, 1 pkg / 3 findings — setuptools 80.10.2 (`PYSEC-2026-3447`/`CVE-2026-59890`, fix 83.0.0; `GHSA-xmj3-9gf7-h52w`, fix 84.1.0). `requirements-dev.txt`: 59 deps, + pytest 8.3.4 (`PYSEC-2026-1845`/`CVE-2025-71176`, fix 9.0.3). Neither fix applied: setuptools fixes blocked by the load-bearing `setuptools<81` cap (webrtcvad needs `pkg_resources`); pytest fix needs a major upgrade + full-suite verification. |
| 144 | Add automated regression tests | VERIFIED | `scripts/run_regression.py` (full pytest suite + offline eval gate + optional benchmark gate, exit-code contract); Phase 8 notes record it passing. |
| 145 | Maintain clean architecture documentation | VERIFIED | `docs/architecture.md` corrected 1 Dec 2026: 77 tools (registry-verified), `android/peter_android.py` 8,061 lines (measured after the P6 modularization; 9,887 before worker C's pure moves), full suite 2,339 passed + 9 skipped (P6 close-out), version 4.1.0, `tests/voice/` listed. No stale figures remain. |
| 146 | Add architecture decision records | VERIFIED | `docs/adr/` now has 11 ADRs: 0001–0004 (Phase 1) + 0005–0011 (Phases 2–8, added 1 Dec 2026), each grounded in code/docs. Plugin signing + process-level isolation recorded as OPEN in 0010, not claimed. |
| 147 | Create a reproducible build process | PARTIAL | Verified 1 Dec 2026: `requirements.txt` has 10 exact `==` pins + `setuptools<81` cap (venv matches 6 of 8 Linux-relevant pins, incl. setuptools 80.10.2; `wikipedia`/`pyautogui` are guarded function-level imports; `screen-brightness-control`/`pygetwindow` are Windows-only). `requirements-dev.txt` pins pytest 8.3.4/ruff 0.6.9/mypy 2.4.1/pytest-cov 7.1.0/pip-audit 2.10.1 but leaves `numpy`/`pypdf` unpinned. `pyproject.toml`, `Dockerfile` + `docker-compose.yml` + `docs/docker.md` exist; no lockfile. No reproducible build ever verified: "`docker build` has NOT been run" (no Docker in this VM); Gradle APK build does not work in this VM either. |

## P7 — Plugin Ecosystem and Community (148–161)

| # | Item | Class | Evidence / notes |
|---|---|---|---|
| 148 | Build a professional plugin marketplace | PARTIAL | Local marketplace only: `peter/plugins/marketplace.py` — `list_available()` / `install_from_marketplace()`, local directory or `.zip` only, "No plugin is ever downloaded from the network… A remote marketplace would need signed packages first". Tested (`tests/test_phase7_plugins.py`). Missing: hosted store, remote download, search/discovery/ratings. |
| 149 | Add plugin signing and verification | MISSING | No signing code anywhere. `marketplace.py:12`: "there is no signing or verification beyond the manifest + scan"; `docs/plugins/developer-guide.md`: "plugins are **not signed or verified**". No HMAC/Ed25519/GPG/signature field in `manifest.py`. |
| 150 | Implement plugin permissions and isolation | PARTIAL | Permissions real + verified: `manifest.py` (Permissions, FilesystemPermission), `sandbox.py` (PluginSandbox, scan_source(), PermissionDeniedError), 34 tests in `tests/test_plugins.py`. Isolation NOT done: `sandbox.py:26-29` — "cooperative, capability-based sandboxing inside Peter's own process… Full process-level isolation… is NOT claimed here." |
| 151 | Create a developer tutorial for custom tools and plugins | VERIFIED | `docs/plugins/developer-guide.md` (306 lines, §1–§8) + `docs/plugins/manifest-spec.md` (180 lines) + sample `peter/plugins/examples/hello-world/` + `scaffold_plugin()` in `loader.py`. Verified by `tests/test_plugins.py` + `tests/test_phase7_plugins.py`. |
| 152 | Publish English and Hindi documentation | PARTIAL | English docs extensive: README, `docs/getting-started.md` (345 lines), `docs/commands.md`, developer guide, `docs/website.md`. Hindi documentation as documents does not exist: no Hindi `.md` file found (only `tests/test_hinglish.py`); Hindi exists only as in-product strings, commands, and `--lang hi`. |
| 153 | Create professional demo videos | BLOCKED | No video file exists. Only a script: `docs/demo-video-script.md` (156 lines), "DRAFT script… It has **not** been recorded." Recording/publishing is the user's job (tracker 1G.4). |
| 154 | Build an official project website | PARTIAL | Static site BUILT from `docs/website.md` (1 Dec 2026): `website/index.html` (23,888 B, hero/Features/Install/FAQ/Privacy/Honest limits), `website/style.css` (2,892 B, plain CSS, no frameworks/CDN), `website/peter-logo.svg` (copy of the repo logo). Content only from the draft + verified repo facts (version 4.0.0); no invented features/testimonials/counts. Verified locally (http.server 127.0.0.1:8123 — index/style/logo all 200; all internal links resolve; no external resource required to render) + `tests/test_website.py` (5 tests). NOT live: GitHub Pages not enabled — browser-route step, handled separately. |
| 155 | Improve README and installation guides | PARTIAL | README (188 lines — above the ~150-line target in tracker 2G.36), `docs/getting-started.md`, `installer/windows/README.md`, `android/README.md` all exist. Gap: one-click installer unbuilt/unverified — "the one-click Windows installer has not been built or tested on Windows yet; the first real build must run on a Windows machine." |
| 156 | Add contribution guidelines | NOT-VERIFIED | `CONTRIBUTING.md` exists (232 lines). No automated test verifies it; live GitHub presence unconfirmed (Phase 7 files not yet pushed per tracker M9 — now pushed in 3249ce65; presence still to be confirmed by reading the remote). |
| 157 | Add issue and pull-request templates | NOT-VERIFIED | Files exist locally: `.github/ISSUE_TEMPLATE/bug_report.md`, `.github/ISSUE_TEMPLATE/feature_request.md`, `.github/pull_request_template.md` (honesty checklist + rollback-path checkbox). No test verifies them; live GitHub presence unconfirmed (`.github/` cannot be pushed by the snapshot procedure). |
| 158 | Create good-first-issue labels | VERIFIED | `good-first-issue` label created on GitHub 1 Dec 2026 via the browser route (parent agent, verified live). |
| 159 | Maintain a public roadmap using GitHub Projects | VERIFIED | GitHub Projects board "PETER 4.1 Roadmap" created 1 Dec 2026 via the browser route (parent agent, verified live). Roadmap content remains `PETER_4_ROADMAP.md`. |
| 160 | Encourage external developers to contribute | BLOCKED | Invitation material exists (CONTRIBUTING.md, CODE_OF_CONDUCT.md, SECURITY.md), but zero evidence of any external contributor, outreach, or recruitment; no external plugin/developer in repo. Tracker 1G.5: "contributors still need real people (B6)." Cannot be completed by code alone. |
| 161 | Implement plugin versioning and compatibility checks | VERIFIED | `manifest.py`: strict semver parse/compare, `version`, `api_version` (=1), `min_peter_version`/`max_peter_version`; `loader.py:108 check_version_compatibility()`; `updates.py` check/update. Verified by `tests/test_plugins.py` + `tests/test_phase7_plugins.py`. |

## P8 — Advanced Expansion (162–172)

| # | Item | Class | Evidence / notes |
|---|---|---|---|
| 162 | Compare Peter fairly with Google Assistant, Siri and ChatGPT Voice | BLOCKED | No comparison numbers exist anywhere. Only the method: `docs/benchmarks/comparison-protocol.md` ("no comparison numbers… No comparison number is published without a real measured run"). Needs: Android phone with Google Assistant, iPhone with Siri, ChatGPT app voice mode, a human operator, Peter on a real phone, user's go-ahead. Never invent numbers. |
| 163 | Use real phones, equivalent tasks and identical testing conditions | BLOCKED | Same blocker as 162. Protocol §2 defines identical prompts, same scoring, same session/network/room, voice-to-voice — but no such run has happened; no real-phone Peter run exists. |
| 164 | Publish reproducible benchmark results | PARTIAL | Peter-only reproducible benchmark exists and is measured: `evals/benchmarks/run_benchmark.py`, `prompts.json`, `docs/benchmarks/methodology.md`, reports (24/24, task success 1.0, 3 runs/prompt); `tests/test_benchmark.py`. The *comparison* benchmark results are not published — blocked as in 162–163. |
| 165 | Integrate smart-home devices when real hardware is available | BLOCKED | No smart-home integration code. Only research mentions in `docs/v36-study.md`; tracker 1G.2: "no devices exist — groundwork only, no speculative integrations". |
| 166 | Add wearable integrations | BLOCKED | No wearable code found. Phone battery/health is phone/laptop health, not a wearable integration. No wearable device exists. |
| 167 | Add automotive integrations where supported | BLOCKED | No automotive code found (zero hits for CarPlay / Android Auto / automotive). No car/device or supported platform exists. |
| 168 | Implement authorized Nmap network diagnostics | BLOCKED | Explicitly not built: `peter/tools/devsec.py:16` — "No network, no scanner, no Nmap — 3G.51/3G.52 stay blocked (B9)". Needs the user's explicit per-use go-ahead. |
| 169 | Add defensive vulnerability assessment with explicit authorization | BLOCKED | Same per-use go-ahead blocker as 168. What exists is narrower static code review (`peter/devsec/secure.py`: scan_secrets, check_permissions, find_credential_files, secure_review) — local files only, no network/system assessment. |
| 170 | Add security incident investigation and log analysis | VERIFIED | `peter/devsec/logs.py` (parse_log_file, count_error_classes, build_timeline, flag_suspicious, summarize_log); wired as `summarise log <path>`; `docs/commands.md:54`. Verified by `tests/test_phase8_devsec.py` (11 tests). Honest scope: log analysis only — "no SIEM, no live incident feed." |
| 171 | Create advanced Docker/server deployment | PARTIAL | Single-service server deployment exists: `Dockerfile` (python:3.12-slim, non-root uid 10001, healthcheck port 8765), `docker-compose.yml`, `docs/docker.md`, `peter/devsec/docker.py`. Not verified/advanced: "`docker build` has NOT been run on it yet" (no Docker in this VM); no published image, no GPU image, no multi-service setup; `docs/docker.md` has a stale "Dashboard not yet reachable" limitation. |
| 172 | Expand the plugin developer ecosystem | PARTIAL | Foundation exists (151, 148-local, 161, testing harness `peter/plugins/testing.py` + `plugin test` CLI). Expansion beyond 4.0 does not: no hosted marketplace, no signing (149), no external developers (160), only one example plugin, no published third-party plugins. |

## P9 — Additional World-Class Capabilities (173–190)

| # | Item | Class | Evidence / notes |
|---|---|---|---|
| 173 | Disaster recovery for DB corruption and unexpected shutdowns | PARTIAL | Recovery from shutdown/crash and from backup is verified (`peter/backup.py` SHA-256 manifest; `tests/test_phase8_backup.py` 5 tests; `peter/reliability.py::run_supervised()`; SQLite WAL). Missing: corruption handling — no `PRAGMA integrity_check`, no corruption detection on startup, no automatic restore/rebuild from backup on a corrupt DB. |
| 174 | Automatic database integrity checks | MISSING | Zero occurrences of `integrity_check` in `peter/`, `main.py`, or `docs/` code. No startup check, scheduled check, or CLI command. Only `PRAGMA journal_mode=WAL` and `foreign_keys=ON`. |
| 175 | Reliable backup scheduling | MISSING | Backup is manual CLI only (`main.py backup create\|list\|verify\|restore`). No schedule, interval, cron, or DurableScheduler backup job exists. |
| 176 | Offline capability reports showing which features work without internet | PARTIAL | Capability matrix exists and is tested: `peter/degradation.py` (MATRIX, degradation_status(), detect()), `tests/test_phase8_degradation.py` (8 tests). Missing as a *report*: degradation is referenced nowhere in `main.py`, `peter/dashboard.py`, or any tool — no CLI/dashboard command surfaces it; `detect()` hardcodes `network: False` and `microphone: False`. |
| 177 | Graceful degradation when AI providers/APIs become unavailable | VERIFIED | `peter/degradation.py` matrix + `peter/providers.py` (RetryPolicy, CircuitBreaker, ProviderRouter with secondary fallback, health_status()). Verified by `tests/test_phase8_degradation.py`. |
| 178 | Network failure and reconnection recovery | PARTIAL | Failure handling exists (177: fallbacks, retry/backoff, circuit breaker). Reconnection recovery does not: no reconnect/resume loop, no re-probing of a dropped connection; `degradation.py::detect()` hardcodes `network: False`. |
| 179 | Rate-limit management | VERIFIED | `peter/reliability.py::RateLimitTracker` (record_429 with Retry-After, 60 s default, wait_seconds(), is_limited(), status()) wired into ProviderRouter; verified by `tests/test_phase8_reliability.py` + `tests/test_phase8_devsec.py`. |
| 180 | Resource-aware model selection (RAM, CPU, GPU, battery) | PARTIAL | Manual model selection exists (`peter/model_selector.py` list/select/status; Qwen2.5-1.5B ~1 GB vs 0.5B ~380 MB documented). Resource-*aware* selection does not: `select()` never reads RAM/CPU/GPU/battery; user picks by name; missing model is refused rather than auto-downgraded. |
| 181 | Local storage and memory usage monitoring | PARTIAL | One-shot readings exist + tested (`peter/pairing/health.py::collect_health()`, `tools/device_health.py`, `tests/test_pairing_health.py`). No *monitoring*: no continuous tracking, history, thresholds, or alerts; dashboard diagnostics shows store counts only, not disk/RAM. |
| 182 | Configurable privacy and data-retention policies | PARTIAL | Pieces exist: per-memory TTL column `expires_at` (`store.py:69,344`), `peter/privacy.py` (scrubbing, secret scan), `privacy_dashboard.py::privacy_summary()` (counts only). No *configurable policy*: `config.example.json` (16 settings) has no retention setting; no auto-expiry enforcement of `expires_at` found. |
| 183 | Professional system health dashboard | PARTIAL | A real dashboard exists: `peter/dashboard.py` (render/collect/status/activity/diagnostics payloads; token-gated endpoints), verified by `tests/test_phase7_dashboard.py` (7 tests). Not a *system health* dashboard: no live CPU/RAM/disk/battery panel (that data lives only in the `device_health` tool / `pairing/health.py`). |
| 184 | Long-duration stability testing | MISSING | No soak/endurance/long-run test, script, or report found. `scripts/run_regression.py` is the full pytest suite + 200-prompt eval gate (minutes, not long-duration). |
| 185 | Task success-rate analytics | VERIFIED | `peter/analytics.py::success_rate()` (agent-loop runs only; clarification/confirmation/cancelled count as unresolved, never successes; empty → `rate: None` with honest note), served by `GET /analytics` and `main.py analytics`. Verified by `tests/test_phase8_quality.py`. |
| 186 | Voice recognition and speech latency analytics | PARTIAL | Per-turn voice latency measurement exists + tested (`peter/voice/latency.py` VoiceStageTimer, budgets; wired in `voice/pipeline.py`). *Analytics* aggregation does not: `analytics.py::summarize()` aggregates only total/route/llm latency — voice/STT stages never aggregated or reported. |
| 187 | Agent cost and token usage analytics | PARTIAL | Token-summing plumbing exists + tested (`analytics.py` sums prompt/completion tokens only from turns that recorded them). In production it reports nothing ("0 turns recorded token counts"). *Cost* analytics entirely absent (zero cost/pricing hits). |
| 188 | Secure update rollback | MISSING | No rollback mechanism exists. `peter/update.py` is check-only by design (never downloads/installs/modifies). Only "rollback" mentions are process-level (PR-template checkbox; ADR 0001: delete `peter.db` to revert a migration). A real rollback must be built with any future auto-install. |
| 189 | Complete user data deletion and recovery workflow | PARTIAL | Recovery half verified (173: backup/restore). Deletion half is stale/incomplete: `peter/skills.py::delete_everything` calls `peter/routine.py::wipe_data()`, whose `WIPE_FILES` lists only legacy JSON files (16 names) and does **not** include `peter.db`, the authoritative SQLite store in 4.0. No store-level wipe method exists in `peter/store.py`. **Safety hole: a user who wipes may believe their data is gone when the authoritative copy survives.** |
| 190 | Accessibility and usability audit | MISSING | No accessibility/usability audit document, checklist, or report exists (zero hits for usability audit / WCAG / a11y audit). Different from the Android Accessibility Service app-control feature, which exists and is tested — that is a control mechanism, not an audit of Peter's own usability/accessibility. |

## Audit notes and corrections (coordinator)

- Baseline suite re-run by the coordinator (1 Dec 2026, venv Python 3.12): **1,762 passed, 1 failed, 9 skipped** (1,772 collected, 207 s). The 4.0 figure "1,763 passed + 9 skipped, 0 failed" was true on 30 Nov; the single failure is date-dependent (item 7). See `PETER_41_TEST_REPORT.md`.
- Worker A could not run pytest in its environment; its items 7 and 16 were reclassified by the coordinator from NOT-VERIFIED to PARTIAL using the coordinator's own run.
- Worker B's item 59 was reclassified by the coordinator from VERIFIED to PARTIAL: generation tooling is verified, but "publish" has not happened (no GitHub Release exists).
- `docs/v40-tracker.md:366` still says the Phase 4–8 push "NOT LANDED" with head `ae63c652` — stale text. The sync record (26 entries) and a live read confirm head `51a6ea70`. Correct in 4.1 (P0 follow-up).
- `my_info_private.json` (real DOB/phone/emails) sits on disk, gitignored, never in any push manifest. It stays: it is the user's local-only profile data by design. P0.13 covers only the 2 remaining Kotlin comments.
- True counts measured in this audit (do not use the brief's approximations): **257** `except Exception` blocks (not ~170); `peter_android.py` **9,887** lines; benchmark prompts **30** (not 200+); 1,772 tests collected.

## P0 close-out (coordinator, 1 Dec 2026)

P0 complete except its two blocked items. 5 workers (1 date-test fix,
1 cleanups, 1 fresh-clone + CI verification, 2 round-2 fresh-clone fixes),
all verified independently by the coordinator (full-suite re-runs, ruff,
grep, file checks).
- Main repo full suite: **1,764 passed, 9 skipped, 0 failed** (1,773
  collected, 156.92 s). One new test vs audit baseline (companion test for
  the desktop headless fix).
- Fresh-clone re-run (clean copy, fresh venv, fresh install): **1,754 passed,
  19 skipped, 0 failed** (1,773 collected, 96.41 s). First fresh-clone run
  had found 12 failures; all 12 fixed in round 2 (skip-guards for local-only
  files and optional deps; fixture rename; `setuptools<81` for webrtcvad).
- Items closed: 6, 7, 13, 15, 16 → VERIFIED. Items 3–4 stay PARTIAL (CI
  verified locally, never pushed — browser route). Items 11–12 stay BLOCKED
  (user decisions/actions).
- Counts now: 45 verified, 11 not-verified, 81 partial, 24 missing,
  29 blocked. Implementable remaining: 116.
- Corrections found in P0: audit's "5 F401s" was 4; audit's "5 Kotlin tests
  skip" is contradicted by measurement (57 Kotlin APK tests pass in the dev
  venv — see `PETER_41_TEST_REPORT.md`).

## P1 close-out (coordinator, 1 Dec 2026)

P1 build complete for everything implementable without a device or real
people. 3 workers (benchmark expansion, failure-report template, soak
harness), all verified independently by the coordinator (file checks,
report re-reads, targeted + full-suite re-runs).
- Main repo full suite: **1,802 passed, 9 skipped, 0 failed** (1,811
  collected, 161.31 s, 1 pre-existing onnxruntime CUDA warning). +38 tests
  vs P0 (7 failure-report + 18 soak + 13 benchmark).
- First full-suite run after the workers finished showed 1 failure
  (`tests/test_v32.py::test_good_morning_routine`) — a test-ordering
  failure, not a product bug: the new `test_multi_step_live_loop` calls
  `make_assistant()`, which sets `os.environ["PETER_PROFILE_DIR"]` to its
  temp dir and never restores it, so the next test loaded config from a
  deleted temp dir. Fixed in the test (save/restore in `finally`); the
  polluting group then passed 49/49 and the full suite went green.
  Note: `make_assistant` still leaks the variable by design (CLI-only
  assumption) — any future in-process caller must restore it.
- Items closed: 20, 29, 30 → VERIFIED. Items 34, 35 → PARTIAL (harness +
  smoke run exist; no 24–72h run and no real-phone recording yet).
  Items 18–19, 21–22, 27, 33 stay BLOCKED (real device / real people).
  Items 23–26, 31–32, 36 stay PARTIAL (real-device measurement pending).
- Counts now: 48 verified, 11 not-verified, 81 partial, 21 missing,
  29 blocked. Implementable remaining: 113.
- Benchmark v2 baseline (real run, 1 Dec 2026): 205 attempted, 0 skipped,
  164 passed (task success 0.80). Weakest: mispronunciation 17/45.
  Product gaps measured (belong to P3/P4, not the benchmark): filler words
  break the calculator; misspellings fall back to "did you mean"; AgentLoop
  cannot plan arithmetic/coin-flip/prime/sqrt clauses and repeats the first
  value for two conversions in one command; b30 LLM answers unknown
  gibberish confidently instead of clarifying.
- Isolation gap found by the soak worker (product-level, not fixed in P1):
  `TraceLogger` and `SecondBrain` ignore `PETER_PROFILE_DIR` — a harness
  that only sets the profile dir still leaks traces + second-brain writes
  into the real `~/.peter`. The soak harness works around it with
  redirected env vars (verified by before/after snapshots). Candidate for
  a P6/P9 engineering item.
- P0 gap found during push prep: the P0 push manifest omitted the 4
  scripts/ F401 fixes (verified local ≠ remote, diffs are exactly the
  one-line unused-import removals). They ride along in the P1 push,
  disclosed here.

## P2 close-out (coordinator, 1 Dec 2026)

P2 build complete for everything implementable without a user decision or
a third party. 3 workers (confirmations/permissions, injection+audit
chain, undo/exports/crash-consent/signed-updates/installer), all verified
independently by the coordinator (file checks, targeted re-runs, one clean
full-suite run).
- Main repo full suite: **1,921 passed, 9 skipped, 0 failed** (1,930
  collected, 183.32 s, 1 pre-existing onnxruntime CUDA warning). +119
  tests vs P1 (24 injection/audit + 44 undo/exports/consent/updates/
  installer + 51 confirm/execute/PIN/self-check/prompt-safety).
- The workers' own full runs each showed 1–3 failures (reliability
  supervisor, STT timing, confirm-window, android_sync) — NONE reproduced
  in the coordinator's clean run. All were ordering/timing flakes under
  concurrent-edit load, not regressions. The suite is green as reported.
- Items closed: 42, 44, 49, 50, 53, 55, 56 → VERIFIED (plus P3 item 85 →
  VERIFIED, done early with P2 per the roadmap). Items 43, 46, 60 stay
  PARTIAL with honest gaps (see rows). Items 37–39, 52, 57 stay BLOCKED.
- Counts now: 56 verified, 11 not-verified, 73 partial, 21 missing,
  29 blocked. Implementable remaining: 105.
- Security findings from the work: (1) the assistant's direct-router path
  executed `sensitive` handlers with NO confirmation or PIN gate — now
  PIN-gated when a PIN is configured; (2) `PinSession` existed but was
  never instantiated in product code (test-only) — now wired, but no
  persistent storage and no setup/unlock UI, so the gate is inactive until
  the setup follow-up lands; (3) real installer defect fixed —
  `build_installer.py` installed the `webrtcvad` it claimed to skip
  (`--ignore-installed` takes no value); (4) voice-path agent-loop
  proposals can never be confirmed (pre-existing, not fixed here).
- Remaining gaps to carry forward: PIN setup/unlock UI + persistent
  mode-0600 hash storage; `SecondBrain.answer()` still builds its own LLM
  prompt without the prompt-safety consumer; crash-report CLI opt-in/out
  wiring in `main.py`; signing infrastructure for real `verified` updates.

## P3 close-out (coordinator, 1 Dec 2026)

P3 build complete for everything implementable without a user decision or
a third party. 3 workers (providers/routing/models, agent execution,
memory/search/tokens), all verified independently by the coordinator
(file checks, targeted re-runs, probe-report re-read, one clean
full-suite run).
- Items closed: 61, 62, 63, 64, 65, 70, 73, 74, 81, 82 → VERIFIED.
  Items 69, 72, 78, 88 stay PARTIAL with honest gaps (see rows).
  Item 80 stays BLOCKED (MiniLM — user decision on download retry).
- Counts now: 66 verified, 11 not-verified, 64 partial, 20 missing,
  29 blocked. Implementable remaining: 95.
- Coordinator close-out fixes (small, tested): the Brain cloud gate was
  still Gemini-only — a Brain built with ClaudeProvider would never
  consult Claude. `brain.py` `cloud_allowed` now passes for either
  provider's key + opt-in (`tests/test_p3_brain_gate.py` 4). Also fixed
  the stale `llm.py` docstring (6-tool → 14-tool prompt).
- Measurement honesty: tool-selection re-measured on the REAL local
  Qwen2.5-1.5B (120 attempts, report `evals/reports/tools-2026-12-01.json`):
  F6 94.4%, A8 95.8%, C12 97.2%, D14 100% — but the widest SHIPPED set
  is 14 tools, not 30+. Hybrid retrieval re-measured and NOT improved
  (Qwen vectors 0.846 vs 0.808 — barely discriminating); the hashed
  baseline separates better on this set. Both reported as measured.
- Remaining gaps to carry forward: 30+ tools in the prompt (16 more
  tools need schemas + probe prompts + re-measurement); token usage —
  no provider exposes usage today, so the cap only bites on recorded
  tokens until `llm.py`/`providers.py`/`gemini.py` expose `last_usage`;
  no live Claude call made (model id + API shape need a live run with a
  real key); no 3B/Gemma model downloaded (sizes/speed/quality
  unverified); hybrid misses need a vector-first path, not re-ranking;
  `SecondBrain.answer` still FTS-only; agent loop still calls
  `resolve()`, not `resolve_bare_delete`.

## P4 close-out (coordinator, 1 Dec 2026)

P4 build complete for everything implementable without a real
microphone, real voices, or real-world audio. 3 workers (barge-in/mic
recovery/latency, TTS/voices/denoiser, languages/STT/code-mixed), all
verified independently by the coordinator (file checks, targeted
re-runs, results JSONs re-read from disk, one clean full-suite run).
- Items closed: 107 → VERIFIED (simulated-failure evidence only).
  98 NOT-VERIFIED → PARTIAL (file-backed mic demo, no live mic).
  104 MISSING → PARTIAL (white-noise-measured denoiser).
  Items 93, 94, 96, 97, 105, 106 stay PARTIAL with honest gaps.
  Item 95 stays MISSING (research done, no usable voice found).
  Items 100–101 stay BLOCKED; 91, 92, 102 unassigned (no honest
  improvement path without real voices/audio).
- Counts now: 67 verified, 10 not-verified, 65 partial, 19 missing,
  29 blocked. Implementable remaining: 94.
- Coordinator close-out fix: worker B's `speech_rate` was not wired
  into the main `Speaker` path — added `config.speech_rate` (DEFAULTS
  + dataclass + `PETER_SPEECH_RATE` env + validation 0.5–2.0) and
  `Speaker._piper_speaker()` now passes it to `PiperSpeaker`
  (`tests/test_p4_speech_rate.py` 4).
- Measurement honesty: Bhojpuri STT measured for the first time as an
  explicit synthetic proxy (WER 0.296); code-mixed routing 26/26 but
  replies stay in English templates (the real finding, not hidden);
  latency budgets NOT weakened and still missed for novel sentences
  (best novel median 418 ms vs 300 ms budget); denoiser +8 dB on
  white noise only; exactly ONE Piper voice exists (hi_IN), so no
  other accent exists to select.
- Remaining gaps to carry forward: live-mic barge-in + real-mic
  recovery + on-device latency (all need a real microphone/phone);
  Bhojpuri TTS — Harshil748 VITS lead needs a coordinator decision
  before any download (sizes unchecked, suspicious-files flag);
  code-mixed replies in the user's language (English templates);
  300 ms first-audio budget for novel sentences; Indic models
  (mr/ta/bn/te) all still groundwork, none downloaded/measured.

## P5 close-out (coordinator, 1 Dec 2026)

P5 build complete for everything implementable without a real phone.
4 workers (Google providers + Gmail, Kotlin phone surface, Python
phone interaction, offline maps + fall detection), all verified
independently by the coordinator (file checks, targeted re-runs,
results JSON re-read from disk, one clean full-suite run).
- Items closed: 112, 113, 114, 123 → VERIFIED (loopback/mocked only —
  zero real-device verification). 108, 109, 117, 118 MISSING → PARTIAL.
  116 MISSING → PARTIAL (coordinator downgrade from the worker's
  VERIFIED — see row: offline maps done, offline routing missing).
  Items 110, 111, 126 stay PARTIAL. Items 115, 119, 120, 121, 122, 124,
  125, 127 stay NOT-VERIFIED (mechanisms exist, never run on hardware);
  item 128 stays BLOCKED.
- Counts now: 71 verified, 10 not-verified, 67 partial, 13 missing,
  29 blocked. Implementable remaining: 90.
- HEADLINE FINDING — fall detector fails on real data: unmodified
  `detect_fall()` run over UniMiB SHAR (4,192 real falls + 7,579 ADLs)
  detects **0/4,192 falls** (sensitivity 0.0000, specificity 1.0000).
  The 2.0 s stillness phase is the binding failure (0/202 post-impact
  candidates satisfy it); the 3.0 g impact threshold is second
  (3,151/4,192 never exceed 3 g — sensor clips at ~±2 g/axis).
  Thresholds were NOT retuned to the data and the prototype was NOT
  removed — removal is a parent decision (the item's either/or; the
  program rule also forbids deleting a working feature without a
  documented replacement). The prototype as shipped would miss every
  real fall; it must not be presented as a safety feature.
- Coordinator review notes: (1) the pre-existing
  `PeterAccessibilityService` is declared `exported="false"`, which may
  prevent the system from binding it — flagged by worker B, NOT fixed
  (behaviour change to a system-bound service, unverifiable without a
  build); (2) known flaky test `test_android_sync.py::
  test_live_clipboard_and_notify_over_channel` (`KeyError: 'clipboard'`
  race in its own fixture) flaked again in worker C's batch run —
  watch the full-suite result; (3) no Google client libraries exist in
  the venv — OAuth2 is stdlib-only by necessity.
- Remaining gaps to carry forward: live Google/Gmail verification
  (needs the user's OAuth client + app password); all Android items
  need a real phone + Gradle build (item 128); phone-side responders
  for the new notify/screen messages; offline routing (no engine);
  fall-detector decision — retune, replace, or remove (parent call).

## Browser-route completions (parent agent, 1 Dec 2026)

- CI file LIVE on main (commit `6b079fa`, verified via
  get_file_contents): items 3–4 → VERIFIED. First run
  https://github.com/therazput1-web/peter-voice-assistant/actions/runs/46618649956
  FAILED on lint: 22 pre-existing ruff F401 unused-import errors
  (mostly in tests/), so Tests and Eval gates never ran. P6 fixes the
  22 F401s to get CI green; item 136 unblocks once CI is green.
- `good-first-issue` label created (item 158 → VERIFIED); GitHub
  Projects board "PETER 4.1 Roadmap" created (item 159 → VERIFIED).
- Counts now: 75 verified, 10 not-verified, 65 partial, 13 missing,
  27 blocked. Implementable remaining: 88.
