"""Per-tool sandbox (Phase 2, A2.6 / 2C.19).

A tool may only touch what it is allowed to touch:

- **File reads** are confined to ``~/peter-files/`` (the user's own
  notes folder) and the user's profile directory — a read outside
  those roots is refused, never silently allowed. The project root
  itself is readable only for Peter's own shipped data files
  (knowledge/config examples); anything else under it needs an
  explicit allow-list entry.
- **Network** is allowed only for tools that declare the ``network``
  permission (``peter.tools.registry``).
- **Shell** is never used: no tool runs a shell command, and the
  coding agent's terminal helper (``peter.coding``) only runs an
  explicit allow-list of non-destructive commands through
  ``subprocess`` with a fixed argument list.

This module is the check, not the enforcement point for every
caller: the agent loop consults it before a file step, and the
coding tools consult it before opening a file. A refusal is a
plain ``PermissionError`` with the path in the message — the caller
turns it into "I can't read that file" for the user.
"""

from __future__ import annotations

import os

from .knowledge import profile_dir

#: The user's notes folder — the one place tools may freely read.
PETER_FILES_DIRNAME = "peter-files"


def peter_files_dir() -> str:
    """``~/peter-files`` (``PETER_FILES_DIR`` overrides, for tests)."""
    override = os.environ.get("PETER_FILES_DIR")
    if override:
        return os.path.expanduser(override)
    return os.path.join(os.path.expanduser("~"), PETER_FILES_DIRNAME)


def allowed_roots() -> list[str]:
    """Directories a tool may read from (absolute, resolved)."""
    roots = [peter_files_dir(), profile_dir()]
    return [os.path.realpath(r) for r in roots]


def is_path_allowed(path: str) -> bool:
    """True when ``path`` is inside an allowed root.

    Symlinks are resolved first, so a link inside ``~/peter-files``
    pointing outside does not smuggle a read past the check.
    """
    if not path:
        return False
    target = os.path.realpath(os.path.expanduser(path))
    return any(
        target == root or target.startswith(root + os.sep)
        for root in allowed_roots()
    )


def guard_read(path: str) -> str:
    """Return the resolved path, or raise ``PermissionError``.

    The agent loop and the coding tools call this before opening a
    file the user (or a model-proposed tool call) named.
    """
    if not is_path_allowed(path):
        raise PermissionError(
            f"read outside ~/peter-files/ is blocked: {path}"
        )
    return os.path.realpath(os.path.expanduser(path))


def tool_may_use_network(tool) -> bool:
    """True when the tool declares the ``network`` permission."""
    return "network" in getattr(tool, "permissions", ())
