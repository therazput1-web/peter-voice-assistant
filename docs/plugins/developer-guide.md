# Plugin developer guide

> PETER 4.0, Phase 7 (1G.1 / AD.4 / AD.5 / 3H.58 / G24) + PETER 4.1
> P7 (items 148–150). Status: the manifest, loader, sandbox,
> testing harness, enable/disable state, version update checks,
> local marketplace, agent-loop wiring and plugin CLI are
> implemented and tested, and plugins are now **signed and
> verified** (HMAC-SHA256, §9) with subprocess fault isolation
> for tool calls (§3). There is **no hosted marketplace** (the
> marketplace is a local directory of plugin packages).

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

1. **Load-time static scan** — before the plugin is imported, **every
   `.py` file in the plugin** is parsed and checked for direct
   capability use: importing `socket`/`urllib`/`requests` without a
   network permission, `subprocess` without `"shell": true`, calling
   bare `open()` without any filesystem permission, importing
   `ctypes`, or calling a dynamic-code builtin (`eval` / `exec` /
   `__import__` / `compile`) refuses the plugin. (Only the entry
   point used to be scanned; a helper module loaded with
   `importlib` could previously slip past it — the install path
   now scans the whole package, and the scan never imports or
   executes plugin code.) Declared capabilities pass the scan; the
   runtime checks below still bound them to the declared scope.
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
process boundary. What *is* process-level now is **fault
isolation**: `PluginLoader.call_tool_isolated()` runs a tool in a
separate process (`peter.plugins.runner`) with its own memory, a
timeout and resource limits, so a crashing or hanging plugin dies
alone and cannot mutate Peter's in-memory state. That runner is
not a security boundary against a deliberately malicious plugin —
the child runs as the same OS user and can read what that user can
read. Do not install plugins from authors you do not trust, and do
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
   range, static scan of the **whole package** (every `.py`
   file, never executed), **signature verification** (manifest HMAC
   plus on-disk file hashes; a tampered signed plugin is refused
   before anything is copied, an unsigned plugin installs with a
   warning) — **before anything is copied**. A bad plugin never
   lands in the plugins directory. Zip archives are extracted only
   after Zip Slip and size checks, and installing an older version
   over a newer one is refused (a downgrade must be an explicit
   remove-then-install).
2. The candidate is copied into `plugins/<name>/`.
3. The installed copy is loaded from its new location, so the
   plugin Peter runs is exactly the copy on disk.
4. Installing a name that already exists is refused unless
   `overwrite=True`. When overwriting, the old version is moved
   aside first: if copying or loading the new version fails, the
   old version is restored (rollback) — a failed install never
   leaves a broken or missing plugin behind. A failed
   verification of the new version likewise leaves the old
   version untouched, because verification runs before anything
   is copied.
5. Strict signing is opt-in: `loader.install(..., require_signed=True)`
   or `plugin install --require-signed` refuses unsigned,
   unverifiable and unknown-key plugins; tampered plugins are
   refused whether or not strict signing is on.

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
  is refused at load time with a clear error, and the marketplace
  lists it as `incompatible` (with the reason) instead of
  `available`.
- `api_version` is the plugin API version, not your plugin's
  version. It stays `1` until Peter ships a new plugin API.
- Permission declarations are tightened: permission categories
  come from a fixed allow-list (`filesystem`, `network`, `shell`)
  and anything else is rejected; a filesystem path or network
  host declared twice is rejected; a network wildcard must name
  a domain (`*.example.org` — `*.com` is refused as too broad);
  and a filesystem path of `.` (the whole plugin directory) is
  refused — declare the specific subdirectory instead.

## 7. What Phase 7 still needs

- **Hosted marketplace** (3H.58): the Phase 7 marketplace is a local
  directory of plugin packages (`peter.plugins.marketplace`) — list,
  inspect, install, with signature status shown per package and
  tampered packages un-installable. Since PETER 5.0 Phase 6
  (item 6.5) listing also reports version compatibility
  (`incompatible` instead of `available`), whole-package scan
  findings (`unsafe`), and dangerous permissions
  (`shell: true`, network wildcards); installing from the
  marketplace refuses incompatible and unsafe packages, refuses
  dangerous permissions unless explicitly allowed
  (`allow_dangerous=True` / `--allow-dangerous`), and rolls a
  failed replacement back to the installed version. Discovery,
  search, ratings and remote downloads do not exist, and must
  not exist until a public-key signature scheme lands (below).
- **Signing / verification**: implemented in 4.1 P7 (§9) as
  HMAC-SHA256 over the manifest + SHA-256 of every plugin file,
  with a keyring file outside the repo. What it does **not** do:
  prove who the author is (`author` is still free text), prove the
  plugin is safe (permissions + sandbox still apply to signed
  plugins), or support third-party authors verifying without
  sharing the secret key — that needs Ed25519 (public-key)
  signatures, which the manifest layout is ready for but which
  are not implemented.
- **Community process** (AD.6): submission review is manual (the
  maintainer reviews the code); the code of conduct
  (`CODE_OF_CONDUCT.md`) and security policy (`SECURITY.md`) now
  cover reporting a malicious plugin.
- **Process-level isolation**: fault isolation exists
  (`peter.plugins.runner`, §3) — crash/hang/memory separation
  with no shared state. OS-level confinement against a
  deliberately malicious plugin (seccomp / namespaces / a
  sandboxed user) does not exist and is not claimed.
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

## 9. Signing and verifying plugins

A plugin's manifest may carry a `signature` object
(`peter.plugins.signing`, HMAC-SHA256, stdlib only — no new
dependency):

```json
"signature": {
  "algorithm": "hmac-sha256",
  "key_id": "default",
  "value": "<64 lowercase hex chars>",
  "files": [{"path": "hello.py", "sha256": "<64 hex chars>"}]
}
```

The signature covers the manifest (without the `signature` field)
**and** the SHA-256 of every file in the plugin directory. A valid
signature proves the manifest and the files are byte-identical to
what the holder of the signing key signed.

**Trust model — read this before relying on a signature:**

- Keys live in a **keyring file** outside the repo, by default
  `~/.peter/plugin-keys.json` (mode 0600):
  `{"keys": {"<key-id>": "<64 hex chars>"}}`. The file is created
  only by the explicit `plugin gen-key` command; a key value is
  never printed or logged, only the key id.
- The local marketplace is curated by the user: the user (or a
  maintainer they trust) signs a plugin, and Peter verifies it
  against the keyring.
- The signing key is a **shared secret** — whoever holds it can
  sign, and anyone holding the same key can verify. `key_id`
  names a key in the verifier's keyring; it does **not** prove who
  the author is, and `author` in the manifest is still free text
  anyone can claim.
- A signature does **not** prove the plugin is safe. It proves
  integrity + origin (holder of the key) only. Signed plugins go
  through the same permission declarations and sandbox scan as
  unsigned ones.

**When verification runs, and what happens:**

| Situation | Install | Load |
|---|---|---|
| Signature verifies | installs, `signature_status: verified` | loads |
| No signature | installs **with a warning** — local, user-curated sources only | loads with a warning |
| No signature, strict signing on (`--require-signed`) | **refused** | **refused** |
| Signature present, key not in the keyring | installs with a warning (`unknown-key`) | loads with a warning |
| Signature present, no keys configured | installs with a warning (`unverifiable`) | loads with a warning |
| Signature does not verify (`tampered`) | **refused** — nothing is copied | **refused** |

Load-time verification checks the manifest HMAC only. File hashes
are checked at install time (and by `plugin verify`), not on every
load — a plugin legitimately writes state into its own directory
at runtime (the hello-world sample writes `data/count.txt`), which
changes its files after install. Re-run `plugin verify` (or
reinstall) to re-check the files.

**Commands:**

```bash
python main.py plugin gen-key --keyring ~/.peter/plugin-keys.json
python main.py plugin sign ./my-plugin --keyring ~/.peter/plugin-keys.json
python main.py plugin verify ./my-plugin --keyring ~/.peter/plugin-keys.json
python main.py plugin verify ./my-plugin.zip --keyring ~/.peter/plugin-keys.json
```

The marketplace lists each package's `signature_status`
(`verified` / `unsigned` / `tampered` / `unknown-key` /
`unverifiable`), its version compatibility (`compatible`, with a
reason when `incompatible`), its whole-package scan findings
(`scan_findings`; a package with findings is listed `unsafe`),
and its dangerous permissions (`dangerous_permissions`: shell
access, network wildcards). Tampered, incompatible and unsafe
packages are listed but can never be installed, and a package
with dangerous permissions installs only with an explicit
allowance (`install_from_marketplace(..., allow_dangerous=True)`
or `plugin install-marketplace ... --allow-dangerous`). To verify a plugin without a keyring, pass no
`--keyring` — a signed plugin then reports `unverifiable`
instead of `verified`, which is the honest answer.

## 10. Publishing a plugin (PETER 4.1 P8, item 172)

Publishing means packaging a plugin directory into a **signed,
distributable `.zip`** that another Peter user can drop into their
local marketplace directory and install. There is **no hosted
marketplace** — distribution is a file you hand to someone (a
shared folder, a cloned repo, a USB stick), and the signature is
what lets the recipient check it arrived unchanged.

```bash
# 1. Make a signing key once (kept in a keyring file, mode 0600,
#    never printed, never committed).
python main.py plugin gen-key --keyring ~/.peter/plugin-keys.json

# 2. Package + sign. The source directory is NOT modified: the
#    signature is written into a temp copy, which is then zipped.
python main.py plugin publish ./my-plugin \
    --keyring ~/.peter/plugin-keys.json \
    --output ./my-plugin-1.0.0.zip [--overwrite]
# Published my-plugin v1.0.0 to ./my-plugin-1.0.0.zip
#   (signed with key 'default', self-verified; 2 file(s)).

# 3. Anyone with the key can verify the package without installing it.
python main.py plugin verify ./my-plugin-1.0.0.zip \
    --keyring ~/.peter/plugin-keys.json
# ./my-plugin-1.0.0.zip: signature verified (key default) — ...

# 4. Share the zip: drop it in a marketplace directory and install
#    from there, exactly like any other marketplace package.
python main.py plugin list --marketplace ~/shared-plugins
python main.py plugin install-marketplace my-plugin --marketplace ~/shared-plugins
```

**What the zip contains:** a one-level `<name>/` wrapper directory
holding `plugin.json` (with the `signature` object added), the
entry-point file, and every other file in the plugin directory
(`__pycache__` excluded). The default output name is
`<name>-<version>.zip` in the current directory when `--output` is
omitted; an existing file is refused unless `--overwrite` is passed.

**What publish guarantees, and what it does not:**

- The zip is **self-verified before it is handed out**: after
  zipping, `publish_plugin()` re-verifies the archive under the
  signing key, and refuses to return a package that does not verify.
  A package that fails verification after sharing (a byte changed
  in transit) reports `tampered` on `plugin verify` and can never
  be installed — the loader refuses it before copying anything.
- A signature proves **integrity + origin** (the holder of the
  signing key signed these exact files). It does **not** prove the
  plugin is safe: a signed plugin goes through the same manifest,
  version-range and sandbox checks as an unsigned one, and the
  recipient still has to trust the key holder. `author` in the
  manifest is free text and is not authenticated by the signature.
- Publishing does **not** submit the plugin anywhere: there is no
  hosted store to submit to, no review queue, and no external
  developer programme yet (item 160 is blocked on real people).
  The two bundled examples (`peter/plugins/examples/notes/` and
  `peter/plugins/examples/calculator/`) are the reference packages
  for this flow — see `tests/test_p8_publish.py`, which publishes
  both, verifies the zips, installs them from a marketplace
  directory, and proves a tampered zip is refused.

**Python API** (`peter.plugins.marketplace`):

```python
from peter.plugins.marketplace import publish_plugin

package = publish_plugin("./my-plugin", "./my-plugin-1.0.0.zip",
                         key, "default")
# {"name": ..., "version": ..., "key_id": "default",
#  "path": "./my-plugin-1.0.0.zip", "files": [...],
#  "signature_status": "verified"}
```
