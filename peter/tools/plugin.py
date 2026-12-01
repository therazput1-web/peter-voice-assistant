"""Tools: plugins — list / enable / disable / install / remove (Phase 7).

``plugins`` (read) lists installed plugins with their enabled/loaded
state. ``plugin_manage`` (write — the agent loop confirms before
running it) enables, disables, installs from a local path, or
removes a plugin. Installation always goes through the loader's
validation (manifest, Peter version range, static sandbox scan);
a refused plugin is reported, never installed.
"""

from __future__ import annotations

import re

from ..plugins.agent import load_enabled_plugins, plugin_status
from ..plugins.loader import (
    PluginInstallError,
    PluginLoadError,
    PluginLoader,
)
from ..plugins.state import set_enabled
from .registry import Tool, register


def _plugins_handler(ctx, query):
    loader = PluginLoader()
    load_enabled_plugins(loader)
    rows = plugin_status(loader)
    if not rows:
        ctx.say("No plugins installed. Install one with: "
                "plugin install <path to a plugin directory or zip>.")
        return
    lines = []
    for row in rows:
        state = "enabled" if row["enabled"] else "disabled"
        loaded = "loaded" if row["loaded"] else (
            f"failed to load: {row['load_error']}" if row["load_error"]
            else "not loaded")
        lines.append(f"{row['name']}: {state}, {loaded}")
    ctx.say("Plugins:\n" + "\n".join(lines))


def _manage_handler(ctx, query):
    low = (query or "").strip().lower()
    loader = PluginLoader()
    enable = re.search(r"enable plugin ([a-z][a-z0-9_-]*)", low)
    disable = re.search(r"disable plugin ([a-z][a-z0-9_-]*)", low)
    remove = re.search(r"remove plugin ([a-z][a-z0-9_-]*)", low)
    install = re.search(r"install plugin from (.+)$", low)
    if enable:
        name = enable.group(1)
        if not loader.is_installed(name):
            ctx.say(f"Plugin {name!r} is not installed.")
            return
        set_enabled(name, True)
        ctx.say(f"Plugin {name!r} enabled.")
        return
    if disable:
        name = disable.group(1)
        if not loader.is_installed(name):
            ctx.say(f"Plugin {name!r} is not installed.")
            return
        set_enabled(name, False)
        ctx.say(f"Plugin {name!r} disabled. Its tools will not run "
                "until you enable it again.")
        return
    if remove:
        name = remove.group(1)
        if loader.remove(name):
            from ..plugins.state import forget

            forget(name)
            ctx.say(f"Removed plugin {name!r}.")
        else:
            ctx.say(f"Plugin {name!r} is not installed.")
        return
    if install:
        source = install.group(1).strip().strip("'\"")
        try:
            plugin = loader.install(source)
        except (PluginInstallError, PluginLoadError) as exc:
            ctx.say(f"Install refused: {exc}")
            return
        ctx.say(f"Installed {plugin.name} v{plugin.version} "
                f"({len(plugin.tools)} tool(s)).")
        return
    ctx.say("Plugin management: say 'enable plugin <name>', "
            "'disable plugin <name>', 'install plugin from <path>', "
            "or 'remove plugin <name>'. (List them with 'list plugins'.)")


TOOL = register(
    Tool(
        name="plugins",
        description="List installed plugins and whether each is enabled and loaded",
        keywords=("list plugins", "my plugins", "installed plugins",
                  "plugin status"),
        examples=("list plugins",),
        permissions=("read",),
        handler=_plugins_handler,
    )
)

TOOL_MANAGE = register(
    Tool(
        name="plugin_manage",
        description="Enable, disable, install or remove a plugin",
        keywords=("enable plugin", "disable plugin", "install plugin",
                  "remove plugin"),
        examples=("enable plugin hello-world", "disable plugin hello-world"),
        permissions=("read", "write"),
        handler=_manage_handler,
    )
)

__all__ = ["TOOL", "TOOL_MANAGE"]
