"""Per-user local profiles (Phase 1, F1.4 / D2–D3).

Peter is a multi-user product: every user's personal data (name,
contacts, memory, schedules, keys) lives in their own local profile
directory, never in the repo and never shared between users.

Layout::

    ~/.peter/profile/            the default (first) profile
    ~/.peter/profiles/<name>/    additional named profiles

``PETER_PROFILE_DIR`` overrides the location entirely (used by tests).
``python main.py --profile <name>`` selects a named profile for a run;
``python main.py setup [--profile <name>]`` creates one.
"""

from __future__ import annotations

import os
import re

from .knowledge import profile_dir as _knowledge_profile_dir

#: Directory holding all named profiles.
PROFILES_ROOT_ENV = "PETER_PROFILES_DIR"


def profiles_root() -> str:
    """``~/.peter/profiles`` (``PETER_PROFILES_DIR`` overrides)."""
    override = os.environ.get(PROFILES_ROOT_ENV)
    if override:
        return os.path.expanduser(override)
    return os.path.join(os.path.expanduser("~"), ".peter", "profiles")


def slugify(name: str) -> str:
    """Filesystem-safe profile name (lowercase, [a-z0-9_-])."""
    slug = re.sub(r"[^a-z0-9_-]+", "-", (name or "").strip().lower())
    return slug.strip("-") or "user"


def profile_dir(name: str | None = None) -> str:
    """Directory for a profile: named, ``PETER_PROFILE_DIR``, or default."""
    if name:
        return os.path.join(profiles_root(), slugify(name))
    return _knowledge_profile_dir()


def list_profiles() -> list[str]:
    """Names of the profiles present on this device."""
    found: list[str] = []
    default = _knowledge_profile_dir()
    if os.path.isdir(default):
        found.append("default")
    root = profiles_root()
    if os.path.isdir(root):
        for entry in sorted(os.listdir(root)):
            if os.path.isdir(os.path.join(root, entry)):
                found.append(entry)
    return found
