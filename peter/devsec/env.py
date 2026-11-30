"""Local dev-environment management (PETER 4.0, Phase 7, Part 3 section G,
item 46 / Phase 7 tooling).

Detects installed toolchains (Python, Node.js, Java, Git, Docker) and
reports their versions. Detection only: this module NEVER installs,
upgrades, removes or configures anything. All subprocess calls use
explicit argv lists — never ``shell=True`` — with a timeout, and every
failure is reported as "not installed / not responding" rather than
raising.

Authorised use only: inspect the user's own machine, with the user's
approval for that use.
"""

from __future__ import annotations

import shutil
import subprocess
import sys

_TIMEOUT_S = 10

# Tool name -> argv used to ask it for its version. Only these exact
# commands are ever run; nothing else is executed.
_TOOL_COMMANDS = {
    "python": [sys.executable, "--version"],
    "node": ["node", "--version"],
    "java": ["java", "-version"],
    "git": ["git", "--version"],
    "docker": ["docker", "--version"],
    "npm": ["npm", "--version"],
    "pip": [sys.executable, "-m", "pip", "--version"],
}


def detect_tool(name: str) -> dict:
    """Detect one toolchain and report its version.

    Returns ``{"tool": ..., "installed": True, "version": ...}`` or
    ``{"tool": ..., "installed": False, "reason": ...}``. Never raises
    and never installs anything.
    """
    if name not in _TOOL_COMMANDS:
        return {"tool": name, "installed": False,
                "reason": f"unsupported tool: {name!r}; supported: {', '.join(_TOOL_COMMANDS)}"}
    argv = list(_TOOL_COMMANDS[name])
    if argv[0] != sys.executable and shutil.which(argv[0]) is None:
        return {"tool": name, "installed": False, "reason": f"{argv[0]} not found on PATH"}
    try:
        proc = subprocess.run(
            argv, capture_output=True, text=True, timeout=_TIMEOUT_S
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"tool": name, "installed": False, "reason": f"did not respond: {exc}"}
    output = (proc.stdout or proc.stderr or "").strip()
    first_line = output.splitlines()[0].strip() if output else ""
    if proc.returncode != 0 and not first_line:
        return {"tool": name, "installed": False,
                "reason": f"version check failed (exit {proc.returncode})"}
    return {"tool": name, "installed": True, "version": first_line, "argv": argv}


def detect_toolchains() -> dict:
    """Detect every supported toolchain and return a report dict.

    Returns ``{"ok": True, "tools": {name: detect_tool(...)}}``. The
    current Python is always reported (it is the interpreter running
    this code); the rest depend on PATH.
    """
    return {
        "ok": True,
        "python_version": sys.version.split()[0],
        "tools": {name: detect_tool(name) for name in _TOOL_COMMANDS},
    }


def report() -> dict:
    """One-line-per-tool human-readable summary of :func:`detect_toolchains`.

    Returns ``{"ok": True, "lines": [...], "tools": {...}}``.
    """
    detected = detect_toolchains()
    lines = [f"Python (running): {detected['python_version']}"]
    for name, info in detected["tools"].items():
        if info["installed"]:
            lines.append(f"{name}: {info['version']}")
        else:
            lines.append(f"{name}: not installed ({info['reason']})")
    return {"ok": True, "lines": lines, "tools": detected["tools"]}
