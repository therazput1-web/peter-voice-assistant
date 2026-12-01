"""Plugin signing and verification (PETER 4.1, P7 — item 149).

A plugin's manifest may carry a ``signature`` object::

    "signature": {
      "algorithm": "hmac-sha256",
      "key_id": "default",
      "value": "<64 lowercase hex chars>",
      "files": [{"path": "hello.py", "sha256": "<64 hex>"}, ...]
    }

What the signature proves — and what it does not:

* The HMAC is computed over a canonical payload: the manifest
  **without** the ``signature`` field, plus the SHA-256 hash of
  every file in the plugin directory (except ``plugin.json`` itself
  and ``__pycache__``). A valid signature therefore proves the
  manifest *and* the file contents are byte-identical to what the
  holder of the signing key signed.
* Verification is HMAC-SHA256 (stdlib :mod:`hmac` / :mod:`hashlib`
  only — no new dependency). The signing key is a shared secret:
  whoever holds the key can sign, and anyone holding the same key
  can verify. There is no public-key / author-identity scheme yet —
  ``key_id`` names a key in the verifier's keyring, it does **not**
  prove who the author is, and ``author`` in the manifest is still
  free text anyone can claim. A future hosted marketplace wants
  Ed25519 (public-key) signatures; this module is deliberately
  shaped so the algorithm field can gain one without changing the
  manifest layout.
* The signature does **not** prove the plugin is safe, well
  written, or permission-minimal. It proves integrity + origin
  (holder of the key) only. The manifest permissions and the
  sandbox scan still apply to signed plugins exactly as they do
  to unsigned ones.

Trust model (who holds keys):

* Keys live in a **keyring file** outside the repo, by default
  ``~/.peter/plugin-keys.json`` (mode 0600), of the form
  ``{"keys": {"<key-id>": "<64 hex chars>"}}``. The file is never
  written by Peter except by the explicit ``plugin gen-key``
  command, and a key value is never printed or logged.
* The local marketplace is curated by the user: the user (or a
  maintainer they trust) signs a plugin with their key, and
  Peter verifies it against the keyring at install time.
* Unsigned plugins stay installable **only** from local,
  user-curated sources, with an honest warning — the signature
  is a trust signal, not a gate for local plugins. A plugin
  whose signature is present but **does not verify** (tampered)
  is refused at install and at load.

When verification runs:

* **Install time** (full check): the manifest HMAC *and* the
  on-disk file hashes are recomputed and compared with the signed
  list. A changed file or manifest is ``tampered`` and the
  install is refused.
* **Load time** (manifest check only): the manifest HMAC is
  recomputed. File hashes are *not* re-checked at load, because
  a plugin legitimately writes state into its own directory at
  runtime (e.g. the hello-world sample writes ``data/count.txt``),
  which would change its files after install. A post-install
  file change is therefore only caught by re-running
  ``plugin verify`` (or reinstalling). Making plugin code
  directories read-only with a separate state directory would
  enable load-time file checks — that is future work, not claimed
  here.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SIGNATURE_ALGORITHM = "hmac-sha256"
KEY_BYTES = 32  # 256-bit HMAC key
_KEY_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")

DEFAULT_KEYRING_PATH = Path.home() / ".peter" / "plugin-keys.json"

# Verification statuses returned by verify_*().
STATUS_VERIFIED = "verified"
STATUS_UNSIGNED = "unsigned"
STATUS_TAMPERED = "tampered"
STATUS_UNKNOWN_KEY = "unknown-key"
STATUS_UNVERIFIABLE = "unverifiable"  # signature present, no trusted keys configured
STATUS_INVALID = "invalid"  # signature object malformed (manifest validation should catch this first)


class SigningError(ValueError):
    """Raised when signing fails (bad key, unreadable plugin, ...)."""


@dataclass(frozen=True)
class SignatureVerification:
    """The outcome of verifying one plugin's signature."""

    status: str  # one of the STATUS_* constants
    key_id: str | None = None
    message: str = ""
    files: tuple[dict[str, str], ...] = field(default_factory=tuple)

    @property
    def verified(self) -> bool:
        return self.status == STATUS_VERIFIED

    @property
    def is_tampered(self) -> bool:
        return self.status == STATUS_TAMPERED


def generate_key() -> bytes:
    """Generate a fresh 256-bit HMAC signing key."""
    return secrets.token_bytes(KEY_BYTES)


def generate_key_hex() -> str:
    """Generate a fresh 256-bit HMAC signing key, hex-encoded."""
    return generate_key().hex()


def load_keyring(path: str | Path) -> dict[str, bytes]:
    """Load trusted signing keys from a keyring JSON file.

    Format: ``{"keys": {"<key-id>": "<64 hex chars>"}}``. Raises
    :class:`SigningError` when the file is missing, malformed, or
    holds a bad key. Returns ``{}`` only when the file exists and
    holds an empty ``"keys"`` object.
    """
    path = Path(path)
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SigningError(f"keyring not found or unreadable: {path}: {exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SigningError(f"keyring {path}: invalid JSON: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("keys"), dict):
        raise SigningError(
            f"keyring {path}: expected an object of the form "
            '{"keys": {"<key-id>": "<64 hex chars>"}}'
        )
    keys: dict[str, bytes] = {}
    for key_id, value in data["keys"].items():
        if not isinstance(key_id, str) or not _KEY_ID_RE.match(key_id):
            raise SigningError(f"keyring {path}: invalid key id {key_id!r}")
        if not isinstance(value, str) or not _HEX64_RE.match(value):
            raise SigningError(
                f"keyring {path}: key {key_id!r} must be 64 lowercase hex "
                "characters (32 bytes)"
            )
        keys[key_id] = bytes.fromhex(value)
    return keys


def save_keyring(path: str | Path, keys: dict[str, bytes]) -> Path:
    """Write *keys* to a keyring JSON file with mode 0600.

    Refuses to write a key whose id or value is malformed. Returns
    the path written. Key values are written to the file (that is
    the point of a keyring) but are never printed or logged.
    """
    path = Path(path)
    payload: dict[str, Any] = {"keys": {}}
    for key_id, key in keys.items():
        if not isinstance(key_id, str) or not _KEY_ID_RE.match(key_id):
            raise SigningError(f"invalid key id {key_id!r}")
        if not isinstance(key, (bytes, bytearray)) or len(key) != KEY_BYTES:
            raise SigningError(
                f"key {key_id!r} must be {KEY_BYTES} bytes"
            )
        payload["keys"][key_id] = bytes(key).hex()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass  # best effort on filesystems without POSIX modes
    return path


def hash_file_bytes(data: bytes) -> str:
    """SHA-256 hex digest of *data*."""
    return hashlib.sha256(data).hexdigest()


def hash_plugin_files(plugin_dir: str | Path) -> list[dict[str, str]]:
    """SHA-256 of every file in *plugin_dir*, sorted by relative path.

    ``plugin.json`` itself is excluded (it carries the signature),
    as is anything under ``__pycache__`` (bytecode is a build
    artefact, not plugin content).
    """
    plugin_dir = Path(plugin_dir)
    entries: list[dict[str, str]] = []
    for file_path in sorted(plugin_dir.rglob("*")):
        if not file_path.is_file():
            continue
        rel = file_path.relative_to(plugin_dir).as_posix()
        if rel == "plugin.json" or "__pycache__" in file_path.parts:
            continue
        entries.append({"path": rel, "sha256": hashlib.sha256(file_path.read_bytes()).hexdigest()})
    return entries


def _canonical_payload(manifest_data: dict[str, Any], files: list[dict[str, str]]) -> bytes:
    """Canonical bytes that a signature covers.

    The manifest without its ``signature`` field, plus the sorted
    file-hash list. ``sort_keys`` + fixed separators make the
    encoding deterministic across machines.
    """
    unsigned = {key: value for key, value in manifest_data.items() if key != "signature"}
    payload = {"manifest": unsigned, "files": sorted(files, key=lambda entry: entry["path"])}
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def compute_signature_value(
    manifest_data: dict[str, Any], files: list[dict[str, str]], key: bytes
) -> str:
    """HMAC-SHA256 hex of the canonical payload under *key*."""
    return hmac.new(key, _canonical_payload(manifest_data, files), hashlib.sha256).hexdigest()


def sign_plugin(
    plugin_dir: str | Path, key: bytes, key_id: str
) -> dict[str, Any]:
    """Sign the plugin in *plugin_dir* with *key* and store the signature.

    Reads ``plugin.json``, computes the file hashes, writes the
    ``signature`` object back into ``plugin.json`` (preserving every
    other field), and returns the signature object. Re-signing
    replaces a previous signature. Raises :class:`SigningError`
    when the plugin has no readable manifest or the key/id is bad.
    """
    if not isinstance(key_id, str) or not _KEY_ID_RE.match(key_id):
        raise SigningError(f"invalid key id {key_id!r}")
    if not isinstance(key, (bytes, bytearray)) or len(key) != KEY_BYTES:
        raise SigningError(f"signing key must be {KEY_BYTES} bytes")
    plugin_dir = Path(plugin_dir)
    manifest_path = plugin_dir / "plugin.json"
    try:
        manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SigningError(f"{manifest_path}: cannot read manifest: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise SigningError(f"{manifest_path}: invalid JSON: {exc}") from exc
    if not isinstance(manifest_data, dict):
        raise SigningError(f"{manifest_path}: manifest must be a JSON object")
    files = hash_plugin_files(plugin_dir)
    value = compute_signature_value(manifest_data, files, bytes(key))
    signature = {
        "algorithm": SIGNATURE_ALGORITHM,
        "key_id": key_id,
        "value": value,
        "files": files,
    }
    manifest_data["signature"] = signature
    manifest_path.write_text(
        json.dumps(manifest_data, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return signature


def _verify_signature_object(
    signature: Any,
    manifest_data: dict[str, Any],
    files: list[dict[str, str]],
    trusted_keys: dict[str, bytes] | None,
    *,
    check_files: bool,
) -> SignatureVerification:
    """Core verification once manifest + file list are in hand.

    When *check_files* is True, *files* is the freshly recomputed
    list and must equal the signed list; when False (load time),
    *files* is the signed list itself, so only the HMAC is checked.
    """
    if signature is None:
        return SignatureVerification(
            status=STATUS_UNSIGNED,
            message="plugin is not signed — installable only from a local, user-curated source",
        )
    if not isinstance(signature, dict):
        return SignatureVerification(status=STATUS_INVALID, message="signature must be an object")
    algorithm = signature.get("algorithm")
    key_id = signature.get("key_id")
    value = signature.get("value")
    signed_files = signature.get("files")
    if algorithm != SIGNATURE_ALGORITHM:
        return SignatureVerification(
            status=STATUS_INVALID,
            key_id=key_id if isinstance(key_id, str) else None,
            message=f"unsupported signature algorithm {algorithm!r} (expected {SIGNATURE_ALGORITHM!r})",
        )
    if not isinstance(key_id, str) or not _KEY_ID_RE.match(key_id):
        return SignatureVerification(status=STATUS_INVALID, message="signature key_id is invalid")
    if not isinstance(value, str) or not _HEX64_RE.match(value):
        return SignatureVerification(
            status=STATUS_INVALID, key_id=key_id,
            message="signature value must be 64 lowercase hex characters",
        )
    if not isinstance(signed_files, list) or any(
        not isinstance(entry, dict)
        or set(entry) != {"path", "sha256"}
        or not isinstance(entry["path"], str)
        or not isinstance(entry["sha256"], str)
        or not _HEX64_RE.match(entry["sha256"])
        for entry in signed_files
    ):
        return SignatureVerification(
            status=STATUS_INVALID, key_id=key_id,
            message="signature files list is malformed",
        )
    if check_files and sorted(files, key=lambda e: e["path"]) != sorted(
        signed_files, key=lambda e: e["path"]
    ):
        return SignatureVerification(
            status=STATUS_TAMPERED, key_id=key_id,
            message="plugin files differ from the signed file list — content was changed after signing",
            files=tuple(signed_files),
        )
    if not trusted_keys:
        return SignatureVerification(
            status=STATUS_UNVERIFIABLE, key_id=key_id,
            message="plugin is signed but no trusted keys are configured — cannot verify",
            files=tuple(signed_files),
        )
    key = trusted_keys.get(key_id)
    if key is None:
        return SignatureVerification(
            status=STATUS_UNKNOWN_KEY, key_id=key_id,
            message=f"signature key {key_id!r} is not in the trusted keyring",
            files=tuple(signed_files),
        )
    expected = compute_signature_value(manifest_data, signed_files, key)
    if not hmac.compare_digest(expected, value):
        return SignatureVerification(
            status=STATUS_TAMPERED, key_id=key_id,
            message="signature does not match — manifest or files were changed after signing",
            files=tuple(signed_files),
        )
    return SignatureVerification(
        status=STATUS_VERIFIED, key_id=key_id,
        message=f"signature verified with key {key_id!r}",
        files=tuple(signed_files),
    )


def verify_plugin(
    plugin_dir: str | Path,
    trusted_keys: dict[str, bytes] | None = None,
    *,
    check_files: bool = True,
) -> SignatureVerification:
    """Verify the signature of the plugin in *plugin_dir*.

    With ``check_files=True`` (install time) the on-disk files are
    re-hashed and compared with the signed list; with
    ``check_files=False`` (load time) only the manifest HMAC is
    checked — see the module docstring for why. A missing or
    unreadable manifest reports ``invalid``; a missing signature
    reports ``unsigned`` (never an error — unsigned local plugins
    are allowed with a warning).
    """
    plugin_dir = Path(plugin_dir)
    manifest_path = plugin_dir / "plugin.json"
    try:
        manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except OSError as exc:
        return SignatureVerification(status=STATUS_INVALID, message=f"cannot read manifest: {exc}")
    except json.JSONDecodeError as exc:
        return SignatureVerification(status=STATUS_INVALID, message=f"manifest is not valid JSON: {exc}")
    if not isinstance(manifest_data, dict):
        return SignatureVerification(status=STATUS_INVALID, message="manifest must be a JSON object")
    files = hash_plugin_files(plugin_dir) if check_files else []
    return _verify_signature_object(
        manifest_data.get("signature"), manifest_data, files, trusted_keys,
        check_files=check_files,
    )


def _hash_zip_files(archive: zipfile.ZipFile, manifest_name: str) -> list[dict[str, str]]:
    """SHA-256 of every file in a plugin zip, sorted by relative path.

    The manifest entry itself and ``__pycache__`` entries are
    excluded, matching :func:`hash_plugin_files`. A one-level
    wrapper directory (``my-plugin/plugin.json``) is stripped so
    the paths match the installed layout.
    """
    prefix = manifest_name[: -len("plugin.json")]
    entries: list[dict[str, str]] = []
    for info in archive.infolist():
        if info.is_dir():
            continue
        name = info.filename
        if not name.startswith(prefix):
            continue
        rel = name[len(prefix):]
        if rel == "plugin.json" or "__pycache__" in Path(rel).parts:
            continue
        entries.append({"path": rel, "sha256": hash_file_bytes(archive.read(name))})
    return sorted(entries, key=lambda entry: entry["path"])


def verify_plugin_zip(
    zip_path: str | Path,
    trusted_keys: dict[str, bytes] | None = None,
) -> SignatureVerification:
    """Verify the signature of a plugin ``.zip`` archive without extracting it.

    Returns ``invalid`` when the archive holds no (or more than one)
    ``plugin.json``. The zip's file list is hashed in-memory and
    compared with the signed list, exactly like install-time
    verification of a directory.
    """
    zip_path = Path(zip_path)
    try:
        with zipfile.ZipFile(zip_path) as archive:
            manifest_names = [n for n in archive.namelist() if n.endswith("plugin.json")]
            if len(manifest_names) != 1:
                return SignatureVerification(
                    status=STATUS_INVALID,
                    message="zip must contain exactly one plugin.json",
                )
            manifest_name = manifest_names[0]
            try:
                manifest_data = json.loads(archive.read(manifest_name).decode("utf-8"))
            except (ValueError, UnicodeDecodeError) as exc:
                return SignatureVerification(
                    status=STATUS_INVALID, message=f"plugin.json is not valid JSON: {exc}"
                )
            if not isinstance(manifest_data, dict):
                return SignatureVerification(
                    status=STATUS_INVALID, message="manifest must be a JSON object"
                )
            files = _hash_zip_files(archive, manifest_name)
    except zipfile.BadZipFile as exc:
        return SignatureVerification(status=STATUS_INVALID, message=f"not a valid zip archive: {exc}")
    except OSError as exc:
        return SignatureVerification(status=STATUS_INVALID, message=f"cannot read zip: {exc}")
    return _verify_signature_object(
        manifest_data.get("signature"), manifest_data, files, trusted_keys,
        check_files=True,
    )


def key_fingerprint(key: bytes) -> str:
    """Short, non-secret fingerprint of a key for display (first 8 hex chars of its SHA-256)."""
    return hashlib.sha256(key).hexdigest()[:8]


def encode_key_for_sharing(key: bytes) -> str:
    """Encode a key for out-of-band sharing (base64, no whitespace)."""
    return base64.b64encode(key).decode("ascii")
