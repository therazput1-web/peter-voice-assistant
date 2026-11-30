# Peter — server-mode container image (Tier 4, 2F.32)
#
# Build:  docker build -t peter-voice-assistant .
# Run:    docker compose up -d        (see docker-compose.yml)
#
# What this image is: Peter running in text mode with the local web
# dashboard (see docs/docker.md). There is no microphone, speaker or
# GUI inside a container, so voice input is not available here — the
# dashboard /command endpoint and typed text input are the interfaces.
#
# What this image is NOT: a GPU image. The on-device LLM (Qwen2.5-1.5B,
# ~1.0 GB) is NOT baked into the image; it downloads once on first use
# into the persisted ~/.peter directory (see the `peter-data` volume in
# docker-compose.yml) and Peter runs CPU-only. If no model is present
# Peter skips the on-device LLM step and never fakes an answer.
#
# Secrets: none are baked in. API keys and the dashboard token live in
# the persisted ~/.peter profile directory (mounted volume) or are
# passed as environment variables at run time — never in the image.
#
# NOTE (honest limitation): the dashboard currently binds 127.0.0.1
# only (peter/dashboard.py, DASHBOARD_PORT = 8765). The healthcheck
# below probes it from *inside* the container, which works, but the
# port is NOT reachable from the host until the Phase 8 coordinator
# adds a dashboard bind-host option. EXPOSE 8765 documents the port
# that option will publish. See docs/docker.md.
#
# NOTE: this Dockerfile was written and reviewed in a VM without
# Docker, so `docker build` has NOT been run on it yet. Verify the
# build on a machine with Docker before publishing the image.

FROM python:3.12-slim

# curl is only for the container healthcheck (dashboard probe).
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

# Non-root user: Peter never runs as root in the container.
RUN useradd --create-home --uid 10001 peter
WORKDIR /app

# Install dependencies first so rebuilds reuse the cached layer.
COPY --chown=peter:peter requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=peter:peter . .

USER peter

# Profile data (peter.db, config, dashboard token, downloaded models)
# lives under ~/.peter — persist it with a volume or it is lost when
# the container is removed.
VOLUME ["/home/peter/.peter"]

# Dashboard port (peter/dashboard.py: DASHBOARD_PORT). Currently
# localhost-only inside the container; see the header note.
EXPOSE 8765

# The dashboard answers GET / with the status page. 30s start period:
# first boot migrates the local store and may download nothing, but
# model/dependency warm-up can be slow on a cold volume.
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8765/ || exit 1

# Text mode: commands are typed on stdin (compose keeps stdin open so
# the process blocks on input instead of exiting on EOF). --dashboard
# starts the web dashboard in the background.
CMD ["python", "main.py", "--dashboard", "--text"]
