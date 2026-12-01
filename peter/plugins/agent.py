"""Plugin tools for the agent loop (PETER 4.0, Phase 7 — 1G.1 / 3H.58).

Enabled plugins become callable tools of the agent loop through
:func:`plugin_tools`: one :class:`peter.tools.registry.Tool` per
declared plugin tool, named ``plugin:<plugin-name>:<tool>`` so a
plugin tool can never collide with (or shadow) a built-in tool.
Every plugin tool is declared ``write`` — the agent loop asks the
user to confirm before running it, because a plugin is third-party
code and its effects are not Peter's own. The sandbox still
enforces the plugin's declared permissions at call time, and a
disabled plugin contributes no tools at all.

Loading is lazy and failure-isolated: :func:`load_enabled_plugins`
loads each enabled plugin and collects failures in
``loader.load_errors`` instead of raising, so one broken plugin
never takes down the loop.
"""

from __future__ import annotations

from typing import Any

from .loader import PluginLoader
from .state import is_enabled


def load_enabled_plugins(loader: PluginLoader | None = None,
                         *, state_path=None) -> PluginLoader:
    """Load every *enabled* discovered plugin; failures are collected.

    Returns the loader (``loader.loaded`` holds what loaded,
    ``loader.load_errors`` what did not). Disabled plugins are not
    even attempted.
    """
    loader = loader or PluginLoader()
    for plugin_dir in loader.discover():
        if not is_enabled(plugin_dir.name, state_path):
            # A plugin disabled since it was loaded stops contributing
            # tools immediately; its files stay installed.
            loader.unload(plugin_dir.name)
            continue
        try:
            loader.load(plugin_dir.name)
        except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: a plugin's load runs arbitrary third-party code; one broken plugin must not stop the rest
            loader.load_errors[plugin_dir.name] = str(exc)
    return loader


def plugin_tools(loader: PluginLoader | None = None,
                 *, state_path=None) -> list:
    """Agent-loop tools for every loaded, enabled plugin.

    Callers pass the result into ``AgentLoop(tools=[...built-ins...,
    ...plugin_tools()])``. A plugin whose tools were already loaded
    by a previous call is reused, not reloaded.
    """
    # Local import: peter.tools imports peter.plugins (the management
    # tools), so a top-level import here would be circular.
    from ..tools.registry import Tool

    loader = load_enabled_plugins(loader, state_path=state_path)
    tools: list[Tool] = []
    for plugin in loader.loaded.values():
        for tool_name in sorted(plugin.tools):
            full_name = f"plugin:{plugin.name}:{tool_name}"
            description = next(
                (t.description for t in plugin.manifest.tools
                 if t.name == tool_name),
                f"Plugin tool {tool_name} from {plugin.name}.",
            )

            def _handler(ctx, query, _plugin=plugin, _tool=tool_name):
                # Plugin tools receive the query text as their single
                # argument; structured calls go through
                # PluginLoader.call_tool directly (CLI / API).
                try:
                    result = _plugin.call_tool(
                        _tool, {"query": query} if query else {})
                except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: a plugin tool is arbitrary third-party code; its failure is a spoken error, not a crash
                    ctx.say(f"Plugin {_plugin.name} tool {_tool} failed: {exc}")
                    return
                ctx.say(str(result))

            tools.append(Tool(
                name=full_name,
                description=f"[plugin {plugin.name} v{plugin.version}] {description}",
                keywords=(tool_name, full_name, plugin.name),
                examples=(tool_name,),
                permissions=("read", "write"),
                handler=_handler,
            ))
    return tools


def plugin_status(loader: PluginLoader | None = None,
                  *, state_path=None) -> list[dict[str, Any]]:
    """One status row per discovered plugin (installed/enabled/loaded)."""
    loader = loader or PluginLoader()
    rows = []
    for plugin_dir in loader.discover():
        name = plugin_dir.name
        rows.append({
            "name": name,
            "enabled": is_enabled(name, state_path),
            "loaded": name in loader.loaded,
            "load_error": loader.load_errors.get(name),
        })
    return rows
