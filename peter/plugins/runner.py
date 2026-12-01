"""Subprocess plugin runner (PETER 4.1, P7 — item 150).

Runs one plugin tool in a **separate process** so a plugin fault
cannot take Peter down:

* the child loads the plugin through the normal loader (manifest
  validation, version check, signature check, static sandbox scan,
  sandbox API) and calls the one tool;
* arguments go in as JSON on stdin, the result comes back as JSON
  on stdout — the parent and the child share **no memory**;
* the parent enforces a timeout and kills the child when it
  expires, so a hung plugin cannot hang Peter;
* on POSIX the child runs under resource limits (CPU time and
  address space) set in ``preexec_fn``;
* the child environment is scrubbed to a minimal allowlist, and
  bytecode writing is disabled so running a plugin never creates
  ``__pycache__`` inside the plugin directory.

What this **is**: real process-level *fault* isolation — a plugin
that crashes (``SystemExit``, ``os._exit``, a segfault), loops
forever, or exhausts memory dies alone; a plugin cannot mutate
Peter's in-memory state, because there is no shared state at all
(filesystem state is still shared through the disk, by design:
the sandbox API writes files the parent can see afterwards).

What this **is not**: a security boundary against a deliberately
malicious plugin. The child runs as the same OS user as Peter, so
it can read any file that user can read and make any network
connection the machine allows. Stopping that needs OS-level
confinement (seccomp / namespaces / a sandboxed user / AppArmor),
which this VM does not provide and this module does not claim.
The cooperative in-process sandbox
(:mod:`peter.plugins.sandbox`) remains the permission model; this
runner is the fault-isolation layer on top of it. Do not install
plugins from authors you do not trust.

Usage (parent side)::

    from peter.plugins.runner import run_tool_isolated

    result = run_tool_isolated(plugin_dir, "greet", {"name": "Alex"})

The child is this module itself, run as ``python -m
peter.plugins.runner <plugin-dir> <tool-name>`` with the JSON
arguments on stdin. It is not meant to be invoked by hand.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

logger = logging.getLogger("peter.plugins.runner")

DEFAULT_ISOLATED_TIMEOUT_SECONDS = 30.0
# POSIX resource limits for the child (best effort; ignored where
# the `resource` module is unavailable, e.g. Windows).
CHILD_CPU_SECONDS = 120
CHILD_MAX_ADDRESS_SPACE_BYTES = 512 * 1024 * 1024  # 512 MiB
# Bytes of child stderr kept in the error message — enough to see
# the traceback, not enough to flood a log.
MAX_STDERR_TAIL = 4000


class IsolatedRunError(RuntimeError):
    """The isolated child failed (crash, bad output, or a tool error)."""


class IsolatedRunTimeout(TimeoutError):
    """The isolated child did not finish within the timeout."""


def _child_preexec() -> None:
    """Apply POSIX resource limits to the child process (best effort)."""
    try:
        import resource
    except ImportError:  # pragma: no cover - non-POSIX platforms
        return
    try:
        resource.setrlimit(resource.RLIMIT_CPU, (CHILD_CPU_SECONDS, CHILD_CPU_SECONDS))
        resource.setrlimit(
            resource.RLIMIT_AS,
            (CHILD_MAX_ADDRESS_SPACE_BYTES, CHILD_MAX_ADDRESS_SPACE_BYTES),
        )
    except (ValueError, OSError):
        pass  # limits are best effort; the timeout still bounds the run


def _child_env() -> dict[str, str]:
    """Minimal environment for the child.

    The child must be able to import the ``peter`` package, so the
    repo root (the parent of the ``peter`` package directory) is
    put on ``PYTHONPATH`` explicitly — the child's working directory
    is not relied on for imports.
    """
    env: dict[str, str] = {"PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1"}
    for key in ("PATH", "SYSTEMROOT", "HOME", "LANG", "LC_ALL"):
        value = os.environ.get(key)
        if value:
            env[key] = value
    repo_root = str(Path(__file__).resolve().parent.parent.parent)
    existing = os.environ.get("PYTHONPATH", "")
    env["PYTHONPATH"] = repo_root + (os.pathsep + existing if existing else "")
    return env


def run_tool_isolated(
    plugin_dir: str | Path,
    tool_name: str,
    args: dict[str, Any] | None = None,
    *,
    timeout: float = DEFAULT_ISOLATED_TIMEOUT_SECONDS,
    peter_version: str | None = None,
    trusted_keys: dict[str, bytes] | None = None,
) -> Any:
    """Run one plugin tool in a separate process and return its result.

    The plugin is loaded from *plugin_dir* in the child (full
    validation, signature check against *trusted_keys*, static
    scan, sandbox). *args* and the result must be JSON-serializable
    — a result that is not is an :class:`IsolatedRunError`, not a
    silent ``str()`` coercion. A child that does not finish within
    *timeout* seconds is killed and raises
    :class:`IsolatedRunTimeout`. A child that exits non-zero, or
    whose tool raises, raises :class:`IsolatedRunError` carrying
    the tail of the child's stderr.
    """
    plugin_dir = Path(plugin_dir)
    if not plugin_dir.is_dir():
        raise IsolatedRunError(f"plugin directory not found: {plugin_dir}")
    try:
        stdin_payload = json.dumps(dict(args or {}))
    except (TypeError, ValueError) as exc:
        raise IsolatedRunError(f"isolated tool arguments are not JSON-serializable: {exc}") from exc
    command = [
        sys.executable,
        "-m",
        "peter.plugins.runner",
        str(plugin_dir),
        tool_name,
    ]
    if peter_version is not None:
        command += ["--peter-version", peter_version]
    if trusted_keys is not None:
        command += ["--trusted-keys", json.dumps(
            {key_id: key.hex() for key_id, key in trusted_keys.items()}
        )]
    try:
        completed = subprocess.run(
            command,
            input=stdin_payload,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=_child_env(),
            preexec_fn=_child_preexec if os.name == "posix" else None,
        )
    except subprocess.TimeoutExpired as exc:
        raise IsolatedRunTimeout(
            f"isolated run of {plugin_dir.name}:{tool_name} timed out "
            f"after {timeout}s — child killed"
        ) from exc
    except OSError as exc:
        raise IsolatedRunError(f"could not start isolated plugin runner: {exc}") from exc
    if completed.returncode != 0:
        tail = (completed.stderr or "").strip()[-MAX_STDERR_TAIL:]
        raise IsolatedRunError(
            f"isolated run of {plugin_dir.name}:{tool_name} failed "
            f"(exit {completed.returncode})"
            + (f": {tail}" if tail else "")
        )
    try:
        envelope = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        tail = (completed.stderr or "").strip()[-MAX_STDERR_TAIL:]
        raise IsolatedRunError(
            f"isolated run of {plugin_dir.name}:{tool_name} returned "
            f"unparsable output: {exc}" + (f" (stderr: {tail})" if tail else "")
        ) from exc
    if not isinstance(envelope, dict) or "ok" not in envelope:
        raise IsolatedRunError(
            f"isolated run of {plugin_dir.name}:{tool_name} returned "
            f"a malformed envelope: {completed.stdout[:200]!r}"
        )
    if not envelope["ok"]:
        raise IsolatedRunError(
            f"isolated run of {plugin_dir.name}:{tool_name} failed: "
            f"{envelope.get('error', 'unknown error')}"
        )
    return envelope.get("result")


def _child_main(argv: list[str]) -> int:
    """Child entry point: load the plugin, call the tool, print JSON.

    Reads JSON arguments from stdin and writes exactly one JSON
    envelope to stdout: ``{"ok": true, "result": ...}`` or
    ``{"ok": false, "error": "..."}``. Diagnostics go to stderr
    only, so stdout stays parseable. Exit code 0 on a clean run
    (even when the tool itself raised — that is in the envelope);
    non-zero only when the child could not run at all.
    """
    import argparse

    parser = argparse.ArgumentParser(prog="peter.plugins.runner")
    parser.add_argument("plugin_dir")
    parser.add_argument("tool_name")
    parser.add_argument("--peter-version", default=None)
    parser.add_argument("--trusted-keys", default=None)
    parsed = parser.parse_args(argv)
    try:
        raw_args = sys.stdin.read()
        args = json.loads(raw_args) if raw_args.strip() else {}
        if not isinstance(args, dict):
            raise ValueError("tool arguments must be a JSON object")
    except (json.JSONDecodeError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": f"bad tool arguments: {exc}"}))
        return 0
    trusted_keys: dict[str, bytes] | None = None
    if parsed.trusted_keys:
        try:
            trusted_keys = {
                key_id: bytes.fromhex(value)
                for key_id, value in json.loads(parsed.trusted_keys).items()
            }
        except (ValueError, TypeError, AttributeError) as exc:
            print(json.dumps({"ok": False, "error": f"bad trusted keys: {exc}"}))
            return 0
    # Local import: the parent passes the key hex on the command
    # line of its own child only — never logged, never persisted.
    from peter import __version__ as peter_version_default
    from peter.plugins.loader import load_plugin

    try:
        plugin = load_plugin(
            parsed.plugin_dir,
            peter_version=parsed.peter_version or peter_version_default,
            trusted_keys=trusted_keys,
        )
        result = plugin.call_tool(parsed.tool_name, args)
    except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: the child must report ANY plugin failure as an envelope, never crash without one
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}))
        return 0
    try:
        print(json.dumps({"ok": True, "result": result}))
    except (TypeError, ValueError) as exc:
        print(json.dumps(
            {"ok": False, "error": f"tool result is not JSON-serializable: {exc}"}
        ))
    return 0


if __name__ == "__main__":
    sys.exit(_child_main(sys.argv[1:]))
