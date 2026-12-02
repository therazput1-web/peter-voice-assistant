"""Docker / container management helpers (PETER 4.0, Phase 7, Part 3
section G, item 55).

Parses LOCAL Dockerfiles and compose files (read-only) and lists local
images/containers ONLY when the ``docker`` CLI exists. All subprocess
calls use explicit argv lists — never ``shell=True`` — with a timeout.
If Docker is absent, functions report ``"unavailable"`` cleanly
instead of failing.

Note on compose parsing: this is a small hand-rolled subset parser
(service names, images, ports, container names) because PyYAML is not
a Peter dependency. It is honest about that limit: complex compose
files (anchors, multi-line values, nested maps) are reported as
partially parsed. Nothing here starts, stops, builds or removes a
container — listing and parsing only.

Authorised use only: inspect the user's own local Docker setup, with
the user's approval for that use.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

MAX_BYTES = 2_000_000
_DOCKER_TIMEOUT_S = 15

_FROM_RE = re.compile(r"^FROM\s+(?P<image>\S+)(?:\s+AS\s+(?P<stage>\S+))?", re.I)
_EXPOSE_RE = re.compile(r"^EXPOSE\s+(?P<ports>.+)$", re.I)
_USER_RE = re.compile(r"^USER\s+(?P<user>\S+)", re.I)


def docker_available() -> dict:
    """Check whether the local ``docker`` CLI exists and responds.

    Returns ``{"available": True, "version": ...}`` or
    ``{"available": False, "reason": ...}``. Never raises.
    """
    exe = shutil.which("docker")
    if exe is None:
        return {"available": False, "reason": "docker CLI not found on PATH"}
    try:
        proc = subprocess.run(
            [exe, "--version"], capture_output=True, text=True, timeout=_DOCKER_TIMEOUT_S
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"available": False, "reason": f"docker CLI did not respond: {exc}"}
    if proc.returncode != 0:
        return {"available": False, "reason": f"docker --version failed: {proc.stderr.strip()}"}
    return {"available": True, "version": proc.stdout.strip()}


def _run_docker(args: list[str]) -> dict:
    available = docker_available()
    if not available["available"]:
        return {"ok": False, "available": False, "reason": available["reason"]}
    exe = shutil.which("docker")
    if exe is None:
        return {"ok": False, "available": True,
                "reason": "docker executable not found on PATH"}
    try:
        proc = subprocess.run(
            [exe, *args], capture_output=True, text=True, timeout=_DOCKER_TIMEOUT_S
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "available": True, "reason": f"docker command failed: {exc}"}
    if proc.returncode != 0:
        return {
            "ok": False, "available": True,
            "reason": f"docker {' '.join(args)} failed: {proc.stderr.strip()[:300]}",
        }
    return {"ok": True, "available": True, "output": proc.stdout}


def list_images() -> dict:
    """List local Docker images (``docker images``), if Docker exists.

    Returns ``{"ok": True, "images": [{"repository", "tag", "image_id",
    "size"}]}`` or ``{"ok": False, "available": False, "reason": ...}``
    when Docker is absent. Read-only.
    """
    result = _run_docker(["images", "--format", "{{.Repository}}|{{.Tag}}|{{.ID}}|{{.Size}}"])
    if not result["ok"]:
        return result
    images = []
    for line in result["output"].splitlines():
        parts = line.split("|")
        if len(parts) == 4:
            images.append({
                "repository": parts[0], "tag": parts[1],
                "image_id": parts[2], "size": parts[3],
            })
    return {"ok": True, "available": True, "images": images}


def list_containers(*, all_containers: bool = False) -> dict:
    """List local Docker containers (``docker ps``), if Docker exists.

    By default only running containers; pass ``all_containers=True``
    for ``docker ps -a``. Returns ``{"ok": True, "containers":
    [{"container_id", "image", "status", "names"}]}`` or an
    "unavailable" result when Docker is absent. Read-only.
    """
    args = ["ps", "--format", "{{.ID}}|{{.Image}}|{{.Status}}|{{.Names}}"]
    if all_containers:
        args.insert(1, "-a")
    result = _run_docker(args)
    if not result["ok"]:
        return result
    containers = []
    for line in result["output"].splitlines():
        parts = line.split("|")
        if len(parts) == 4:
            containers.append({
                "container_id": parts[0], "image": parts[1],
                "status": parts[2], "names": parts[3],
            })
    return {"ok": True, "available": True, "containers": containers}


def parse_dockerfile(path: str | Path) -> dict:
    """Parse a local Dockerfile and summarise it.

    Returns base images and build stages, exposed ports, counts of
    COPY/ADD/RUN instructions, the USER (and whether the image runs as
    root), and HEALTHCHECK presence. Read-only; the file is never
    executed or built.
    """
    try:
        target = Path(path)
    except (TypeError, ValueError) as exc:
        return {"ok": False, "error": f"invalid path: {exc}"}
    if not target.exists():
        return {"ok": False, "error": f"path does not exist: {target}"}
    if not target.is_file():
        return {"ok": False, "error": f"path is not a file: {target}"}
    try:
        if target.stat().st_size > MAX_BYTES:
            return {"ok": False, "error": "file over the size cap"}
        text = target.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return {"ok": False, "error": f"cannot read file: {exc}"}
    stages: list[dict] = []
    ports: list[str] = []
    counts = {"COPY": 0, "ADD": 0, "RUN": 0, "ENV": 0, "WORKDIR": 0}
    user: str | None = None
    has_healthcheck = False
    has_cmd = False
    has_entrypoint = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = _FROM_RE.match(line)
        if match:
            stages.append({"image": match.group("image"), "stage": match.group("stage")})
            continue
        match = _EXPOSE_RE.match(line)
        if match:
            ports.extend(p for p in match.group("ports").split() if p)
            continue
        match = _USER_RE.match(line)
        if match:
            user = match.group("user")
            continue
        upper = line.upper()
        if upper.startswith("HEALTHCHECK"):
            has_healthcheck = True
        elif upper.startswith("CMD"):
            has_cmd = True
        elif upper.startswith("ENTRYPOINT"):
            has_entrypoint = True
        for key in counts:
            if upper.startswith(key + " ") or upper.startswith(key + "\t"):
                counts[key] += 1
    return {
        "ok": True,
        "path": str(target),
        "stages": stages,
        "base_images": [s["image"] for s in stages],
        "exposed_ports": ports,
        "instruction_counts": counts,
        "user": user,
        "runs_as_root": user in (None, "root", "0"),
        "has_healthcheck": has_healthcheck,
        "has_cmd": has_cmd,
        "has_entrypoint": has_entrypoint,
    }


def parse_compose(path: str | Path) -> dict:
    """Parse a local docker-compose file (subset parser, no PyYAML).

    Extracts service names, images, container names and port mappings
    from the ``services:`` section. Returns ``{"ok": True, "services":
    {...}, "partial": bool}`` — ``partial`` is True when lines were
    seen that this subset parser does not understand (anchors,
    multi-line blocks, deep nesting), so callers do not mistake a
    partial parse for a complete one. Read-only.
    """
    try:
        target = Path(path)
    except (TypeError, ValueError) as exc:
        return {"ok": False, "error": f"invalid path: {exc}"}
    if not target.exists():
        return {"ok": False, "error": f"path does not exist: {target}"}
    if not target.is_file():
        return {"ok": False, "error": f"path is not a file: {target}"}
    try:
        if target.stat().st_size > MAX_BYTES:
            return {"ok": False, "error": "file over the size cap"}
        text = target.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return {"ok": False, "error": f"cannot read file: {exc}"}
    services: dict[str, dict] = {}
    in_services = False
    current: str | None = None
    current_key: str | None = None
    partial = False
    for raw in text.splitlines():
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        stripped = raw.strip()
        if indent == 0:
            if stripped.startswith("services:"):
                in_services = True
            else:
                in_services = False
            current = None
            current_key = None
            continue
        if not in_services:
            continue
        if "&" in stripped or stripped.startswith("*") or stripped.endswith(("|", ">")):
            partial = True
        if indent == 2 and stripped.endswith(":"):
            current = stripped[:-1].strip()
            if current:
                services.setdefault(current, {"image": None, "ports": [], "container_name": None})
            current_key = None
            continue
        if current is None:
            partial = True
            continue
        if indent == 4 and ":" in stripped:
            key, _, value = stripped.partition(":")
            key = key.strip()
            value = value.strip().strip("\"'")
            if key == "image":
                services[current]["image"] = value or None
            elif key == "container_name":
                services[current]["container_name"] = value or None
            current_key = key if key in ("ports", "environment", "volumes", "depends_on") else None
            continue
        if indent == 6 and stripped.startswith("- ") and current_key == "ports":
            port = stripped[2:].strip().strip("\"'")
            services[current]["ports"].append(port)
            continue
        if indent >= 4:
            partial = True
    return {
        "ok": True,
        "path": str(target),
        "services": services,
        "partial": partial,
        "note": "Subset parser (no PyYAML): service names, images, container names and ports only.",
    }
