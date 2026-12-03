"""Static verification of Peter's Docker/server deployment (PETER 4.1 P8,
item 171).

No Docker binary exists in this VM, so `docker build` has NOT been run
here and nothing in this file claims it has. What IS verified, against
the real files in the repo:

- the Dockerfile's base image is pinned, the image runs non-root
  (uid 10001), the healthcheck probes the dashboard's real port, the
  COPY sources exist in the tree, and a CMD is present;
- docker-compose.yml parses as YAML, defines the one `peter` service
  with the same port mapping and the persisted `peter-data` volume;
- .dockerignore keeps private data out of the build context;
- `docker` is honestly reported unavailable in this environment.

A real `docker build` / `docker compose up` on a machine with Docker
is still the missing verification — see docs/docker.md.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from peter.dashboard import DASHBOARD_PORT
from peter.devsec import docker as devsec_docker

ROOT = Path(__file__).resolve().parent.parent
DOCKERFILE = ROOT / "Dockerfile"
COMPOSE = ROOT / "docker-compose.yml"
DOCKERIGNORE = ROOT / ".dockerignore"

yaml = pytest.importorskip("yaml", reason="PyYAML needed to parse docker-compose.yml")


def test_dockerfile_base_image_is_pinned() -> None:
    """The image builds from exactly one pinned base image."""
    result = devsec_docker.parse_dockerfile(DOCKERFILE)
    assert result["ok"] is True
    assert result["base_images"] == ["python:3.12-slim"]


def test_dockerfile_runs_non_root() -> None:
    """The image runs as the unprivileged `peter` user, uid 10001."""
    result = devsec_docker.parse_dockerfile(DOCKERFILE)
    assert result["user"] == "peter"
    assert result["runs_as_root"] is False
    assert "--uid 10001" in DOCKERFILE.read_text(encoding="utf-8")


def test_dockerfile_healthcheck_matches_dashboard_port() -> None:
    """Healthcheck + EXPOSE use the dashboard's real port (8765)."""
    assert DASHBOARD_PORT == 8765
    result = devsec_docker.parse_dockerfile(DOCKERFILE)
    assert result["has_healthcheck"] is True
    assert result["exposed_ports"] == ["8765"]
    assert "http://127.0.0.1:8765/" in DOCKERFILE.read_text(encoding="utf-8")


def test_dockerfile_cmd_binds_dashboard_to_all_interfaces() -> None:
    """CMD starts the dashboard bound to 0.0.0.0 (Phase 7 bind-host fix)."""
    result = devsec_docker.parse_dockerfile(DOCKERFILE)
    assert result["has_cmd"] is True
    text = DOCKERFILE.read_text(encoding="utf-8")
    assert "--dashboard-host" in text and "0.0.0.0" in text
    assert "--dashboard" in text and "--text" in text


def test_dockerfile_copy_sources_exist_in_repo() -> None:
    """Every COPY source in the Dockerfile exists in this tree."""
    text = DOCKERFILE.read_text(encoding="utf-8")
    copy_sources = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.upper().startswith("COPY "):
            parts = stripped.split()
            # COPY [--chown=...] <src>... <dest>
            srcs = [p for p in parts[1:] if not p.startswith("--")]
            copy_sources.extend(srcs[:-1])  # last part is the destination
    assert copy_sources, "Dockerfile has no COPY instruction"
    for src in copy_sources:
        assert (ROOT / src).exists(), f"COPY source missing from repo: {src}"


def test_compose_parses_as_yaml_with_one_peter_service() -> None:
    """docker-compose.yml is valid YAML with the expected service."""
    data = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    assert set(data["services"]) == {"peter"}
    service = data["services"]["peter"]
    assert service["build"] == "."
    assert service["image"] == "peter-voice-assistant:latest"
    assert service["container_name"] == "peter"
    assert service["ports"] == ["8765:8765"]
    assert service["stdin_open"] is True and service["tty"] is True
    assert service["restart"] == "unless-stopped"
    assert "peter-data:/home/peter/.peter" in service["volumes"]
    assert "peter-data" in data["volumes"]


def test_compose_subset_parser_agrees_with_yaml() -> None:
    """The repo's own compose parser sees the same service and port."""
    result = devsec_docker.parse_compose(COMPOSE)
    assert result["ok"] is True
    assert set(result["services"]) == {"peter"}
    assert result["services"]["peter"]["image"] == "peter-voice-assistant:latest"
    assert result["services"]["peter"]["ports"] == ["8765:8765"]
    assert result["services"]["peter"]["container_name"] == "peter"


def test_dockerignore_keeps_private_data_out_of_the_image() -> None:
    """Private profile data and build junk are excluded from the context."""
    text = DOCKERIGNORE.read_text(encoding="utf-8")
    for excluded in ("my_info_private.json", "*.db", ".git", "__pycache__"):
        assert excluded in text


@pytest.mark.skipif(
    shutil.which("docker") is not None,
    reason="docker is installed on this machine (e.g. a GitHub runner); "
    "the 'unavailable' verdict is pinned to the dev VM only",
)
def test_docker_unavailable_in_this_vm() -> None:
    """Honest environment check: no docker binary here, so no build ran.

    GitHub runners have Docker, so this pin must not run there —
    it failed CI run 46926867525 on head 782df8c1.
    """
    result = devsec_docker.docker_available()
    assert result["available"] is False
    assert "not found" in result["reason"]
