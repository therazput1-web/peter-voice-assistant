# Plugin manifest specification

> PETER 4.0, Phase 7 prep (1G.1 / AD.4). Plugin API version **1**.
> The normative implementation is `peter/plugins/manifest.py`
> (`validate_manifest` / `load_manifest`); if this document and the
> code ever disagree, the code wins and this document must be fixed.

## File

A plugin directory must contain a file named `plugin.json` at its
root: UTF-8, a single JSON object. A missing file, unreadable file
or invalid JSON refuses the plugin (`ManifestError`).

## Top-level fields

| Field | Required | Type | Rules |
|---|---|---|---|
| `name` | yes | string | `^[a-z][a-z0-9_-]{0,63}$` — lowercase, starts with a letter. Becomes the installed directory name. |
| `version` | yes | string | Strict semver `MAJOR.MINOR.PATCH` (see below). |
| `api_version` | yes | integer | Must equal `1` (`SUPPORTED_API_VERSION`). Any other value refuses the plugin. |
| `description` | yes | string | Non-empty, at most 500 characters. |
| `author` | no | string | Free text. Not verified — anyone can claim any name. |
| `entry_point` | yes | string | Relative `.py` path inside the plugin directory (no `..`, no absolute path). |
| `min_peter_version` | no | string | Strict semver. Default `"0.0.0"` (any Peter). |
| `max_peter_version` | no | string | Strict semver. Default: no upper bound. |
| `permissions` | yes | object | See below. May be `{}` (no capabilities). |
| `tools` | yes | array | Non-empty list of tool declarations (see below). |
| `signature` | no | object | HMAC-SHA256 signature (see below). Absent = unsigned plugin: installable from local, user-curated sources with a warning, never treated as verified. |

**Unknown fields are rejected** at every level (top-level,
permissions, filesystem entries, tools). A manifest with a typo is
invalid, never silently permissive.

**All validation errors are collected** and reported together in
`ManifestError.errors`, so an author can fix them in one pass.

## Version strings

A version is three non-negative integers separated by dots:

```
MAJOR.MINOR.PATCH        e.g. 1.2.3
```

Rejected: `v1.2.3` (no `v` prefix), `1.2` (must have three parts),
`1.2.3-beta` (no pre-release suffix), `01.2.3` (no leading zeroes),
`1.2.3+build` (no build metadata). Comparison is numeric per
component, left to right.

### Plugin versioning rules

- `PATCH` — bug fixes, no tool or permission changes.
- `MINOR` — new tools or new permissions, backwards compatible.
- `MAJOR` — breaking changes: removed or renamed tools, changed
  tool behaviour, removed permissions a user may rely on.

### Peter compatibility

The loader refuses a plugin when the running Peter version is
outside `[min_peter_version, max_peter_version]`:

- `min_peter_version` newer than the running Peter →
  `PluginLoadError` ("requires Peter >= X").
- `max_peter_version` older than the running Peter →
  `PluginLoadError` ("supports Peter up to X").
- `min_peter_version` must not be newer than `max_peter_version`
  (a manifest error).

`api_version` is separate from both: it is the version of the
plugin API the plugin was written against (currently `1`). A
future Peter that ships plugin API `2` will keep accepting
`api_version: 1` plugins or refuse them with a clear error — it
will never half-load one.

## Permissions object

```json
"permissions": {
  "filesystem": [{"path": "data", "access": "write"}],
  "network": ["api.example.com", "*.example.org"],
  "shell": false
}
```

All three keys are optional; omitting a key means "none" for
filesystem/network and `false` for shell. `{}` is a valid
permissions object: a plugin with no capabilities. The categories
are a fixed allow-list (`ALLOWED_PERMISSION_KEYS`:
`filesystem`, `network`, `shell`) — any other key is rejected as
an unknown permission.

### `filesystem`: array of `{path, access}`

| Field | Type | Rules |
|---|---|---|
| `path` | string | Non-empty, **relative** to the plugin's own directory; no `..`, no absolute path, not `.` (the whole plugin directory — declare the specific subdirectory). May name a file (`data/out.txt`) or a directory (`data`). A path declared twice is rejected. |
| `access` | string | `"read"` or `"write"`. `"write"` implies read of the same path. |

Semantics (enforced by `peter.plugins.sandbox.PluginSandbox`):

- A path is resolved — symlinks included — and must fall inside a
  declared scope. A path outside every scope is refused.
- A `read` scope refuses writes; a `write` scope allows both.
- Nothing outside the plugin directory can ever be declared:
  there is no syntax for an absolute path or a `..` escape.
- The scope is a boundary, not a prefix match on the raw string:
  declaring `data` does not grant `database/`.

### `network`: array of hostnames

Each entry is either an exact hostname (`api.example.com`) or a
wildcard suffix (`*.example.org`, matching subdomains only — the
bare domain `example.org` is **not** covered by `*.example.org`).
A wildcard must name a domain: `*.com` is rejected as too broad.
A host declared twice (case-insensitively) is rejected. Entries
are matched case-insensitively; a trailing dot is ignored.

Semantics (enforced by `PluginSandbox.fetch`):

- The host of every fetched URL is checked **before any socket is
  opened**. An undeclared host produces no network traffic.
- Only `http` and `https` URLs are allowed.
- Responses are capped at 5 MiB (`MAX_FETCH_BYTES`).
- An empty list means no network access at all.

### `shell`: boolean

Default `false`. When `true`, the plugin may run commands through
`api.run_command(argv)` only: an explicit argument list, `shell`
never enabled, a minimal environment, a 30-second default timeout.
When `false`, any shell attempt is refused.

## Tools array

```json
"tools": [
  {"name": "greet", "description": "Greet someone by name."}
]
```

| Field | Type | Rules |
|---|---|---|
| `name` | string | A valid Python identifier (`^[A-Za-z_][A-Za-z0-9_]*$`), unique within the manifest. |
| `description` | string | Non-empty. Shown to users and to the model when it picks tools. |

The list must be non-empty. At load time the tools the plugin
registers through `api.tool(...)` must match this list **exactly**:
an extra registered tool or a missing declared tool refuses the
whole plugin. Only declared tools are ever callable
(`LoadedPlugin.call_tool` raises `KeyError` for anything else).

## Signature object

```json
"signature": {
  "algorithm": "hmac-sha256",
  "key_id": "default",
  "value": "<64 lowercase hex chars>",
  "files": [{"path": "hello.py", "sha256": "<64 hex chars>"}]
}
```

| Field | Type | Rules |
|---|---|---|
| `algorithm` | string | Must be `"hmac-sha256"` — the only algorithm in 4.1. |
| `key_id` | string | Non-empty key identifier (letters, digits, `.`, `_`, `-`; up to 128 chars). Names a key in the verifier's keyring; it does not prove who the author is. |
| `value` | string | 64 lowercase hex characters: HMAC-SHA256 of the canonical payload — the manifest without the `signature` field, plus the sorted file-hash list. |
| `files` | array | SHA-256 of every file in the plugin directory except `plugin.json` itself and `__pycache__`. Each entry is `{"path": <relative path>, "sha256": <64 hex>}`. |

The signature is validated for shape by `validate_manifest`
(malformed shape = `ManifestError`); the HMAC itself is verified
by `peter.plugins.signing.verify_plugin` / `verify_plugin_zip`.

**Trust model (normative summary; the full statement is in
`peter/plugins/signing.py` and the developer guide §9):** the key
is a shared secret held in a keyring file outside the repo
(`~/.peter/plugin-keys.json`, mode 0600). A valid signature proves
the manifest and the files are byte-identical to what the holder
of that key signed — integrity + origin (key holder) only. It
does not prove the plugin is safe, and `author` remains unverified
free text. Verification statuses: `verified`, `unsigned`,
`unknown-key` (key id not in the keyring), `unverifiable`
(signed, no keys configured), `tampered` (HMAC mismatch or files
differ from the signed list — install and load are refused),
`invalid` (malformed signature object). File hashes are checked
at install time and by `plugin verify`; load-time verification
checks the manifest HMAC only, because a plugin legitimately
writes state into its own directory at runtime.

## Example

```json
{
  "name": "hello-world",
  "version": "1.0.0",
  "api_version": 1,
  "description": "Sample plugin: greets a person by name and keeps a greeting count in its own data directory.",
  "author": "Alex (fictional sample author)",
  "entry_point": "hello.py",
  "min_peter_version": "3.8.0",
  "permissions": {
    "filesystem": [{"path": "data", "access": "write"}],
    "network": [],
    "shell": false
  },
  "tools": [
    {"name": "greet", "description": "Greet someone by name and record the greeting count."},
    {"name": "greeting_count", "description": "Return how many greetings this plugin has recorded."}
  ]
}
```

The bundled sample at `peter/plugins/examples/hello-world/` carries
exactly this manifest.

## Error taxonomy

| Error | When |
|---|---|
| `ManifestError` | `plugin.json` missing, not JSON, or failing any rule above. `.errors` lists every problem found. |
| `PluginLoadError` | Manifest valid but the plugin cannot run: version range excludes the running Peter, entry point missing, no `register(api)`, registered tools ≠ declared tools, **or a tampered signature** (manifest HMAC mismatch). |
| `SandboxViolationError` | A plugin file fails the load-time static scan (undeclared capability use). The scan covers **every** `.py` file in the package, not just the entry point, and also refuses `ctypes` and dynamic-code builtins (`eval` / `exec` / `__import__` / `compile`). `.findings` lists each finding. |
| `PermissionDeniedError` | A runtime operation outside the declared permissions. `.action` / `.target` / `.reason` name the refusal; it is also recorded in the denial log. |
| `PluginInstallError` | Install refused: source is not a plugin, name already installed, **downgrade** (older version over a newer one), unsafe zip archive (path escape / too many files / too large), version incompatible with the running Peter, static-scan findings, dangerous permissions (marketplace, unless explicitly allowed), or validation failed — including a **tampered signature** (manifest or file mismatch). Nothing is copied on failure; when an overwrite install fails after the old version was moved aside, the old version is restored (rollback). |
| `SigningError` | Signing failed: bad key/key id, unreadable manifest or keyring. |
