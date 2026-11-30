"""Built-in declarative tools (Phase 1, F1.10).

Importing this package registers every tool module below. Keep the
list explicit: a tool exists only when its file is imported here.
"""

from __future__ import annotations

from . import about_user, date, hello, introduce, joke, stop, time, weather, wiki  # noqa: F401

from .registry import Tool, all_tools, get_tool, register

__all__ = ["Tool", "all_tools", "get_tool", "register"]
