"""GitHub repo analysis and PR review scaffolding (PETER 4.0, Phase 7,
Part 3 section G, items 51-52).

Analyses a LOCAL repo directory only: file counts, languages, test
coverage presence, and dependency lists. Produces a review checklist.
Read-only: nothing here writes, commits, pushes, or calls any API.
There is no network access in this module at all.

Authorised use only: analyse repos the user owns or has permission to
review, with the user's approval for that use.
"""

from __future__ import annotations

import re
from pathlib import Path

MAX_FILES = 20_000
MAX_FILE_BYTES = 5_000_000

_SKIP_DIRS = {
    ".git", "__pycache__", ".venv", "venv", "node_modules", ".tox",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", "dist", "build",
    ".eggs", "htmlcov", ".coverage",
}

_EXT_LANGUAGE = {
    ".py": "Python", ".js": "JavaScript", ".ts": "TypeScript",
    ".java": "Java", ".cpp": "C++", ".c": "C", ".h": "C/C++ header",
    ".cs": "C#", ".go": "Go", ".rs": "Rust", ".rb": "Ruby",
    ".php": "PHP", ".html": "HTML", ".css": "CSS", ".md": "Markdown",
    ".json": "JSON", ".yaml": "YAML", ".yml": "YAML", ".toml": "TOML",
    ".sh": "Shell", ".kt": "Kotlin", ".swift": "Swift",
}

_DEP_FILES = (
    "requirements.txt", "requirements-dev.txt", "pyproject.toml",
    "setup.py", "package.json", "package-lock.json", "go.mod",
    "Cargo.toml", "Gemfile", "pom.xml", "build.gradle",
)

_COVERAGE_MARKERS = (
    ".coveragerc", "coverage.xml", ".coverage", "htmlcov",
    "pytest.ini", "tox.ini", "setup.cfg",
)

_REQ_LINE_RE = re.compile(r"^\s*([A-Za-z0-9_.\-]+)\s*(.*)$")


def _iter_files(root: Path):
    """Yield files under ``root``, skipping vendored/cache dirs."""
    count = 0
    for path in sorted(root.rglob("*")):
        if count >= MAX_FILES:
            break
        if path.is_dir():
            continue
        if any(part in _SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        count += 1
        yield path


def _parse_requirements(text: str) -> list[str]:
    deps = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(("#", "-")):
            continue
        match = _REQ_LINE_RE.match(line)
        if match:
            deps.append(match.group(1))
    return deps


def _parse_pyproject_deps(text: str) -> list[str]:
    """Best-effort dependency names from a pyproject.toml (no TOML parser)."""
    deps: list[str] = []
    in_deps = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("dependencies") and "=" in stripped and "[" in stripped:
            in_deps = True
            continue
        if in_deps:
            if stripped.startswith("]"):
                in_deps = False
                continue
            quoted = re.findall(r'"([^"]+)"', stripped)
            for item in quoted:
                name = re.split(r"[<>=!~\s;\[]", item, maxsplit=1)[0].strip()
                if name:
                    deps.append(name)
    return deps


def _parse_package_json(text: str) -> list[str]:
    import json

    try:
        data = json.loads(text)
    except ValueError:
        return []
    deps: list[str] = []
    if isinstance(data, dict):
        for section in ("dependencies", "devDependencies"):
            section_data = data.get(section)
            if isinstance(section_data, dict):
                deps.extend(sorted(section_data))
    return deps


def analyse_repo(path: str | Path) -> dict:
    """Analyse a local repo directory and return a summary dict.

    Returns ``{"ok": True, ...}`` with file/language counts, total
    lines of code (text files under the size cap), test presence,
    dependency files and dependency names, and coverage markers found.
    Returns ``{"ok": False, "error": ...}`` for a missing or non-
    directory path. Read-only; symlinks are not followed.
    """
    try:
        root = Path(path)
    except (TypeError, ValueError) as exc:
        return {"ok": False, "error": f"invalid path: {exc}"}
    if not root.exists():
        return {"ok": False, "error": f"path does not exist: {root}"}
    if not root.is_dir():
        return {"ok": False, "error": f"path is not a directory: {root}"}
    by_language: dict[str, int] = {}
    by_extension: dict[str, int] = {}
    total_files = 0
    total_lines = 0
    truncated = False
    test_files = 0
    dep_files_found: list[str] = []
    dependencies: list[str] = []
    markers_found: list[str] = []
    for item in _DEP_FILES:
        if (root / item).is_file():
            dep_files_found.append(item)
    for item in _COVERAGE_MARKERS:
        if (root / item).exists():
            markers_found.append(item)
    has_tests_dir = (root / "tests").is_dir() or (root / "test").is_dir()
    for file_path in _iter_files(root):
        total_files += 1
        if total_files >= MAX_FILES:
            truncated = True
        ext = file_path.suffix.lower()
        by_extension[ext or "(no extension)"] = by_extension.get(ext or "(no extension)", 0) + 1
        language = _EXT_LANGUAGE.get(ext, "Other")
        by_language[language] = by_language.get(language, 0) + 1
        name = file_path.name
        if name.startswith("test_") or name.endswith("_test.py") or "_test." in name:
            test_files += 1
        is_dep_file = name in (
            "requirements.txt", "requirements-dev.txt", "pyproject.toml", "package.json",
        )
        if file_path.stat().st_size <= MAX_FILE_BYTES and (ext in _EXT_LANGUAGE or is_dep_file):
            try:
                text = file_path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if ext in _EXT_LANGUAGE:
                total_lines += len(text.splitlines())
            if name in ("requirements.txt", "requirements-dev.txt"):
                dependencies.extend(_parse_requirements(text))
            elif name == "pyproject.toml":
                dependencies.extend(_parse_pyproject_deps(text))
            elif name == "package.json":
                dependencies.extend(_parse_package_json(text))
    seen: set[str] = set()
    unique_deps: list[str] = []
    for d in dependencies:
        if d not in seen:
            seen.add(d)
            unique_deps.append(d)
    return {
        "ok": True,
        "path": str(root),
        "total_files": total_files,
        "truncated": truncated,
        "total_lines": total_lines,
        "by_language": dict(sorted(by_language.items(), key=lambda kv: -kv[1])),
        "by_extension": dict(sorted(by_extension.items(), key=lambda kv: -kv[1])),
        "test_files": test_files,
        "has_tests_dir": has_tests_dir,
        "has_tests": test_files > 0 or has_tests_dir,
        "dependency_files": dep_files_found,
        "dependencies": unique_deps,
        "coverage_markers": markers_found,
        "has_readme": (root / "README.md").is_file() or (root / "README").is_file(),
        "has_license": (root / "LICENSE").is_file() or (root / "LICENSE.md").is_file(),
    }


def review_checklist(analysis: dict) -> dict:
    """Build a PR-review checklist from an :func:`analyse_repo` result.

    Each item is ``{"item": ..., "status": "pass"|"warn"|"info",
    "detail": ...}``. This is a checklist for a human reviewer — it
    does not approve or reject anything on its own.
    """
    if not isinstance(analysis, dict) or not analysis.get("ok"):
        return {"ok": False, "error": "analysis must be a successful analyse_repo() result"}
    items: list[dict] = []
    items.append({
        "item": "Tests present",
        "status": "pass" if analysis["has_tests"] else "warn",
        "detail": f"{analysis['test_files']} test file(s) found"
        + ("; tests/ directory present" if analysis["has_tests_dir"] else ""),
    })
    items.append({
        "item": "Coverage config present",
        "status": "pass" if analysis["coverage_markers"] else "info",
        "detail": ("found: " + ", ".join(analysis["coverage_markers"]))
        if analysis["coverage_markers"]
        else "no .coveragerc / coverage.xml / pytest config found — coverage is unmeasured",
    })
    items.append({
        "item": "Dependencies declared",
        "status": "pass" if analysis["dependency_files"] else "warn",
        "detail": ("declared in: " + ", ".join(analysis["dependency_files"]))
        if analysis["dependency_files"]
        else "no recognised dependency file found",
    })
    items.append({
        "item": "README present",
        "status": "pass" if analysis["has_readme"] else "warn",
        "detail": "README found" if analysis["has_readme"] else "no README found",
    })
    items.append({
        "item": "Licence present",
        "status": "pass" if analysis["has_license"] else "warn",
        "detail": "LICENCE file found" if analysis["has_license"] else "no LICENCE file found",
    })
    top = next(iter(analysis["by_language"]), None)
    items.append({
        "item": "Primary language identified",
        "status": "pass" if top else "info",
        "detail": f"primary language: {top}" if top else "no source files found",
    })
    if analysis["truncated"]:
        items.append({
            "item": "Analysis truncated",
            "status": "warn",
            "detail": f"file scan stopped at the {MAX_FILES}-file cap; counts are partial",
        })
    return {"ok": True, "path": analysis["path"], "items": items}
