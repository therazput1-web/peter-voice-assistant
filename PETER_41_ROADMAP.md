# PETER 4.1 Roadmap — Ultimate Master Development Roadmap

Version 4.1.0 (audit baseline: 1 Dec 2026). Progress: P0 complete (remote head
`473683bd`), P1 complete and pushed (remote head `6201ec53`; 1,802 tests passing,
9 skipped, 0 failed; 77 tools), P2 complete and pushed (remote head
`75faaddf`; 1,921 tests passing, 9 skipped, 0 failed), P3 complete and pushed
(remote head `89e5b1f6`; 2,050 tests passing, 9 skipped, 0 failed), P4 complete
and pushed (remote head `8a81f496`; 2,150 tests passing, 9 skipped, 0 failed),
P5 complete and pushed (remote head `48a5b178`; 2,308 tests passing, 9 skipped,
0 failed), P6 complete and pushed (remote head `df5964ff`; 2,339 tests passing, 9 skipped,
0 failed), P7 complete and pushed (remote head `775b4108`; 2,370 tests passing, 9 skipped,
0 failed), P8 complete and pushed (remote head `7fa11342`; 2,394 tests passing, 9 skipped,
1 failed — the known live-network flake, passes standalone), P9 complete and pushed (remote head
`cf94a8fa`; 2,476 tests passing, 9 skipped, 0 failed). CI live on main (`6b079fa`, browser route); first CI run failed on
lint — P6 fixed the lint errors locally (ruff clean) plus a missing pytest-cov
break; the updated `ci.yml` + `requirements-dev.txt` still need the browser-route
push for the next CI run. History rewrite (item 11) verified in the local clone
only (HEAD `f130174`, zero personal strings) — rebase onto the final head after
P9, then force-push last with the user's auth approval. Audit: `PETER_41_AUDIT.md`. Tracker:
`docs/v41-tracker.md` (190 items). Test report: `PETER_41_TEST_REPORT.md`.
Changelog: `PETER_41_CHANGELOG.md`.
`docs/v41-tracker.md` (190 items). Test report: `PETER_41_TEST_REPORT.md`.
Changelog: `PETER_41_CHANGELOG.md`.

Priority order (per the brief): P0 → P1 → P2 → P3 → P4 → P5 → P6 → P7 → P8 → P9.
Implement in order; report after each phase; full suite green before any push.

## P0 — Critical Foundation (17 items: 16 verified, 1 not-verified — P0 COMPLETE except item 12, 1 Dec 2026)

**Status (1 Dec 2026; corrected 1 Dec 2026, PETER 5.0 Phase 1; corrected 2 Dec 2026, PETER 5.0 Phase 7):** P0 complete except item 12 — 16 items VERIFIED, item 12 NOT-VERIFIED (credential rotation is unverified, owner = user; the 1 Dec triage found no live credentials in the repo but cannot prove nothing was exposed or rotated — audit §4.13; see `docs/v41-tracker.md` row 12). Items 3–4 went live on GitHub main via the browser route (commit `6b079fa`); item 11's history rewrite + force-push is done (HEAD `7bb3eee`, zero personal strings). The earlier "13 verified, 2 partial, 2 blocked" count and the "P0 done except items 3–4 and 11–12" wording were true at P0 close-out time and are superseded — see `docs/v41-tracker.md` rows 1–17 and the P0 close-out correction. Main suite green (1,764 passed, 9 skipped, 0 failed); fresh-clone re-run green (1,754 passed, 19 skipped, 0 failed). See `docs/v41-tracker.md` P0 close-out and `PETER_41_TEST_REPORT.md`.

Build now:
- Fix the date-dependent `test_expenses_store_parity` (item 7) — make the test
  date-relative; re-run the full suite green.
- Remove the 2 remaining Kotlin Alex comments (item 13).
- Correct stale `docs/v40-tracker.md:366` ("NOT LANDED" — the push landed).
- Clean up: remove stale `build/lib/peter/` copy; fix the 5 ruff F401s in `scripts/`
  (item 15).
- Fresh-clone installation test (item 6): copy the tree to a clean directory,
  install from `requirements.txt` + `requirements-dev.txt`, run the suite.
- CI file (items 3–4): verify `.github/workflows/ci.yml` contents locally; it is
  complete (ruff + pytest + coverage + eval gates) and can only reach GitHub via
  the browser route — flag for the user, do not claim CI is running until it is.

Blocked (flag, do not fake): git history rewrite (11 — needs the user's decision:
filter-repo vs clean repo); credential rotation (12 — user action in provider consoles).

## P1 — Real-World Testing and Proof (19 items: 4 verified, 9 partial, 0 missing, 6 blocked — P1 BUILD COMPLETE 1 Dec 2026; full suite 1,802 passed, 9 skipped, 0 failed)

Build now (no device needed):
- Expand the benchmark from 30 to 200+ prompts (item 29), adding noisy-speech,
  mispronunciation, Hinglish slang, and multi-step categories (item 30).
  DONE — 205 prompts, baseline 164/205 (0.80), mispronunciation weakest (17/45).
- Android failure-report template (item 20): structure + the beta failure tracker
  as its input; record zero real-device failures honestly until item 19 happens.
  DONE — template + renderer + CLI + rendered honest-zero report.
- Long-duration test harness (item 34): a soak script with memory/CPU/crash/battery
  sampling (item 35) that can run 24–72 h when a device is available; run a short
  smoke soak in the VM to prove the harness works. DONE — harness + 120 s smoke
  run (12 turns, 0 crashes); no real 24–72h run yet.

Blocked (flag, do not fake): Gradle build (18), APK on a real device (19),
wake-word retrain (21–22), beta testers (27), multi-device testing (33) — all need
real hardware and real people. Wake-word FAR/TPR (24) and phone latency (25–26)
cannot improve without real-voice data.

## P2 — Security, Privacy and Production Release (24 items: 14 verified, 5 partial, 5 blocked — P2 BUILD COMPLETE 1 Dec 2026; full suite 1,921 passed, 9 skipped, 0 failed)

Build now:
- Wire injection defence into Gmail/SMS/browser/computer paths (item 46 — code
  exists, only one caller uses it). DONE — source flags + prompt consumer;
  `SecondBrain.answer()` still unwired (item 46 stays PARTIAL).
- Add a wall-clock validity window to confirmations (item 44). DONE — 300 s window.
- Add the missing `execute` permission or document why write/sensitive covers it
  (item 42); wire a PIN challenge into the assistant/agent path before sensitive
  tools (item 43) and add financial/messaging self-checks (item 85, with P3).
  DONE — `execute` added + enforced; PIN wired (item 43 stays PARTIAL: no
  persistent storage/setup UI, gate inactive until then); self-checks done (85 VERIFIED).
- Tamper-evident audit log (item 49): hash-chain or HMAC over audit rows. DONE.
- General undo (item 50): extend beyond expenses, where safe. DONE.
- Encrypted exports (item 53) and a consent flag for local crash reporting (item 55).
  DONE.
- Signed-release verification in the update checker (item 56) — verify checksums
  against signatures once signing exists; until then, document the gap honestly.
  DONE — verification path added, never reports `verified` (no signing infra).
- Windows installer (item 60): the sources exist; a real build needs a Windows
  machine — verify by reading, do not claim a tested installer. DONE — real
  `--ignore-installed webrtcvad` defect found and fixed by reading; still never
  built on Windows (item 60 stays PARTIAL).

Blocked: encrypted memory + keys + key-loss policy (37–39 — user-held key decision);
independent audit (52 — third party); signed APK releases (57 — signing decision +
browser route).

## P3 — Advanced AI Brain (30 items: 25 verified, 4 partial, 0 missing, 1 blocked — P3 BUILD COMPLETE 1 Dec 2026; full suite 2,050 passed, 9 skipped, 0 failed)

Build now:
- Claude provider (item 62): add an Anthropic provider next to Gemini behind the
  same opt-in + own-key gate; never ship a key. DONE — `peter/claude.py`,
  per-provider gate; no live call made yet.
- Task-aware model routing (items 64–65): score tasks by complexity/cost/latency/
  privacy and pick local vs cloud; keep the user's stored mode as the override.
  DONE — stored mode replaced as decision-maker (only supplies the local model
  name); Brain gate generalised to either provider's key in close-out.
- Function calling past 6 tools (items 69–70): router-first design or better
  prompting; measure every wider set on the reproducible benchmark and ship only
  sets clearing the 90% bar. Do not claim 30+ until measured. DONE — shipped
  set 6 → 14 (D14 100% measured); 30+ NOT reached (item 69 stays PARTIAL).
- Multi-step runs at 3–5 steps with tests (item 72); agent pause/resume (item 73);
  live progress reporting (item 74). DONE — 3–5 steps proven; >5 refused by
  design (item 72 stays PARTIAL); pause/resume + live progress hook VERIFIED.
- Wire hybrid search into assistant retrieval with RealEmbedder vectors (item 81);
  generic "delete that" resolution for bare follow-ups (item 82). DONE — both
  VERIFIED (hybrid re-measured: vectors barely discriminate, item 78 stays PARTIAL).
- Token recording + monthly cost controls (item 88 — the only outright MISSING item
  in P2/P3): record token counts on every cloud turn, add a monthly cap + alert.
  DONE — TokenLedger shipped (item 88 PARTIAL: no provider exposes usage yet, so
  the cap only bites on recorded tokens).
- Qwen 3B/Gemma options (item 63): register models honestly with hardware notes;
  7B stays ruled out on the 6 GB phone. DONE — registration only, no downloads.

Blocked: MiniLM embeddings (80 — user decision on the download retry).

## P4 — Voice, Speech and Indian Languages (17 items: 3 verified, 0 not-verified, 10 partial, 2 missing, 2 blocked — P4 BUILD COMPLETE 1 Dec 2026; full suite 2,150 passed, 9 skipped, 0 failed)

Build now:
- Live-mic barge-in demonstration path (item 98 — code exists, only injected-frame
  tests). DONE — file-backed mic demo (WAV as mic stream) + `scripts/demo_bargein.py`;
  still NOT a live mic (item 98 PARTIAL).
- Mic-failure recovery (item 107): retry + device reselection + user prompt + test.
  DONE — VERIFIED on scripted fake mic sources only (no real mic in this VM).
- Speaking-speed/rate control and accent selection (item 106). DONE — rate control
  measured + wired through all three speech paths; only ONE Piper voice exists
  (hi_IN), so no other accent exists to select (item 106 stays PARTIAL).
- Real Indic models (item 93): register Marathi/Tamil/Bengali properly; add Telugu
  to the registry (even as groundwork with an honest status); document that no
  model files are downloaded without the user's decision. DONE — Telugu groundwork
  added; no model downloaded.
- Bhojpuri STT measurement (item 94) on a real Bhojpuri set when recordings exist;
  genuine Bhojpuri TTS (item 95) stays missing until a real voice path exists —
  do not relabel the Hindi fallback. DONE — Bhojpuri measured as an explicit
  synthetic proxy (WER 0.296); item 95 researched, still MISSING (mms-tts-bho
  still 401; Harshil748 VITS lead needs a decision before any download).
- Speaker verification (item 102) and noise cancellation (item 104) are missing by
  design in 4.0; implement only with real data/models, never with synthetic claims.
  DONE in part — denoiser implemented + measured on white noise only (item 104
  PARTIAL); item 102 untouched (needs real voices).

Blocked: real traffic/crowd/outdoor testing (100–101 — needs real-world recordings).

## P5 — Android and Phone Ecosystem (21 items: 4 verified, 8 not-verified, 8 partial, 0 missing, 1 blocked — P5 BUILD COMPLETE 1 Dec 2026; full suite 2,308 passed, 9 skipped, 0 failed)

Build now (code, no device needed):
- Google Calendar/Drive providers (items 108–109): the interfaces exist; complete
  the OAuth wiring behind the existing opt-in gate, with credentials supplied by the
  user — no fake API calls, no invented success. DONE — stdlib-only OAuth2 + real
  API calls, mock-tested; `available()` False until the user completes OAuth.
- Notification reading (item 111): `NotificationListenerService` + opt-in. DONE —
  three-gate opt-in, never compiled (no Gradle build).
- Smart replies (item 112): generation + user-approval flow. DONE — VERIFIED.
- Screen understanding (items 113–114): visual-context grounding beyond OCR text;
  a natural-language form-fill flow with the existing policy gates. DONE — both VERIFIED
  (brain reads OCR + labels, NOT pixels; form-fill per-field confirmation).
- Offline maps (item 116), home-screen widget (item 117), Quick Settings tile (118).
  DONE — tile cache + widget + tile implemented; item 116 stays PARTIAL (no offline
  routing); 117/118 PARTIAL (never compiled).
- Fall detection (item 126): validate with real datasets/devices, or remove the
  feature per the item's own either/or — do not leave a prototype labelled as safety.
  DONE — validated on UniMiB SHAR: detector finds 0/4,192 real falls. NOT removed
  (parent decision); must not be presented as a safety feature.
- Notification management (item 123): dismiss/act-on/reply, behind the encrypted channel.
  DONE — VERIFIED (loopback TLS; phone-side responders still phone-side work).

Everything in P5 stays NOT-VERIFIED until item 128 happens (blocked: real phone).

## P6 — Code Quality and Engineering (19 items: 5 verified, 13 partial, 1 missing, 0 blocked — P6 BUILD COMPLETE 1 Dec 2026; full suite 2,339 passed, 9 skipped, 0 failed)

**Status (1 Dec 2026):** P6 build complete. Exceptions narrowed (`peter/` 220 → 102; 50 deliberate keeps documented), error contracts joined (`ChannelError`/`GoogleApiError`/`BrowserUnavailableError` under `PeterError`), ruff clean, tests/ return annotations 1.4% → 74.1%, mypy configured (150 errors, report-only), coverage baseline 76.98% with `fail_under = 76`, pip-audit 4 findings (setuptools fix blocked by the `setuptools<81` cap; pytest fix needs a major upgrade), `peter_android.py` 9,887 → 8,077 and `skills.py` 2,496 → 2,222 by pure moves, `tests/voice/` created, WAL `integrity_check`/`checkpoint` verified, profiling baseline recorded, 11 ADRs, architecture figures corrected. Item 138 stays MISSING (no Kotlin/Gradle CI step — kotlinc harness verified 201/0, step text reported for the browser route). Triage in the same push: item 80 MiniLM VERIFIED, item 12 credential rotation RESOLVED, item 154 website built (PARTIAL). See `docs/v41-tracker.md` P6 close-out and `PETER_41_TEST_REPORT.md`.

Build now:
- Replace the 257 broad `except Exception` blocks with typed exceptions (item 132),
  starting with the highest-traffic modules; enforce the `errors.py` contract in
  tools (item 133).
- mypy or Pyright in CI (item 135) + coverage reporting with a minimum threshold
  (items 136–137, e.g. `--cov-fail-under` once the baseline is measured honestly).
- Dependency vulnerability scanning (item 143): pip-audit or equivalent in CI.
- Kotlin tests in CI (item 138) — blocked on Gradle in this VM; keep the kotlinc
  harness and document the gap.
- Continue modularization (items 129–131): split `peter_android.py` (9,887 lines),
  `skills.py`, `main.py`, `assistant.py` incrementally, with the shared-core sync
  test guarding every move; never break the suite.
- ADRs for Phases 2–8 decisions (item 146); fix stale architecture figures (item 145).
- Organize tests: create `tests/voice/` and move the flat voice tests (item 139).

## P7 — Plugin Ecosystem and Community (14 items: 6 verified, 1 not-verified, 5 partial, 0 missing, 2 blocked — P7 BUILD COMPLETE 1 Dec 2026; full suite 2,370 passed, 9 skipped, 0 failed)

**Status (1 Dec 2026):** P7 build complete. HMAC-SHA256 plugin signing shipped and verified (install = full check, load = manifest check, unsigned warns); process-level fault isolation built (crash/hang in the child leave the parent alive — not a security boundary, documented); marketplace hardened (downgrade refusal, Zip Slip guard, latent zip bug fixed); Hindi docs created (`docs/hi/`, 107/107 command rows); README/install accuracy fixed; `CONTRIBUTING.md` confirmed live on GitHub. Templates (157) stay NOT-VERIFIED — absent from GitHub main, browser route must push `.github/`. Demo videos (153) and external contributors (160) stay BLOCKED (need the user / real people). P6 follow-up: 4 fresh-clone failures fixed in the working copy; 32 failures + 1 collection error sit in 31 stale flat files needing browser-route deletion. See `docs/v41-tracker.md` P7 close-out and `PETER_41_TEST_REPORT.md`.

Build now:
- Plugin signing and verification (item 149): Ed25519/HMAC signature field in the
  manifest + verification on install/load; unsigned plugins stay installable only
  from local user-curated sources, with an honest warning.
- Real process-level isolation (item 150) or a documented decision that cooperative
  in-process sandboxing is the supported model.
- Hindi documentation (item 152): translate the getting-started guide at minimum.
- Confirm live GitHub presence of CONTRIBUTING.md and the issue/PR templates
  (items 156–157) by reading the remote.

Blocked: demo videos (153), website publishing (154), labels (158), GitHub Projects
(159), external contributors (160) — user/GitHub actions.

## P8 — Advanced Expansion (11 items: 1 verified, 3 partial, 0 missing, 7 blocked — P8 BUILD COMPLETE 1 Dec 2026)

**Status (1 Dec 2026):** P8 build complete. Docker statically verified (9 tests) with the stale dashboard note fixed and honest "build never ran" docs; plugin ecosystem expanded (2 more real example plugins + local `plugin publish` flow, 16 tests); Peter-only benchmark re-run and published (164/205, 0.80, reproduces the v2 baseline exactly). Items 162–163 (fair comparison), 165–167 (smart home/wearable/car) and 168–169 (Nmap/defensive — need the user's per-use go-ahead) stay BLOCKED. See `docs/v41-tracker.md` P8 close-out and `PETER_41_TEST_REPORT.md`.

Build now:
- Docker (item 171): fix the stale "Dashboard not yet reachable" note; document
  that `docker build` has not run in this VM. A verified build needs Docker.
- Plugin ecosystem expansion (item 172): follows from P7 signing + marketplace.

Blocked: fair comparison (162–164 — real phones + accounts + operator + go-ahead);
smart home/wearable/car (165–167 — no devices); Nmap/defensive (168–169 — per-use
go-ahead).

## P9 — World-Class Capabilities (18 items: 17 verified, 1 partial, 0 missing, 0 blocked — P9 BUILD COMPLETE 1 Dec 2026; full suite 2,476 passed, 9 skipped, 0 failed)

**Status (1 Dec 2026):** P9 build complete — the last phase. The wipe safety hole is fixed (item 189: `peter.db` + WAL/SHM now deleted, backup-before-wipe, containment guards); integrity checks, scheduled backups, corruption recovery and retention are all wired (startup + CLI + DurableScheduler; the mid-session dispatch gap was closed by the coordinator so due maintenance jobs execute instead of being marked done); offline report, real network probing, reconnection monitor, resource-aware model selection, storage monitoring and the health dashboard are in; rollback is real snapshot/restore; the accessibility audit is a measured 23-item checklist (13 PASS / 5 PARTIAL / 5 FAIL); voice + cost analytics aggregate; the 30-min soak ran clean (60 turns, 0 failed, 0 crashes, no memory growth). Item 184 stays PARTIAL — a 24–72 h run still needs a device. See `docs/v41-tracker.md` P9 close-out and `PETER_41_TEST_REPORT.md`.

Remaining: item 184 (long-duration 24–72 h soak — needs a device); the history rewrite (item 11) rebase onto the final head + force-push (user auth approval); browser-route leftovers (updated `ci.yml` + `requirements-dev.txt`, issue/PR templates, stale-file deletions, GitHub Pages enablement).

## Milestones

- M1: P0 complete + suite green (target: 1,772 collected, 0 failed).
- M2: P1 benchmark expansion + harnesses (200+ prompts, soak harness).
- M3: P2 security hardening (injection wiring, audit hash-chain, PIN challenge).
- M4: P3 brain scale-up (Claude, task-aware routing, 30+ tools measured, cost controls).
- M5: P4 voice (mic recovery, live-mic barge-in, rate control, Indic registry).
- M6: P5 Android code (providers, notifications, widget, tile, form-fill).
- M7: P6 engineering (except-Exception pass, mypy, coverage threshold, vuln scan).
- M8: P7 plugins (signing, isolation decision, Hindi docs).
- M9: P8 Docker + ecosystem.
- M10: P9 reliability (wipe fix, integrity checks, scheduled backup, rollback plan).
- Blocked items stay open with their blocker named; they are never marked done.
