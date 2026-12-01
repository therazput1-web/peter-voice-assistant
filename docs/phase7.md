# Phase 7 — Plugin Ecosystem (1 Dec 2026)

Milestone M9. What landed, what is honestly still open, and how to
use each piece. The tracker (`docs/v40-tracker.md`) is the source of
truth for row status.

## Plugins (1G.1, 3H.58, AD.4, AD.5, G24)

The prep scaffolding (manifest, loader, sandbox, testing harness,
hello-world sample) is now wired in:

- **Agent loop** — enabled plugins become tools named
  `plugin:<name>:<tool>` (`peter/plugins/agent.py`), declared
  `write` so the loop confirms before running one. Disabled plugins
  contribute nothing. Voice: "list plugins", "enable plugin X",
  "disable plugin X", "install plugin from <path>", "remove plugin X".
- **Enable/disable state** — `~/.peter/plugins-state.json`
  (`peter/plugins/state.py`); missing file means "all enabled".
- **Version management + update checks** — `peter/plugins/updates.py`:
  `plugin check-updates --index versions.json` compares installed
  versions against a user-supplied index (`{name: {version, source}}`).
  No auto-update, no download — applying an update is an explicit
  `plugin install --overwrite`, which re-validates first.
- **Marketplace** — `peter/plugins/marketplace.py`: a *local*
  directory of plugin packages (directories or zips). `plugin list
  --marketplace DIR` shows each manifest before install;
  `plugin install-marketplace <name> --marketplace DIR` installs
  through the normal loader. There is no hosted store and no remote
  download; that needs signed packages first (B10).
- **Testing framework CLI** — `plugin test <dir> [--tool NAME]`
  runs one tool in the harness temp directory (never installs
  anything); exit 0 = the tool ran and returned a value.
- **Developer docs** — `docs/plugins/developer-guide.md` §8.

**Honest limit, stated everywhere:** the sandbox is cooperative,
in-process isolation, NOT OS-level isolation. A plugin runs in
Peter's own process. Only install plugins from authors you trust;
plugins are not signed or verified.

## Dashboards (3H.56, 3H.57, 3H.62, 3H.63, G14, AD.7, E7.12)

- **Memory management dashboard** — the token-gated dashboard now
  does edit/delete too: `POST /memories/delete {"id": N}` and
  `POST /memories/edit {"id": N, "text": "..."}` (wired to the same
  store calls as the CLI). Inspect/export are the existing
  `GET /memories` + `main.py memory export`.
- **Performance + token analytics** — `peter/analytics.py` from the
  trace log: turns, per-tool counts, grounding split, latency
  mean/p50/p95; tokens summed ONLY from turns that recorded token
  counts (the current assistant records none, so the report says
  so instead of estimating). `GET /analytics` (token-gated),
  `python main.py analytics`, tool "performance analytics".
- **Real-time agent activity panel** — `GET /activity` (token-gated):
  the newest 20 turns from the trace log (query, tool, confidence,
  grounding, latency).
- **Premium desktop dashboard shell** — the local dashboard page
  now links Analytics / Activity / Diagnostics / Workflows;
  `GET /diagnostics` (token-gated) is the settings + diagnostics
  panel (version, Python, platform, store counts, trace turns,
  installed plugins).
- **Android dashboard** — already wired in Phase 5: `DashboardActivity`
  and `MemoryActivity` are registered in the manifest and reachable
  from the main screen; they need only `GET /status` and
  `GET /memories`, both of which exist. No new Android wiring was
  needed in Phase 7 (verified, not assumed).

## Custom agents (3H.59)

`peter/custom_agents.py` — user-defined agents over the existing
10-agent registry: a stored definition (name, purpose, tool subset,
memory categories) in `~/.peter/custom-agents.json`, validated at
creation (tools must exist in the registry, categories must be
known, no clash with a built-in). Never a separate codebase.

```bash
python main.py agent-custom list
python main.py agent-custom create agent.json
python main.py agent-custom delete study-buddy
python main.py agent-custom run study-buddy "what is the time"
```

Voice: "list my agents", "run agent study-buddy <query>".

## Workflow visual builder (3H.60)

`peter/workflows.py` — JSON definitions in `~/.peter/workflows/`
(steps = tool calls with args + optional `{"result_contains": ...}`
conditions). The runner enforces the agent loop's rules: unknown
tools refused, write steps need `confirmed=True`, same `run_id`
never re-executes (store idempotency keys). The dashboard serves a
simple HTML editor at `GET /workflows` (list + run, token in a
password field); `POST /workflows/run` is token-gated.

```bash
python main.py workflow list
python main.py workflow validate morning.json
python main.py workflow save morning.json
python main.py workflow run morning-briefing confirm
```

## AI model selector (3H.61)

`peter/model_selector.py` — local models are the `.gguf` files in
`~/.peter/models/`; cloud providers go through the Phase 2 opt-in
gate (explicit opt-in + the user's own key, never by default).
Selection in `~/.peter/model-selection.json`. CLI `python main.py
model list|status|select <local|gemini|model-file>`; voice "list
models", "select model local".

## Custom wake words + voice profiles (3H.65)

`peter/voice/profiles.py` — a candidate wake word is registered,
then measured with the Phase 4 retrain harness; it SHIPS only when
TPR ≥ 0.90, FAR ≤ 0.05 and "peter pan" < 0.50, otherwise it is
recorded `rejected` with the numbers. Until a candidate ships,
"hey peter" is the only listening word. Voice profiles are hints
only (name, preferred language, note): voice alone NEVER
authorises a financial or sensitive action — `voice_authorises()`
always returns False and the PIN gate is the only authorisation.

```bash
python main.py voice-profile list
python main.py voice-profile add Alex hi
python main.py voice-profile wake-word register "ok peter"
python main.py voice-profile wake-word evaluate "ok peter" \
  --positives clips/pos --negatives clips/neg --model model.onnx
```

## Multi-agent collaboration (brief §Phase 7)

`peter/agents.py: collaborate(query, [agents...])` — runs the query
through each named agent in turn over the same tool registry, each
confined to its own tool subset, with the previous agent's reply
passed as context to the next. CLI:
`python main.py collaborate "query" research planning`.

## Distribution (Tier 4)

- **Dashboard bind-host** — `--dashboard-host 0.0.0.0` (default
  still `127.0.0.1`). The Docker image now binds `0.0.0.0`, so the
  published port 8765 is reachable from the host (see
  `docs/docker.md`). State-changing endpoints stay token-gated.
- **Docker** — `Dockerfile` + `docker-compose.yml` verified by
  reading (no Docker in this VM, so `docker build` still has NOT
  been run — that stays an honest open item).
- **Signed APK + releases** — `scripts/make_release.py <dir>
  <version>` generates `SHA256SUMS` + `release-notes.md` from the
  CHANGELOG. The release itself is still blocked: signing needs the
  user's decision on signing keys (B10) and publishing a GitHub
  Release needs the browser route. See `docs/releases.md`.
- **Auto-update check** — `peter/update.py` (check-only, exit
  0/1/2, never installs) verified working; wire-in to startup is
  still Phase 8's, deliberately not done here.
- **pip install** — verified again after these changes (see the
  Phase 7 report).

## Community (Tier 5 / AD.6)

`CODE_OF_CONDUCT.md`, `SECURITY.md`, `.github/pull_request_template.md`,
`.github/ISSUE_TEMPLATE/bug_report.md` and `feature_request.md`
(issue templates did not exist yet — the tracker note claiming they
did was wrong and is corrected in the Phase 7 report).
`CONTRIBUTING.md` updated: the repo is public and multi-user now,
not private and not one user's.

## What Phase 7 did NOT do (honest gaps)

- No hosted plugin marketplace, no plugin signing, no
  process-level plugin isolation (see the developer guide §7).
- No new wake word shipped — none was evaluated (needs the user's
  voice recordings, B3); the harness + ship bars are wired.
- No signed APK, no GitHub Release, no published Docker image
  (B10 / browser route / no Docker in this VM).
- No real-phone verification of the Android dashboard (B5).
