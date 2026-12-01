# Plugin developer guide

> PETER 4.0, Phase 7 (1G.1 / AD.4 / AD.5 / 3H.58 / G24). Status: the
> manifest, loader, sandbox, testing harness, enable/disable state,
> version update checks, local marketplace, agent-loop wiring and
> plugin CLI are implemented and tested. There is **no hosted
> marketplace** (the marketplace is a local directory of plugin
> packages) and plugins are **not signed or verified** — see
> [What Phase 7 still needs](#what-phase-7-still-needs).

A Peter plugin is a directory inside Peter's `plugins/` directory with
two required parts:

```
my-plugin/
├── plugin.json      # the manifest: identity, tools, permissions
└── main.py          # the entry point: register(api)
```

The sample plugin at `peter/plugins/examples/hello-world/` is the
smallest working example. Copy it, rename it, and change the tools —
or scaffold a starter with `peter.plugins.scaffold_plugin()`.

## 1. The manifest

`plugin.json` is the plugin's contract. See
[manifest-spec.md](manifest-spec.md) for the exact schema; the short
version:

```json
{
  "name": "my-plugin",
  "version": "1.0.0",
  "api_version": 1,
  "description": "What this plugin does, in one sentence.",
  "author": "Alex",
  "entry_point": "main.py",
  "min_peter_version": "3.8.0",
  "permissions": {
    "filesystem": [{"path": "data", "access": "write"}],
    "network": ["api.example.com"],
    "shell": false
  },
  "tools": [
    {"name": "my_tool", "description": "What my_tool does."}
  ]
}
```

Rules that bite new authors most often:

- `name` is lowercase kebab-case and becomes the directory name.
- `version` is strict `MAJOR.MINOR.PATCH` — no `v` prefix, no
  `-beta` suffix.
- `api_version` must be `1` (the only version this Peter supports).
- Unknown fields are **rejected**, not ignored — a typo like
  `"netwrok"` fails validation instead of silently meaning "no
  network limit".
- `tools` must be non-empty, names unique and valid Python
  identifiers.

## 2. The entry point

The entry point must define `register(api)` and nothing else is
required. `api` is a `PluginAPI` — the only I/O surface a plugin
ever gets:

```python
def register(api):
    @api.tool("my_tool", "What my_tool does.")
    def my_tool(args):
        api.write_text("data/note.txt", "hello")
        return {"message": "done"}
```

- Tools are functions taking one argument, a `dict` of arguments,
  and returning anything JSON-friendly (dict, str, number, list).
- The tools registered **must exactly match** the tools declared in
  `plugin.json`. Registering an extra tool, or forgetting a declared
  one, refuses the whole plugin at load time.
- Tool names are the only names Peter will ever call. A helper
  function in your module is never callable from outside.

## 3. The permissions model

A plugin may **only** use the permissions it declared. There are
three kinds:

| Permission | Declared as | What it allows |
|---|---|---|
| Filesystem | `{"path": "data", "access": "read"}` / `"write"` | Read/write inside the named path, **relative to the plugin's own directory**. `"write"` implies read of the same path. |
| Network | `["api.example.com", "*.example.org"]` | Fetching from exactly those hosts (or subdomains of a `*.domain` entry). Nothing else. |
| Shell | `"shell": true` | Running commands as an explicit argument list (never through a shell). |

Everything else is refused:

- **Filesystem**: paths are resolved (symlinks included) and must
  fall inside a declared scope. `../plugin.json`, `/etc/passwd` and
  any absolute path outside the plugin directory are refused, and
  the refusal is logged. A read-only scope refuses writes.
- **Network**: the host is checked **before any socket is opened**,
  so an undeclared host produces no network traffic at all. Only
  `http`/`https` URLs are allowed; responses are capped at 5 MiB.
- **Shell**: refused outright unless `"shell": true`. When allowed,
  commands run with `shell=False` and a minimal environment, so no
  shell injection is possible through this API.

### How enforcement works

1. **Load-time static scan** — before the plugin is imported, its
   source is parsed and checked for direct capability use:
   importing `socket`/`urllib`/`requests` without a network
   permission, `subprocess` without `"shell": true`, or calling bare
   `open()` without any filesystem permission refuses the plugin.
   Declared capabilities pass the scan; the runtime checks below
   still bound them to the declared scope.
2. **Runtime capability checks** — every I/O operation goes through
   the `api` object (`api.read_text`, `api.write_text`,
   `api.fetch`, `api.run_command`, ...). Each call re-checks the
   permission and raises `PermissionDeniedError` on violation.
   Every refusal is recorded in the denial log
   (`loader.denials`, also visible as `plugin.api.denials`).

### Honest limit

This is **cooperative, capability-based sandboxing inside Peter's
own process** — it is not OS-level isolation. A plugin that
deliberately bypasses the `api` object (for example by reaching for
`builtins.open` after passing the static scan) is not stopped by a
process boundary. Full subprocess isolation is Phase 7 remaining
work. Do not install plugins from authors you do not trust, and do
not claim this sandbox stops a deliberately malicious plugin.

## 4. Installing and removing plugins

Install and remove are functions in `peter.plugins.loader`, not just
documentation:

```python
from peter.plugins import PluginLoader

loader = PluginLoader("plugins")          # or the default plugins dir

plugin = loader.install("path/to/my-plugin")   # directory ...
plugin = loader.install("my-plugin.zip")       # ... or a .zip archive
loader.call_tool("my-plugin", "my_tool", {"name": "Alex"})

loader.remove("my-plugin")   # unload + delete the directory
```

**Install flow:**

1. The candidate is validated first — manifest, Peter version
   range, static scan — **before anything is copied**. A bad plugin
   never lands in the plugins directory.
2. The candidate is copied into `plugins/<name>/`.
3. The installed copy is loaded from its new location, so the
   plugin Peter runs is exactly the copy on disk.
4. Installing a name that already exists is refused unless
   `overwrite=True`.

**Remove flow:**

1. The plugin is unloaded (its module is dropped from
   `sys.modules`).
2. Its directory is deleted.
3. Removing a plugin that is not installed returns `False` and
   does nothing.

**Discovery and loading:**

```python
loader.discover()          # installed plugin directories
loader.load("my-plugin")   # load one (validates + scans + registers)
loader.load_all()          # load everything; a broken plugin is
                           # skipped and recorded in loader.load_errors,
                           # it never takes down the rest of Peter
loader.unload("my-plugin")
```

## 5. Testing your plugin

Use `peter.plugins.testing.PluginTestHarness` — it builds a
throwaway plugins directory, loads your plugin through the **real**
loader (so validation, version checks and the static scan all run
for real), and gives you helpers to assert denials and fake the
network:

```python
from peter.plugins.testing import PluginTestHarness

def test_my_plugin(tmp_path):
    with PluginTestHarness(tmp_path) as harness:
        plugin = harness.load_plugin_from_source(
            "my-plugin",
            {
                "name": "my-plugin",
                "version": "1.0.0",
                "api_version": 1,
                "description": "Does a thing.",
                "entry_point": "main.py",
                "permissions": {
                    "filesystem": [{"path": "data", "access": "write"}],
                    "network": ["api.example.com"],
                    "shell": False,
                },
                "tools": [{"name": "my_tool", "description": "Does a thing."}],
            },
            code='def register(api):\n    @api.tool("my_tool", "Does a thing.")\n    def my_tool(args):\n        return {"ok": True}\n',
        )
        assert harness.run_tool(plugin, "my_tool") == {"ok": True}

        # Undeclared filesystem access must be refused:
        harness.assert_denied(lambda: plugin.api.read_text("../plugin.json"))
        assert harness.denials[0]["action"] == "filesystem read"

        # Declared network, faked — no real traffic:
        with harness.stub_urlopen({"https://api.example.com/v1": b"stubbed"}):
            body = plugin.api.fetch("https://api.example.com/v1")
        assert body == b"stubbed"
```

Also load the bundled sample in your tests — it is a real plugin,
not a mock:

```python
plugin = harness.load_example("hello-world")
assert harness.run_tool(plugin, "greet", {"name": "Alex"}) == {
    "message": "Hello, Alex!", "greeting_number": 1,
}
```

The plugin system's own suite, `tests/test_plugins.py`, covers:
valid/invalid manifests, version mismatches, undeclared filesystem
and network access, shell refusal, the static scan, tool/manifest
mismatches, `load_all` resilience, and the install/remove flow
(including install from a `.zip` and refusal of an invalid plugin).
Run it with:

```
python -m pytest tests/test_plugins.py -q
```

## 6. Versioning

- Bump `version` on every release: `PATCH` for fixes,
  `MINOR` for new tools or permissions (backwards compatible),
  `MAJOR` for breaking changes (removed/renamed tools).
- Set `min_peter_version` to the oldest Peter your plugin works
  with, and `max_peter_version` only when you know a future Peter
  will break it. A plugin whose range excludes the running Peter
  is refused at load time with a clear error.
- `api_version` is the plugin API version, not your plugin's
  version. It stays `1` until Peter ships a new plugin API.

## 7. What Phase 7 still needs

- **Hosted marketplace** (3H.58): the Phase 7 marketplace is a local
  directory of plugin packages (`peter.plugins.marketplace`) — list,
  inspect, install. Discovery, search, ratings and remote downloads
  do not exist, and must not exist until plugins are signed (below).
- **Signing / verification**: plugins are not signed and their
  authors are not verified. Anyone can write a manifest claiming
  any name or author. Only install plugins from sources you trust.
- **Community process** (AD.6): submission review is manual (the
  maintainer reviews the code); the code of conduct
  (`CODE_OF_CONDUCT.md`) and security policy (`SECURITY.md`) now
  cover reporting a malicious plugin.
- **Process-level isolation**: running plugins in a separate
  process with no direct access to Peter's memory (see the
  honest limit in §3). The sandbox is cooperative, in-process
  isolation — state that honestly everywhere.
- **Permission prompts**: asking the user to approve a plugin's
  permissions at install time, instead of the manifest being the
  only record.
- **Hot reload / updates**: updating an installed plugin in place
  and reloading it without restarting Peter. Update *checks*
  (`plugin check-updates --index FILE`) exist; applying an update
  is an explicit `plugin install --overwrite`, which re-validates
  the new version before copying anything.

## 8. Using plugins from the agent loop

Enabled plugins become agent-loop tools named
`plugin:<plugin-name>:<tool>` (`peter.plugins.agent.plugin_tools`).
They are declared `write`, so the agent loop asks the user to
confirm before running one. Manage them by voice ("list plugins",
"enable plugin hello-world", "disable plugin hello-world",
"install plugin from <path>", "remove plugin hello-world") or
with the CLI:

```bash
python main.py plugin list
python main.py plugin enable hello-world
python main.py plugin disable hello-world
python main.py plugin install ./my-plugin
python main.py plugin install-marketplace hello-world --marketplace ./marketplace
python main.py plugin remove hello-world
python main.py plugin check-updates --index versions.json
python main.py plugin test ./my-plugin
python main.py plugin scaffold ./my-plugin --name my-plugin
```

Enable/disable state lives in `~/.peter/plugins-state.json` (never
in the repo). A disabled plugin is never loaded and its tools are
never callable.
