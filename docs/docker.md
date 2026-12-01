# Peter in Docker — server mode

Run Peter as a container with the local web dashboard. This is the
Tier 4 distribution work (2F.32): a reproducible image, no host Python
setup required.

> **Build status — read first:** this image was written and reviewed in
> a VM **without Docker installed, so `docker build` has NOT been run
> on it yet.** The Dockerfile, compose file and this doc must be
> verified with a real `docker build` on a machine with Docker before
> the image is published or announced. Nothing here claims a build
> that never happened.

> **Phase 7 fix:** the dashboard now has a bind-host option
> (`--dashboard-host`, default `127.0.0.1`). The container binds
> `0.0.0.0` (see the Dockerfile CMD), so the published port 8765
> **is** reachable from the host. State-changing endpoints stay
> token-gated; only publish the port on networks you trust.

## Quick start

```bash
docker compose up -d --build
docker compose logs -f peter
```

First run prints a dashboard token to the logs — paste it once into
the Peter app's server settings (or keep it from the logs; it is stored
in the persisted profile volume).

Stop with `docker compose down`. Your data survives in the
`peter-data` volume.

## What works

- Peter in **text mode** with the web dashboard on port **8765**
  (`peter/dashboard.py: DASHBOARD_PORT`). Type commands on the
  attached terminal (`docker attach peter`), or use the dashboard's
  `/command` endpoint (token required) — the same endpoint the Peter
  Android app talks to.
- Profile data persists: `peter.db`, config, dashboard token and
  downloaded models live in `~/.peter` inside the container, mapped to
  the `peter-data` volume. Removing the container does not delete them.
- Container healthcheck probes the dashboard (`GET /` on
  `127.0.0.1:8765` inside the container). `docker ps` shows
  `healthy` once Peter is up.
- The image runs as a non-root user (`peter`, uid 10001) and contains
  no secrets: no API keys, tokens or private files are baked in (see
  `.dockerignore` — `my_info_private.json` and any `*.db` are
  excluded from the build context). Pass keys at run time with
  `-e KEY=...` and never commit them.

## First-run setup

1. On first start Peter creates `~/.peter/profile/` and a dashboard
   token. The first-run setup wizard is interactive — run the
   container attached once (`docker compose run --rm peter`) to
   complete it, then start it detached.
2. **On-device LLM model (~1 GB, one-time download):** the
   Qwen2.5-1.5B-Instruct model is *not* in the image. On first use
   Peter downloads it (~1.0 GB) into `~/.peter/models/` on the
   persisted volume. Until the download finishes, Peter skips the
   on-device LLM step and never fakes an answer. A smaller ~380 MB
   0.5B fallback exists for low-RAM hosts (see `docs/commands.md`,
   "LLM" settings). Budget the download time and disk space on first
   run; later starts reuse the volume.
3. Optional API keys (e.g. Gemini) are passed as environment
   variables at run time, never baked into the image.

## Honest limitations

- **Dashboard not yet reachable from the host.** The dashboard
  currently binds `127.0.0.1` only (`peter/dashboard.py`), so the
  `8765:8765` port mapping in `docker-compose.yml` does **not** make
  it reachable from the host yet — it documents the port the Phase 8
  dashboard bind-host option will publish. The healthcheck proves the
  dashboard is up *inside* the container. Until that wiring lands,
  use the dashboard from inside the container
  (`docker exec peter curl http://127.0.0.1:8765/`) or run Peter
  outside Docker for dashboard access.
- **No voice in the container.** There is no microphone, speaker or
  GUI in the image, so wake-word listening, speech recognition and
  spoken replies are unavailable. Text mode + dashboard only.
- **No GPU.** The image is CPU-only (`python:3.12-slim`). The
  on-device LLM runs on CPU; expect slower first answers than on a
  GPU host. No CUDA image is provided.
- **No Windows/macOS Docker Desktop testing done here.** The files
  were authored on Linux; Desktop behaviour (file sharing, volume
  paths, port mapping) is untested and may need adjustment.
- **Image build not verified here** (see the note at the top). The
  base image is `python:3.12-slim` (Debian) with `curl` added for the
  healthcheck; `requirements.txt` is installed with pip. If a
  dependency needs a system library on your host, the build log will
  say so — report it rather than working around it silently.

## Files

| File | Purpose |
| --- | --- |
| `Dockerfile` | Server-mode image: `python:3.12-slim`, non-root, healthcheck, `EXPOSE 8765` |
| `docker-compose.yml` | One-service compose setup with the `peter-data` volume |
| `.dockerignore` | Keeps private data and build junk out of the image |
| `peter/update.py` | Update *check* only (see below) |
| `tests/test_update.py` | Tests for the update checker (mocked network) |

## Auto-update check (`peter/update.py`, 2F.34/2F.35)

```bash
python -m peter.update
```

Queries the public GitHub Releases API for a newer version than the
installed one and reports it. That is all it does:

- **Check only** — it never downloads, installs, or modifies
  anything. Any future auto-install must be an explicit user opt-in,
  wired in by the Phase 8 coordinator.
- **Offline-safe** — no network or a timeout returns a clear
  "offline" result; a bad response returns "error". It never crashes
  the caller and never stalls startup (5 s timeout).
- **No tracking/telemetry** — one anonymous GET to the public
  releases endpoint, no token, no identifiers sent.
- Exit codes: `0` up to date, `1` update available, `2` could not
  check.

Not yet wired into `main.py` (another stream owns that file) — the
Phase 8 coordinator should add a `--check-update` flag or a startup
notice calling `peter.update.check_for_update()`, plus the release
flow (tagging releases so the checker has something to find).
