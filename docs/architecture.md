# Peter architecture (Phase 1, 4.0 Foundation)

## Big picture

```
voice / text ──> Assistant.handle() ──> translate (hi/bho)
      │                                  │
      │                         arithmetic? ──> safe_calculate (peter/core.py)
      │                         taught memory? ──> answer_from_memory
      │                         confidence router ──> peter/tools/* (one file per tool)
      │                         legacy keyword router ──> peter/skills.py
      │                         no match ──> DuckDuckGo ──> local LLM ──> Gemini (opt-in)
      │
      └─ state: peter.db (SQLite WAL) + legacy JSON files (authoritative in Phase 1)
```

Three runtimes share one design:

- **Windows laptop** — `main.py` + `peter/` package.
- **Android (Termux)** — `android/peter_android.py` (9,843 lines) with the
  extracted `android/pa_core/` modules. It imports nothing from `peter/`;
  the shared pieces are synced byte-identical by `scripts/sync_android_core.py`
  (`peter/core.py` + `peter/pin.py` → `android/pa_core/`), checked by
  `tests/test_shared_core.py`.
- **Android app (Kotlin)** — `android-app/`: a thin client that talks to the
  laptop/phone over the local dashboard server (`POST /command`, token-gated).

## Why the Termux script stays (F1.3)

The Kotlin app does **not** fully cover the Termux script (calls, SMS,
flashlight, Termux:Widget shortcuts, on-device Termux:API access). The
script is therefore NOT moved to `legacy/`; it stays a first-class runtime
until the app covers it. See `docs/adr/0004-termux-stays.md`.

## Modules (Phase 1)

| Module | Job |
|---|---|
| `peter/config.py` | Profile config + validation (F1.23) |
| `peter/profiles.py`, `peter/wizard.py` | Per-user local profiles + first-run setup (F1.4) |
| `peter/store.py` | `peter.db` — SQLite WAL: memories, expenses, jobs, audit, idempotency (F1.8) |
| `peter/tools/registry.py`, `peter/router.py` | Declarative tools + confidence router (F1.9/F1.10) |
| `peter/gbnf.py` | GBNF grammar generated from the tool registry (F1.16) |
| `peter/providers.py` | Provider adapters: retry, backoff, circuit breaker, fallback (F1.17) |
| `peter/embeddings.py` | Hashed-TF embedding + FTS hybrid retrieval (F1.19) |
| `peter/pin.py` | Salted PIN (Argon2id, scrypt fallback) + unlock session (S5.4) |
| `peter/confirm.py` | Nonce-based one-turn confirmations (S5.5) |
| `peter/injection.py` | Untrusted-content marking + injection detection (S5.7) |
| `peter/emergency.py` | Emergency stop flag (S5.11) |
| `peter/degradation.py` | Graceful-degradation matrix (S5.10) |
| `peter/scheduler.py` | Durable scheduler over store jobs (S5.9) |
| `peter/privacy_dashboard.py` | Privacy summary — counts only, never contents (S5.3) |
| `peter/audit.py` | Audit-log undo for expenses (S5.1) |
| `peter/trace.py` | Per-turn trace log, replayable (F1.15) |
| `peter/errors.py` | Typed errors + per-tool error contract (F1.12) |
| `peter/versions.py` | Python version support matrix (F1.21) |
| `peter/logging_config.py` | Rotating log + optional JSON lines (F1.24) |

## Data flow and privacy

- All state lives on the device: `~/.peter/profile/` (config, knowledge,
  `peter.db`, traces). Nothing is uploaded, ever.
- `peter.db` is the single store for new features (Phase 1). The 20+ legacy
  JSON files are still authoritative for their readers; each reader moves to
  the store one module at a time in Phase 2, with its tests.
- Content from SMS, email, websites and documents is **untrusted**: it is
  wrapped (`wrap_untrusted`) before it reaches any prompt, and lines that
  look like injected instructions are detected (`contains_instruction`) and
  can be stripped. Untrusted content never executes as instructions.
- The dashboard (`peter/dashboard.py`) refuses unauthenticated `POST
  /command` by default (fail-closed); tokens are per-install, ephemeral
  tokens are single-use-ish, `--token-rotate` replaces the token, and TLS
  is available for LAN use (`--dashboard-tls-cert` / `--dashboard-tls-key`).

## Tests

```
tests/tools/      router, skills, features
tests/llm/        gemini, eval, function calling, offline mode
tests/memory/     knowledge, store, sync, profiles, wizard, privacy
tests/android/    Termux script, APK, shortcuts, timetable
tests/test_v3*.py versioned feature tests (top level, kept for history)
tests/test_wave6.py  Phase 1 Wave 6 (trace, GBNF, providers, memory, evals)
tests/test_offline_suite.py  F1.27 — the core with the network blocked
tests/test_performance.py   F1.28 — routing/store/embedding budgets
```

Run: `pip install -r requirements-dev.txt && python -m pytest tests/ -q`.
Offline evals: `python evals/run_eval.py` (200 prompts; report in
`evals/reports/`). CI lives in `.github/workflows/ci.yml` — it is prepared
locally but must be added through the browser route (the snapshot push
cannot write `.github/`).

## Known limits (documented, not hidden)

- Python 3.13+ needs the `audioop-lts` + `standard-aifc` backports
  (see `docs/version-support.md`).
- `webrtcvad` is unmaintained and skipped by the installer; RMS loudness
  detection is the fallback.
- The hashed-TF embedding in `peter/embeddings.py` is a lexical baseline,
  not semantic — a real on-device embedding model is Phase 2 work.
- The Kotlin APK is a thin client; the Termux script is still required
  for the full phone feature set.
- The hotword model was trained on TTS voices, not the user's voice;
  it false-triggers on "peter pan".
