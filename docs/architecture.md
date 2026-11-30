# Peter architecture (Phase 2, 4.0 AI Brain)

## Big picture

```
voice / text ──> Assistant.handle() ──> Hinglish normalize (peter/hinglish.py)
      │                                  │
      │                         arithmetic? ──> safe_calculate (peter/core.py)
      │                         taught memory? ──> answer_from_memory
      │                         reference? ──> peter/reference.py (recent state)
      │                         confidence router ──> peter/tools/* (50 tools)
      │                         legacy keyword router ──> peter/skills.py
      │                         no match ──> DuckDuckGo ──> Brain ──> local LLM ──> Gemini (opt-in)
      │
      │   agent mode: main.py agent "…" ──> AgentLoop (plan → act → observe → verify)
      │                10 agents (peter/agents.py) coordinate over the SAME tool layer
      │
      └─ state: peter.db (SQLite WAL) — store is authoritative for the
                 migrated modules (expenses, deadlines, contacts, habits,
                 diary); remaining JSON readers migrate in later phases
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
| `peter/embeddings.py` | Hashed-TF embedding + FTS hybrid retrieval (F1.19); real MiniLM embedder + VectorMemory (A2.3) |
| `peter/agent.py` | Agent loop: plan → act → observe → verify, max 5 steps, per-step timeout, cancel, permissions, verifiers (A2.1) |
| `peter/brain.py` | Universal AI Brain: local-first default, cloud-first only with opt-in + key (A2.8) |
| `peter/agents.py` | 10 specialized agents as coordinators over the same tool layer; controlled shared memory (A2.11) |
| `peter/reference.py` | Anaphora/reference resolution over conversation + recent state (A2.9) |
| `peter/hinglish.py` | Hinglish/code-mixing normalize + detect (A2.10) |
| `peter/sandbox.py` | Filesystem/network/shell permissions per tool (A2.6) |
| `peter/coding.py` | Coding agent: HTML/CSS, PDF, system monitor, clipboard, volume/brightness, VS Code, terminal allowlist (A2.17) |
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
- `peter.db` is the single store for new features (Phase 1). In Phase 2 the
  readers for expenses, deadlines, contacts, habits and diary moved to the
  store (A2.11): the store is authoritative once it holds that domain's rows
  or the JSON file is gone, otherwise the JSON stays authoritative — never
  split state. The remaining JSON readers migrate in later phases.
  Writers dual-write: a store write also updates the JSON file as a live
  mirror, because the JSON is what the user reads/edits and what sync
  exports — a store-only write silently stopped sync from seeing new
  expenses/deadlines/habits (and left `expenses.json` uncreated). Contacts
  are store-only by design (they were hand-edited JSON before); diary has
  no file of its own.
- `Assistant.llm()` (and the Android equivalent) returns None when the LLM
  is off (`llm_enabled` False), not just when no model exists: the
  second-brain answer path asks for the LLM object directly, so a flag
  checked only in `_ask_llm` left notes questions running a ~30 s model
  inference with the LLM "off" once a model file existed. With the flag
  off, notes questions use the extractive (quoted-chunks) answer.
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
`evals/reports/`). Model probes (real Qwen2.5-1.5B): `python
scripts/probe_tools_v40.py` (tool configs) and `python
scripts/run_model_eval.py` (the 60 fact/trap/open prompts); embedding
quality: `python scripts/measure_embeddings.py`. CI lives in
`.github/workflows/ci.yml` — it is prepared locally but must be added
through the browser route (the snapshot push cannot write `.github/`).

## Known limits (documented, not hidden)

- Python 3.13+ needs the `audioop-lts` + `standard-aifc` backports
  (see `docs/version-support.md`).
- `webrtcvad` is unmaintained and skipped by the installer; RMS loudness
  detection is the fallback.
- The hashed-TF embedding in `peter/embeddings.py` is a lexical baseline,
  not semantic — the real model (MiniLM-L6-v2, or the Qwen model's own
  embeddings as fallback) is in `RealEmbedder`/`VectorMemory` (Phase 2);
  the baseline stays as the offline fallback and is labelled as such.
  `RealEmbedder` loads MiniLM with `local_files_only=True`: a voice query
  must never trigger a silent ~80 MB download (a missing-weights cache
  made a notes question take ~30 s). The model is a setup-time download
  into `~/.peter/models/embeddings/`; when it is not on disk, the
  llama-cpp Qwen fallback is used instead.
- Function calling ships for 6 tools only (config F, 18/18 value-exact on
  the real 1.5B model). The registry has 50 tools, but a bigger multi-tool
  set ships only if it clears the ≥90% value-exact bar on the real model
  (Phase 2 probe, `scripts/probe_tools_v40.py`; Phase 3 computer-tool
  probe, `scripts/probe_computer_tools.py`).
- The cloud brain is off by default: it needs the user's explicit opt-in
  AND his own key. `main.py brain status` shows the gate state.
- The Kotlin APK is a thin client; the Termux script is still required
  for the full phone feature set.
- The hotword model was trained on TTS voices, not the user's voice;
  it false-triggers on "peter pan".
