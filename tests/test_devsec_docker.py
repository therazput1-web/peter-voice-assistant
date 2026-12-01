"""Tests for peter.devsec.docker (Phase 7, item 55).

Parsing uses fixture files in pytest tmp dirs. CLI listing is tested
with monkeypatched subprocess/shutil only — no real Docker needed and
no container is ever started or stopped.
"""

from __future__ import annotations

import subprocess

from peter.devsec import docker as devsec_docker

DOCKERFILE = """# Sample Dockerfile for Alex's app
FROM python:3.12-slim AS base
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
EXPOSE 8000 8001
HEALTHCHECK CMD curl -f http://localhost:8000/ || exit 1
USER appuser
CMD ["python", "app.py"]
"""

COMPOSE = """services:
  web:
    image: alex-app:latest
    container_name: alex-web
    ports:
      - "8000:8000"
      - "8001:8001"
  db:
    image: postgres:16
    ports:
      - "5432:5432"
"""


def test_parse_dockerfile(tmp_path) -> None:
    target = tmp_path / "Dockerfile"
    target.write_text(DOCKERFILE, encoding="utf-8")
    result = devsec_docker.parse_dockerfile(target)
    assert result["ok"] is True
    assert result["base_images"] == ["python:3.12-slim"]
    assert result["stages"] == [{"image": "python:3.12-slim", "stage": "base"}]
    assert result["exposed_ports"] == ["8000", "8001"]
    assert result["instruction_counts"]["COPY"] == 2
    assert result["instruction_counts"]["RUN"] == 1
    assert result["user"] == "appuser"
    assert result["runs_as_root"] is False
    assert result["has_healthcheck"] is True
    assert result["has_cmd"] is True


def test_parse_dockerfile_defaults_to_root(tmp_path) -> None:
    target = tmp_path / "Dockerfile"
    target.write_text("FROM alpine:3.20\nRUN echo hi\n", encoding="utf-8")
    result = devsec_docker.parse_dockerfile(target)
    assert result["ok"] is True
    assert result["user"] is None
    assert result["runs_as_root"] is True
    assert result["has_healthcheck"] is False


def test_parse_compose_extracts_services(tmp_path) -> None:
    target = tmp_path / "docker-compose.yml"
    target.write_text(COMPOSE, encoding="utf-8")
    result = devsec_docker.parse_compose(target)
    assert result["ok"] is True
    assert result["services"]["web"]["image"] == "alex-app:latest"
    assert result["services"]["web"]["container_name"] == "alex-web"
    assert result["services"]["web"]["ports"] == ["8000:8000", "8001:8001"]
    assert result["services"]["db"]["image"] == "postgres:16"
    assert result["services"]["db"]["ports"] == ["5432:5432"]


def test_parse_functions_reject_bad_paths(tmp_path) -> None:
    assert devsec_docker.parse_dockerfile(tmp_path / "missing")["ok"] is False
    assert devsec_docker.parse_compose(tmp_path / "missing")["ok"] is False


def test_docker_unavailable_when_cli_missing(monkeypatch) -> None:
    monkeypatch.setattr(devsec_docker.shutil, "which", lambda _: None)
    available = devsec_docker.docker_available()
    assert available == {"available": False, "reason": "docker CLI not found on PATH"}
    assert devsec_docker.list_images()["available"] is False
    assert devsec_docker.list_containers()["available"] is False


def _fake_run_factory(stdout: str):
    def _fake_run(argv, **kwargs):
        assert argv[0] == "/usr/bin/docker"
        assert "shell" not in kwargs  # explicit argv only, never shell=True
        return subprocess.CompletedProcess(argv, 0, stdout=stdout, stderr="")
    return _fake_run


def test_list_images_with_fake_docker(monkeypatch) -> None:
    monkeypatch.setattr(devsec_docker.shutil, "which", lambda _: "/usr/bin/docker")
    monkeypatch.setattr(
        devsec_docker.subprocess, "run",
        _fake_run_factory("alex-app|latest|abc123|120MB\npostgres|16|def456|400MB\n"),
    )
    result = devsec_docker.list_images()
    assert result["ok"] is True
    assert result["images"][0] == {
        "repository": "alex-app", "tag": "latest", "image_id": "abc123", "size": "120MB",
    }
    assert len(result["images"]) == 2


def test_list_containers_with_fake_docker(monkeypatch) -> None:
    monkeypatch.setattr(devsec_docker.shutil, "which", lambda _: "/usr/bin/docker")
    monkeypatch.setattr(
        devsec_docker.subprocess, "run",
        _fake_run_factory("abc123|alex-app:latest|Up 2 hours|alex-web\n"),
    )
    result = devsec_docker.list_containers()
    assert result["ok"] is True
    assert result["containers"][0]["names"] == "alex-web"
    assert result["containers"][0]["status"] == "Up 2 hours"


def test_docker_available_reports_real_state() -> None:
    # No assertion on presence — Docker may or may not exist here —
    # but the shape must always be well-formed.
    result = devsec_docker.docker_available()
    assert isinstance(result["available"], bool)
    if result["available"]:
        assert result["version"]
    else:
        assert result["reason"]
