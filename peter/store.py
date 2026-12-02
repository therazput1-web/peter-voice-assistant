"""One SQLite database for all of Peter's state (Phase 1, F1.8).

Replaces the 20+ JSON state files (``memory.json``, ``expenses.json``,
``deadlines.json``, …) with a single ``peter.db`` (SQLite, WAL mode,
proper transactions). The database lives in the user's own profile
directory (``~/.peter/profile/peter.db``), never in the repo.

Backward compatibility (audit item G2): :func:`migrate_from_json`
imports every legacy JSON file it finds. The import is
lossless-by-construction — the raw content of each file is preserved
verbatim in the ``legacy_files`` table — and typed rows are
best-effort extracted into the typed tables. The JSON files are left
in place, so the old readers keep working and the migration can be
rolled back by deleting ``peter.db``. Migration is idempotent: a file
already recorded in ``meta`` (key ``migrated:<filename>``) is skipped
unless its content changed.

New Phase 1 features (audit log, idempotency keys, durable scheduler,
memory schema) store here directly. Legacy modules keep their JSON
readers during Phase 1; switching each reader to this store is
Phase 2 work, done one module at a time with its tests.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import sqlite3
import stat
import threading
import time
import warnings

from .knowledge import profile_dir
from .proactive.goals import GOALS_TABLE_SCHEMA

#: Phase 6 (3E.35): v3 adds the ``goals`` + ``goal_milestones``
#: tables (schema owned by ``peter.proactive.goals``) and the
#: ``reminders`` table (3E.30). Both are created by the
#: ``executescript(_SCHEMA)`` in ``__init__``, so opening an existing
#: v2 database gains them with all existing rows preserved; the
#: version bump only records that the migration has happened.
#: v4 (Phase 8): ``beta_feedback`` + ``failures`` tables for the beta
#: program (1F.3/1F.4) — same pattern, created by ``CREATE TABLE IF
#: NOT EXISTS`` in ``_SCHEMA``; the bump only records the version.
#: The 4.1 P2 audit hash chain (item 49) deliberately does NOT bump
#: the version: its columns are added idempotently by ALTER TABLE in
#: ``_migrate_schema`` (a fresh database gets them from ``_SCHEMA``),
#: and the version value is asserted by existing tests.
SCHEMA_VERSION = 4
DB_FILENAME = "peter.db"

#: Encrypted memory export (PETER 4.1 P2 item 53). Envelope format
#: marker — import refuses anything else, so a plaintext import can
#: never silently swallow an encrypted file (and vice versa).
_ENCRYPTED_EXPORT_FORMAT = "peter-memories-encrypted-v1"
#: PBKDF2 work factor for the export passphrase. 200k iterations of
#: HMAC-SHA256 is deliberately slow for an offline guesser while
#: staying under a second for one export/import on this machine.
_PBKDF2_ITERATIONS = 200_000
_EXPORT_SALT_BYTES = 16


def _derive_export_keys_from_bytes(
        key_material: bytes, salt: bytes) -> tuple[bytes, bytes]:
    """Two independent 32-byte keys from raw key material (PBKDF2).

    The 64-byte derived key is split: first half encrypts, second
    half authenticates. The key material itself is never stored by
    this function — the caller owns it (a passphrase the user typed,
    or the device key loaded by :func:`get_or_create_device_key`).
    """
    derived = hashlib.pbkdf2_hmac(
        "sha256", key_material, salt,
        _PBKDF2_ITERATIONS, dklen=64)
    return derived[:32], derived[32:]


def _derive_export_keys(passphrase: str, salt: bytes) -> tuple[bytes, bytes]:
    """Two independent 32-byte keys from one passphrase (PBKDF2).

    The 64-byte derived key is split: first half encrypts, second
    half authenticates. The passphrase itself is never stored.
    """
    return _derive_export_keys_from_bytes(
        passphrase.encode("utf-8"), salt)


#: Device encryption key (DECISION 1, PETER 4.1 P2 item 53 follow-up).
#: File inside the profile directory holding the 32-byte key that
#: encrypts memory exports by default. Never in the repo, never
#: synced, never backed up (see ``peter/backup.py``), never logged.
DEVICE_KEY_FILENAME = "memory_encryption.key"
#: The device key is exactly this many random bytes.
_DEVICE_KEY_BYTES = 32
#: Key rotation (PETER 5.0 Phase 6, item 6.3): the previous
#: generation's key is preserved here (mode 0600) so encrypted
#: exports/backups made with it stay importable after a rotation.
#: Only ONE previous generation is kept — a second rotation
#: overwrites this file, and exports made with generations older
#: than current-1 become unrecoverable. This file is never backed
#: up either, and a wipe deletes it together with the current key.
DEVICE_KEY_OLD_FILENAME = "memory_encryption.key.old"
#: Key rotation (item 6.3): a plaintext file holding the current
#: key generation number (``"1"``, ``"2"``, …). It is not secret —
#: it only says which generation the current key is — but it is
#: written mode 0600 like the other key files. Absent means
#: generation 1 (keys written before rotation existed).
DEVICE_KEY_GENERATION_FILENAME = "memory_encryption.key.generation"
#: Key rotation (item 6.3): a pending rotation request — the nonce
#: the user must present back to confirm a rotation, with its
#: creation time (mode 0600). Never contains key material.
DEVICE_KEY_ROTATION_FILENAME = "memory_encryption.key.rotation"
#: Key rotation (item 6.3): the staged new key, written (mode
#: 0600) before the current key is moved aside, so an interrupted
#: rotation never loses the only copy of either key. Removed on a
#: successful rotation; a leftover file means a rotation was
#: interrupted — see :func:`check_device_key_health`.
DEVICE_KEY_NEW_FILENAME = "memory_encryption.key.new"
#: A rotation nonce is valid for this long (seconds). Rotation is a
#: deliberate, attended act: the user requests a nonce and presents
#: it back within this window; an expired nonce must be requested
#: again. Rotation never runs unattended.
ROTATION_NONCE_TTL_SECONDS = 600

#: Rotation / health-check events are logged here. Key material is
#: NEVER logged — only generation numbers and file names.
_logger = logging.getLogger(__name__)


def get_or_create_device_key(directory: str | None = None) -> bytes:
    """Load the device encryption key, generating it on first run.

    DECISION 1: Peter runs unattended (Termux boot, always
    listening), so a passphrase prompt on every start would break
    it. The key is therefore GENERATED on first run — 32 random
    bytes from the ``secrets`` module — and stored in
    ``memory_encryption.key`` inside the profile directory
    (``~/.peter/profile/`` by default, or ``$PETER_PROFILE_DIR``),
    created with mode 0600 via ``os.open`` so there is no umask
    race. An existing key file is loaded; if it is not exactly 32
    bytes a ValueError is raised (delete the file to generate a
    fresh key — exports made with the old key then become
    unrecoverable). If an existing key file has wider permissions
    they are tightened to 0600. Key bytes are never logged.

    Consequence, stated plainly: if the key file is lost, every
    encrypted memory export made with it is unrecoverable. There
    is no key backup/export command — the user may copy the file
    themselves if they want a backup, and must keep that copy as
    safe as the key itself.
    """
    target_dir = directory or profile_dir()
    os.makedirs(target_dir, exist_ok=True)
    path = os.path.join(target_dir, DEVICE_KEY_FILENAME)
    try:
        with open(path, "rb") as handle:
            key = handle.read()
    except FileNotFoundError:
        key = None
    if key is not None:
        if len(key) != _DEVICE_KEY_BYTES:
            raise ValueError(
                "device key file is not 32 bytes — delete it to "
                "generate a fresh key (exports made with the old "
                "key become unrecoverable)")
        try:
            if stat.S_IMODE(os.stat(path).st_mode) != 0o600:
                os.chmod(path, 0o600)
        except OSError:
            pass
        return key
    key = secrets.token_bytes(_DEVICE_KEY_BYTES)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        # Another process created it between the read and the
        # create — load what is there instead of overwriting it.
        return get_or_create_device_key(directory)
    try:
        os.write(fd, key)
    finally:
        os.close(fd)
    return key


def _read_key_file(path: str) -> bytes | None:
    """Read a 32-byte key file, or None when it does not exist.

    A malformed file (not 32 bytes) raises ValueError; wider
    permissions are tightened to 0600. Key bytes are never logged.
    """
    try:
        with open(path, "rb") as handle:
            key = handle.read()
    except FileNotFoundError:
        return None
    if len(key) != _DEVICE_KEY_BYTES:
        raise ValueError(
            f"device key file {os.path.basename(path)} is not 32 "
            "bytes — delete it to generate a fresh key (exports "
            "made with the old key become unrecoverable)")
    try:
        if stat.S_IMODE(os.stat(path).st_mode) != 0o600:
            os.chmod(path, 0o600)
    except OSError:
        pass
    return key


def load_device_key_if_present(directory: str | None = None) -> bytes | None:
    """Load the current device key WITHOUT creating one.

    Returns None when no key file exists yet (unlike
    :func:`get_or_create_device_key`, which generates one). Used by
    backup verification/restore, where minting a fresh key would be
    wrong — a fresh key can never decrypt anything made with the
    lost one. Raises ValueError on a malformed key file.
    """
    target_dir = directory or profile_dir()
    return _read_key_file(os.path.join(target_dir, DEVICE_KEY_FILENAME))


def _read_key_generation(directory: str) -> int:
    """Current key generation (1 when the file is absent or broken).

    Generation 1 is every key written before rotation existed.
    The file holds plain ASCII digits — it is not secret, it only
    says which generation the current key is.
    """
    path = os.path.join(directory, DEVICE_KEY_GENERATION_FILENAME)
    try:
        with open(path, encoding="utf-8") as handle:
            generation = int(handle.read().strip())
    except (OSError, ValueError):
        return 1
    return generation if generation >= 1 else 1


def _write_key_generation(directory: str, generation: int) -> None:
    path = os.path.join(directory, DEVICE_KEY_GENERATION_FILENAME)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(str(generation))
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def current_key_generation(directory: str | None = None) -> int:
    """Current device-key generation (1 before any rotation)."""
    return _read_key_generation(directory or profile_dir())


def get_device_key_for_generation(
        directory: str | None, generation: int, *,
        create: bool = True) -> bytes:
    """Device key for one generation (item 6.3).

    ``generation`` == current returns the current key;
    ``generation`` == current - 1 returns the preserved previous
    key (``memory_encryption.key.old``). Anything else raises
    ValueError: a newer generation than this device has, or a
    generation older than the one previous key kept — exports made
    with it are unrecoverable on this device. ``create=False``
    never mints a key: a missing current key raises ValueError
    ("device key is missing") instead. Key bytes are never logged.
    """
    target_dir = directory or profile_dir()
    current = _read_key_generation(target_dir)
    if generation == current:
        if create:
            return get_or_create_device_key(target_dir)
        key = load_device_key_if_present(target_dir)
        if key is None:
            raise ValueError(
                "device key is missing — encrypted exports and "
                "backups made with it cannot be opened until the "
                "key file is restored (see "
                "docs/encrypted-memory-recovery.md)")
        return key
    if generation == current - 1:
        old = _read_key_file(
            os.path.join(target_dir, DEVICE_KEY_OLD_FILENAME))
        if old is None:
            raise ValueError(
                f"no key kept for generation {generation} — the "
                "previous key was not preserved (exports made "
                "with it are unrecoverable)")
        return old
    if generation > current:
        raise ValueError(
            f"this was made with key generation {generation}, "
            f"newer than this device's generation {current} — it "
            "belongs to a different (or newer) key")
    raise ValueError(
        f"key generation {generation} is no longer kept — only "
        f"generations {current - 1} and {current} are available "
        "on this device (only one previous generation is "
        "preserved across rotations)")


def request_key_rotation(directory: str | None = None) -> dict:
    """Start a key rotation: issue the confirmation nonce (item 6.3).

    Returns ``{"nonce", "generation", "expires_in_seconds",
    "expires_at"}``. The nonce is stored (mode 0600, with its
    creation time — never any key material) in
    ``memory_encryption.key.rotation``; :func:`rotate_device_key`
    only runs when the caller presents that nonce back within
    :data:`ROTATION_NONCE_TTL_SECONDS`. Rotation is therefore a
    deliberate, attended act — it can never run unattended or by
    accident. Requesting a nonce does not change any key. It
    raises ValueError when no key exists yet — there is nothing
    to rotate; a key is generated on first export.
    """
    target_dir = directory or profile_dir()
    os.makedirs(target_dir, exist_ok=True)
    if _read_key_file(os.path.join(target_dir, DEVICE_KEY_FILENAME)) is None:
        raise ValueError(
            "no device key exists yet — nothing to rotate (a key "
            "is generated on first export)")
    nonce = secrets.token_hex(16)
    created_at = time.time()
    pending = {"nonce": nonce, "created_at": created_at,
               "generation": _read_key_generation(target_dir)}
    path = os.path.join(target_dir, DEVICE_KEY_ROTATION_FILENAME)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, json.dumps(pending).encode("utf-8"))
    finally:
        os.close(fd)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    _logger.info("key rotation requested (generation %s)",
                 pending["generation"])
    return {"nonce": nonce, "generation": pending["generation"],
            "expires_in_seconds": ROTATION_NONCE_TTL_SECONDS,
            "expires_at": time.strftime(
                "%Y-%m-%d %H:%M:%S",
                time.localtime(created_at + ROTATION_NONCE_TTL_SECONDS))}


def rotate_device_key(directory: str | None = None, *,
                      nonce: str) -> dict:
    """Rotate the device key (item 6.3) — confirmation required.

    ``nonce`` must be the one issued by
    :func:`request_key_rotation` and still within its TTL; a
    missing, wrong or expired nonce raises ValueError and changes
    nothing, so rotation can never run unattended. On success:

    1. The new key is staged in ``memory_encryption.key.new``
       (mode 0600) BEFORE anything is moved, so an interrupted
       rotation never loses the only copy of either key.
    2. The current key is moved to ``memory_encryption.key.old``
       (mode 0600) — the previous generation stays importable.
    3. The staged key becomes the current key and the generation
       counter is bumped.
    4. The pending nonce is dropped.

    Only ONE previous generation is preserved: rotating again
    overwrites ``.old``, and exports made with generations older
    than current-1 become unrecoverable. The rotation event is
    logged (generation numbers only — never key material). Returns
    ``{"old_generation", "new_generation", "old_key_preserved",
    "old_key_file", "key_file"}``. Raises ValueError when no key
    exists yet — there is nothing to rotate; a key is generated
    on first export.
    """
    if not nonce:
        raise ValueError(
            "key rotation requires confirmation — call "
            "request_key_rotation first and pass back its nonce")
    target_dir = directory or profile_dir()
    key_path = os.path.join(target_dir, DEVICE_KEY_FILENAME)
    if _read_key_file(key_path) is None:
        raise ValueError(
            "no device key exists yet — nothing to rotate (a key "
            "is generated on first export)")
    pending_path = os.path.join(target_dir, DEVICE_KEY_ROTATION_FILENAME)
    try:
        with open(pending_path, encoding="utf-8") as handle:
            pending = json.load(handle)
    except (OSError, ValueError) as exc:
        raise ValueError(
            "no pending key rotation — call request_key_rotation "
            "first and pass back its nonce") from exc
    if not isinstance(pending, dict) or pending.get("nonce") != nonce:
        raise ValueError(
            "rotation nonce does not match the pending request — "
            "call request_key_rotation again for a fresh nonce")
    try:
        created_at = float(pending.get("created_at", 0))
    except (TypeError, ValueError):
        created_at = 0.0
    if time.time() - created_at > ROTATION_NONCE_TTL_SECONDS:
        raise ValueError(
            "rotation nonce has expired — call "
            "request_key_rotation again for a fresh nonce")
    generation = _read_key_generation(target_dir)
    # 1. Stage the new key first (0600, no umask race).
    new_key = secrets.token_bytes(_DEVICE_KEY_BYTES)
    staged_path = os.path.join(target_dir, DEVICE_KEY_NEW_FILENAME)
    fd = os.open(staged_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
                 0o600)
    try:
        os.write(fd, new_key)
    finally:
        os.close(fd)
    # 2. Move the current key aside (previous generation, kept).
    old_path = os.path.join(target_dir, DEVICE_KEY_OLD_FILENAME)
    os.replace(key_path, old_path)
    try:
        os.chmod(old_path, 0o600)
    except OSError:
        pass
    # 3. Promote the staged key and bump the generation.
    os.replace(staged_path, key_path)
    _write_key_generation(target_dir, generation + 1)
    # 4. Drop the spent nonce.
    try:
        os.remove(pending_path)
    except OSError:
        pass
    _logger.info(
        "device key rotated: generation %s -> %s; previous key "
        "preserved as %s", generation, generation + 1,
        DEVICE_KEY_OLD_FILENAME)
    return {"old_generation": generation,
            "new_generation": generation + 1,
            "old_key_preserved": True,
            "old_key_file": DEVICE_KEY_OLD_FILENAME,
            "key_file": DEVICE_KEY_FILENAME}


def check_device_key_health(directory: str | None = None) -> dict:
    """Health-check the device key (item 6.3 recovery process).

    Verifies, WITHOUT creating a key and WITHOUT logging key
    material: the key file exists, is exactly 32 bytes, is mode
    0600, and round-trips an encrypt/decrypt check (fresh salt, the
    same HMAC-SHA256 keystream XOR envelope as memory exports —
    NOT AES). Also reports the current generation, whether a
    previous-generation key is preserved (and usable), and whether
    a rotation was interrupted (a leftover staged key file).

    Returns ``{"ok", "exists", "size_bytes", "mode", "mode_ok",
    "round_trip_ok", "generation", "old_key_present",
    "old_key_ok", "problems"}``. ``ok`` is True only when
    ``problems`` is empty. A missing key is reported, never
    created — a health check must not mint the thing it checks.
    """
    target_dir = directory or profile_dir()
    report: dict = {
        "ok": True, "exists": False, "size_bytes": None, "mode": None,
        "mode_ok": False, "round_trip_ok": False, "generation": None,
        "old_key_present": False, "old_key_ok": None, "problems": [],
    }
    problems: list[str] = report["problems"]
    key_path = os.path.join(target_dir, DEVICE_KEY_FILENAME)
    if not os.path.exists(key_path):
        problems.append(
            "device key file is missing — encrypted memory exports "
            "and encrypted backups made with it cannot be opened "
            "until the key file is restored from the user's own "
            "copy (see docs/encrypted-memory-recovery.md)")
    else:
        report["exists"] = True
        report["size_bytes"] = os.path.getsize(key_path)
        if report["size_bytes"] != _DEVICE_KEY_BYTES:
            problems.append(
                f"device key file is {report['size_bytes']} bytes, "
                f"not {_DEVICE_KEY_BYTES}")
        mode = stat.S_IMODE(os.stat(key_path).st_mode)
        report["mode"] = oct(mode)
        report["mode_ok"] = mode == 0o600
        if not report["mode_ok"]:
            problems.append(
                f"device key file mode is {oct(mode)}, not 0o600")
        if report["size_bytes"] == _DEVICE_KEY_BYTES:
            try:
                key = _read_key_file(key_path)
                if key is None:
                    # Vanished between the exists/size checks and
                    # the read; FileNotFoundError is an OSError,
                    # so the handler below records it as a problem.
                    raise FileNotFoundError(key_path)
                salt = os.urandom(_EXPORT_SALT_BYTES)
                enc_key, mac_key = _derive_export_keys_from_bytes(
                    key, salt)
                probe = b"peter-device-key-health-check"
                envelope = _seal_envelope(
                    probe, enc_key, mac_key, salt, key_source="device")
                opened = _open_envelope(
                    envelope, enc_key, mac_key,
                    format_marker=_ENCRYPTED_EXPORT_FORMAT,
                    field_error="health-check envelope malformed",
                    integrity_error="health-check integrity failed")
                report["round_trip_ok"] = opened == probe
                if not report["round_trip_ok"]:
                    problems.append(
                        "round-trip encrypt/decrypt check failed")
            except (OSError, ValueError) as exc:
                problems.append(f"round-trip check failed: {exc}")
    report["generation"] = _read_key_generation(target_dir)
    old_path = os.path.join(target_dir, DEVICE_KEY_OLD_FILENAME)
    if os.path.exists(old_path):
        report["old_key_present"] = True
        try:
            report["old_key_ok"] = _read_key_file(old_path) is not None
        except ValueError as exc:
            report["old_key_ok"] = False
            problems.append(
                f"previous-generation key file is unusable: {exc}")
    staged_path = os.path.join(target_dir, DEVICE_KEY_NEW_FILENAME)
    if os.path.exists(staged_path):
        problems.append(
            "interrupted rotation: a staged key file "
            f"({DEVICE_KEY_NEW_FILENAME}) is present — the "
            "previous key is preserved as "
            f"{DEVICE_KEY_OLD_FILENAME}; restore it over "
            f"{DEVICE_KEY_FILENAME} or run a fresh rotation")
    report["ok"] = not problems
    return report


def encrypt_bytes_envelope(data: bytes, *, directory: str | None = None,
                           passphrase: str | None = None,
                           format_marker: str) -> dict:
    """Seal arbitrary ``data`` into an encrypted envelope dict.

    Same envelope construction as memory exports (PBKDF2-derived
    keys, HMAC-SHA256 keystream XOR, HMAC tag — NOT AES). Used by
    encrypted backups. Key, by default the DEVICE key (generated
    on first use, generation recorded in the envelope); pass a
    ``passphrase`` for the opt-in passphrase path instead (never
    stored, never logged). An explicitly empty passphrase is
    refused.
    """
    if passphrase is not None and not passphrase:
        raise ValueError(
            "a passphrase is required — encrypted envelope refuses "
            "to run without one")
    salt = os.urandom(_EXPORT_SALT_BYTES)
    if passphrase is None:
        key_material = get_or_create_device_key(directory)
        key_source = "device"
        key_generation = _read_key_generation(directory or profile_dir())
    else:
        key_material = passphrase.encode("utf-8")
        key_source = "passphrase"
        key_generation = None
    enc_key, mac_key = _derive_export_keys_from_bytes(key_material, salt)
    return _seal_envelope(data, enc_key, mac_key, salt,
                          key_source=key_source,
                          key_generation=key_generation,
                          format_marker=format_marker)


def decrypt_bytes_envelope(envelope: dict, *,
                           directory: str | None = None,
                           passphrase: str | None = None,
                           format_marker: str,
                           format_error: str,
                           field_error: str,
                           integrity_error: str) -> bytes:
    """Open an envelope sealed by :func:`encrypt_bytes_envelope`.

    The envelope's ``key_source`` / ``key_generation`` pick the
    key: the current or the preserved previous device key, or the
    passphrase it was sealed with. Envelopes without a generation
    import as the current generation. This NEVER creates a device
    key — a missing key raises ValueError ("device key is
    missing") instead of minting a fresh one that could never
    decrypt anything. Raises ValueError on a non-envelope file,
    an unknown key source, a failed integrity check, or a missing
    key; nothing is returned on failure.
    """
    if not isinstance(envelope, dict) or \
            envelope.get("format") != format_marker:
        raise ValueError(format_error)
    key_source = envelope.get("key_source", "passphrase")
    salt, _, _ = _decode_envelope_fields(envelope,
                                         field_error=field_error)
    if key_source == "device":
        if passphrase is not None:
            raise ValueError(
                "this was made with the device key — open it "
                "without a passphrase")
        generation = envelope.get("key_generation")
        if generation is None:
            key_material = load_device_key_if_present(directory)
            if key_material is None:
                raise ValueError(
                    "device key is missing — this cannot be opened "
                    "until the key file is restored (see "
                    "docs/encrypted-memory-recovery.md)")
        else:
            try:
                generation = int(generation)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    "corrupt encrypted envelope: bad "
                    "key_generation") from exc
            key_material = get_device_key_for_generation(
                directory, generation, create=False)
    elif key_source == "passphrase":
        if not passphrase:
            raise ValueError(
                "a passphrase is required — this was sealed with "
                "one")
        key_material = passphrase.encode("utf-8")
    else:
        raise ValueError(
            "corrupt encrypted envelope: unknown key source")
    enc_key, mac_key = _derive_export_keys_from_bytes(key_material, salt)
    return _open_envelope(envelope, enc_key, mac_key,
                          format_marker=format_marker,
                          field_error=field_error,
                          integrity_error=integrity_error)


def _xor_keystream(key: bytes, salt: bytes, data: bytes) -> bytes:
    """XOR ``data`` with an HMAC-SHA256 keystream (encrypt = decrypt).

    Keystream block ``i`` is ``HMAC(key, salt || i)``. This is a
    stdlib-only stream construction, NOT AES: it is honest
    confidentiality + the separate HMAC tag for integrity, and it
    must not be described as AES anywhere. A reused (key, salt)
    pair would reuse the keystream — the salt is fresh random
    per export, so that never happens in practice.
    """
    out = bytearray()
    counter = 0
    while len(out) < len(data):
        block = hmac.new(
            key, salt + counter.to_bytes(8, "big"),
            hashlib.sha256).digest()
        out.extend(block)
        counter += 1
    return bytes(b ^ k for b, k in zip(data, out))


def _decode_envelope_fields(envelope: dict, *,
                            field_error: str) -> tuple[bytes, bytes, bytes]:
    """Base64-decode an envelope's ``salt`` / ``ciphertext`` / ``mac``.

    Raises ValueError(``field_error``) on missing or malformed
    fields — the caller supplies the message for its own envelope
    kind (memory export vs backup), so the error names the file the
    user actually handed in.
    """
    try:
        return (base64.b64decode(envelope["salt"]),
                base64.b64decode(envelope["ciphertext"]),
                base64.b64decode(envelope["mac"]))
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(field_error) from exc


def _seal_envelope(plaintext: bytes, enc_key: bytes, mac_key: bytes,
                   salt: bytes, *, key_source: str,
                   key_generation: int | None = None,
                   format_marker: str = _ENCRYPTED_EXPORT_FORMAT) -> dict:
    """Seal ``plaintext`` into a JSON-able envelope dict.

    The construction is shared by memory exports and encrypted
    backups: a fresh random ``salt`` per envelope, caller-supplied
    PBKDF2-derived encrypt/MAC keys, HMAC-SHA256 keystream XOR for
    confidentiality, HMAC-SHA256 tag over ``salt + ciphertext`` for
    integrity. This is NOT AES — stdlib only — and must never be
    described as such. ``key_generation`` is recorded only for
    device-key envelopes, so an import/restore can pick the right
    key generation after a rotation; legacy envelopes without the
    field import as the current generation.
    """
    ciphertext = _xor_keystream(enc_key, salt, plaintext)
    tag = hmac.new(mac_key, salt + ciphertext, hashlib.sha256).digest()
    envelope = {
        "format": format_marker,
        "kdf": "pbkdf2-hmac-sha256",
        "iterations": _PBKDF2_ITERATIONS,
        "key_source": key_source,
        "salt": base64.b64encode(salt).decode("ascii"),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
        "mac": base64.b64encode(tag).decode("ascii"),
    }
    if key_generation is not None:
        envelope["key_generation"] = key_generation
    return envelope


def _open_envelope(envelope: dict, enc_key: bytes, mac_key: bytes, *,
                   format_marker: str, field_error: str,
                   integrity_error: str) -> bytes:
    """Verify the tag and decrypt an envelope sealed by
    :func:`_seal_envelope`.

    Raises ValueError on an unknown format, malformed fields, or a
    failed integrity check (wrong key or tampered file) — nothing
    is returned on failure, so a caller can never decrypt with the
    wrong key. The caller supplies ``field_error`` /
    ``integrity_error`` so the failure names its own envelope kind.
    """
    if not isinstance(envelope, dict) or \
            envelope.get("format") != format_marker:
        raise ValueError(f"not a {format_marker} envelope")
    salt, ciphertext, tag = _decode_envelope_fields(
        envelope, field_error=field_error)
    expected = hmac.new(mac_key, salt + ciphertext,
                        hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        raise ValueError(integrity_error)
    return _xor_keystream(enc_key, salt, ciphertext)

#: Audit-log hash chain (item 49, P2): the anchor every chain
#: starts from. It is a fixed, documented constant — not a secret.
AUDIT_GENESIS_HASH = hashlib.sha256(
    b"peter-audit-log-genesis").hexdigest()

#: Legacy JSON files the migration looks for (project root first,
#: then the profile directory). Missing files are simply skipped.
LEGACY_FILES = (
    "memory.json", "history.json", "schedules.json", "expenses.json",
    "deadlines.json", "contacts.json", "study.json", "habits.json",
    "alarms.json", "timetable.json", "payees.json",
    "routine_patterns.json", "routine_learning.json",
    "sms_autopilot.json", "my_train.json", "emergency_contact.json",
    "voiceprint.json", "diary.json",
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS legacy_files (
    filename TEXT PRIMARY KEY, raw_json TEXT NOT NULL, migrated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL DEFAULT 'general',
    text TEXT NOT NULL, source TEXT NOT NULL DEFAULT 'user',
    confidence REAL NOT NULL DEFAULT 1.0,
    created_at TEXT NOT NULL, expires_at TEXT,
    superseded_by INTEGER, data TEXT NOT NULL DEFAULT '{}');
CREATE INDEX IF NOT EXISTS idx_memories_category ON memories(category);
CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    amount REAL NOT NULL, note TEXT NOT NULL DEFAULT '',
    date TEXT NOT NULL, created_at TEXT NOT NULL,
    idempotency_key TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS deadlines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL, due TEXT NOT NULL,
    created_at TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0,
    kind TEXT NOT NULL DEFAULT 'assignment');
CREATE TABLE IF NOT EXISTS habits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE, streak INTEGER NOT NULL DEFAULT 0,
    last_done TEXT, data TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS alarms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    time TEXT NOT NULL, label TEXT NOT NULL DEFAULT '',
    recurring TEXT NOT NULL DEFAULT '', enabled INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS schedules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL, due TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'reminder',
    done INTEGER NOT NULL DEFAULT 0,
    idempotency_key TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, phone TEXT NOT NULL DEFAULT '',
    data TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS diary (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL UNIQUE, text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS study_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started TEXT NOT NULL, minutes INTEGER NOT NULL DEFAULT 0,
    topic TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS routine_patterns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pattern TEXT NOT NULL UNIQUE, count INTEGER NOT NULL DEFAULT 0,
    data TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL, actor TEXT NOT NULL DEFAULT 'user',
    action TEXT NOT NULL, target TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT '', undone INTEGER NOT NULL DEFAULT 0,
    prev_hash TEXT NOT NULL DEFAULT '',
    chain_hash TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS idempotency_keys (
    key TEXT PRIMARY KEY, scope TEXT NOT NULL,
    created_at TEXT NOT NULL, result TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, run_at TEXT NOT NULL,
    payload TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL DEFAULT 'pending',
    last_run TEXT, last_error TEXT);
"""
# Phase 6 (3E.35 / 3E.30): goals tables come from the Stream G schema
# (single source of truth — do not retype them here), reminders get
# their own table so snooze/recurrence/done survive restarts.
_SCHEMA += GOALS_TABLE_SCHEMA + """
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL, due TEXT NOT NULL,
    recurrence TEXT NOT NULL DEFAULT 'none',
    snoozed_until TEXT, done INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS beta_feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL DEFAULT 'other',
    text TEXT NOT NULL, contact TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'new',
    created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS failures (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL UNIQUE, area TEXT NOT NULL DEFAULT '',
    first_seen TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open',
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL);
"""


def _audit_chain_hash(prev_hash: str, ts: str, actor: str, action: str,
                      target: str, detail: str) -> str:
    """SHA-256 link for one audit row (item 49).

    The hash covers the previous row's link plus this row's content,
    joined on ``\\x1f`` (a byte that cannot appear in the fields via
    normal input, so the join is unambiguous). Two fields are
    deliberately NOT hashed:

    - ``id`` — unknown until the row is inserted.
    - ``undone`` — ``audit.py`` flips it to 1 when an expense is
      undone; hashing it would make every legitimate undo look like
      tampering. The undo itself is a separate audit event only in
      the sense that the flag changes — the content that was
      audited stays covered.
    """
    payload = "\x1f".join(
        [prev_hash, ts, actor, action, target, detail])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def verify_audit_chain(store: "PeterStore") -> dict:
    """Verify the audit-log hash chain (item 49).

    Returns ``{"ok", "rows_checked", "legacy_rows", "genesis_used",
    "broken"}``:

    - ``ok`` — True when every chained row verifies (hash matches
      its content AND links to the previous chained row).
    - ``rows_checked`` — chained rows verified.
    - ``legacy_rows`` — rows written before the chain existed
      (``chain_hash`` empty). They are NOT rewritten and NOT claimed
      to have been chained: they are counted separately and skipped.
      The chain starts at the genesis anchor on the first chained
      row after them (``genesis_used`` True), so a pre-chain row can
      never be silently re-dated into the chain.
    - ``broken`` — ``[{"id", "reason"}]`` for every chained row
      whose hash does not match its content (``"hash mismatch"``)
      or whose ``prev_hash`` does not equal the previous chained
      row's link (``"broken link"`` / ``"bad genesis link"``).

    A tampered row, a deleted middle row, or a reordered row all
    break the chain and are reported here. This detects tampering;
    it cannot prevent it — the database file itself is still only
    protected by the profile directory's permissions.
    """
    rows = store.conn.execute(
        "SELECT id, ts, actor, action, target, detail, prev_hash, "
        "chain_hash FROM audit_log ORDER BY id ASC"
    ).fetchall()
    report: dict = {
        "ok": True,
        "rows_checked": 0,
        "legacy_rows": 0,
        "genesis_used": False,
        "broken": [],
    }
    expected_prev: str | None = None
    for row in rows:
        chain_hash = row["chain_hash"] or ""
        if not chain_hash:
            # Pre-chain row: history is left exactly as it was.
            report["legacy_rows"] += 1
            continue
        prev_hash = row["prev_hash"] or ""
        if expected_prev is None:
            if prev_hash != AUDIT_GENESIS_HASH:
                report["ok"] = False
                report["broken"].append({
                    "id": row["id"], "reason": "bad genesis link"})
            else:
                report["genesis_used"] = True
        elif prev_hash != expected_prev:
            report["ok"] = False
            report["broken"].append({
                "id": row["id"], "reason": "broken link"})
        expected = _audit_chain_hash(
            prev_hash, row["ts"], row["actor"], row["action"],
            row["target"], row["detail"])
        if expected != chain_hash:
            report["ok"] = False
            report["broken"].append({
                "id": row["id"], "reason": "hash mismatch"})
        expected_prev = chain_hash
        report["rows_checked"] += 1
    return report


def table_has_rows(store: "PeterStore", table: str) -> bool:
    """True when ``table`` has at least one row (Phase 2, A2.11).

    The migrated readers use the store only once it actually holds
    that domain's rows (or the JSON file is gone); before migration
    the JSON file stays authoritative, so no data is ever stranded.

    A missing table (e.g. a v1 database opened before its migration)
    is simply "no rows", not an error — checked via ``sqlite_master``
    so no exception is needed for the normal case. Only a genuine
    database error (``sqlite3.Error``) falls through to False.
    """
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table or ""):
        return False
    try:
        exists = store.conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (table,),
        ).fetchone()
        if exists is None:
            return False
        return (
            store.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            > 0
        )
    except sqlite3.Error:
        return False


def check_db_integrity(db_path: str) -> dict:
    """Run ``PRAGMA integrity_check`` on the database at ``db_path``.

    Opens the file read-only (``mode=ro``) so the check itself can
    never modify it, and returns ``{"ok", "result", "errors"}``:

    - ``ok`` — True only when the check returns exactly ``"ok"``.
    - ``result`` — the raw first row (``"ok"`` or the first error).
    - ``errors`` — every error row (empty when healthy).

    A missing file, an unreadable file, or a database SQLite cannot
    open at all is reported as ``ok: False`` with the error in
    ``errors`` — never raised. Callers checking a WAL database
    should checkpoint it first (``PeterStore.checkpoint``): a
    read-only connection cannot recover a ``-wal`` file with
    uncheckpointed frames, so an uncheckpointed copy can report
    as unreadable instead of corrupt. Corruption itself is still
    detected: a checkpointed copy with a damaged page fails the
    check (see ``tests/test_p6_wal.py``).
    """
    if not os.path.isfile(db_path):
        return {"ok": False, "result": "missing file",
                "errors": [f"no such database file: {db_path}"]}
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            rows = conn.execute("PRAGMA integrity_check").fetchall()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return {"ok": False, "result": "unreadable",
                "errors": [str(exc)]}
    errors = [row[0] for row in rows]
    if errors == ["ok"]:
        return {"ok": True, "result": "ok", "errors": []}
    return {"ok": False, "result": errors[0] if errors else "unknown",
            "errors": errors}


def default_db_path() -> str:
    """``<profile dir>/peter.db`` (``PETER_DB_PATH`` overrides, for tests)."""
    override = os.environ.get("PETER_DB_PATH")
    if override:
        return os.path.expanduser(override)
    return os.path.join(profile_dir(), DB_FILENAME)


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


class PeterStore:
    """SQLite store (WAL, one connection, explicit transactions)."""

    def __init__(self, db_path: str | None = None):
        self.db_path = db_path or default_db_path()
        directory = os.path.dirname(self.db_path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        # Phase 7: one connection per thread. The store is used from
        # the dashboard's handler threads and the scheduler thread as
        # well as the main thread, and a single sqlite3 connection
        # refuses cross-thread use (sqlite3.ProgrammingError). Each
        # thread lazily gets its own connection to the same WAL
        # database; `store.conn` keeps working exactly as before.
        self._local = threading.local()
        self._connections: set = set()
        self._connections_lock = threading.Lock()
        # Item 49: serialises the audit read-last/insert pair so two
        # threads cannot fork the hash chain.
        self._audit_lock = threading.Lock()
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(_SCHEMA)
        self.conn.execute(
            "INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', ?)",
            (str(SCHEMA_VERSION),),
        )
        self._migrate_schema()
        self.conn.commit()

    @property
    def conn(self):
        """This thread's connection, created on first use."""
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.db_path, timeout=30.0,
                                    check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            with self._connections_lock:
                self._connections.add(conn)
            self._local.conn = conn
        return conn

    @conn.setter
    def conn(self, value) -> None:
        # Tests and legacy code never set .conn; refuse loudly instead
        # of silently breaking the thread-local invariant.
        raise AttributeError("PeterStore.conn is read-only (one connection per thread)")

    def _migrate_schema(self) -> None:
        """Bring an existing database up to :data:`SCHEMA_VERSION`.

        v1 -> v2: add ``deadlines.kind``. ``ALTER TABLE`` is a no-op
        when the column already exists, so opening a v2 database
        twice is safe, and a v1 database keeps all its rows.
        v2 -> v3: the ``goals`` / ``goal_milestones`` / ``reminders``
        tables are created by the ``executescript(_SCHEMA)`` that
        already ran in ``__init__`` (``CREATE TABLE IF NOT EXISTS``),
        so this only records the new version.
        v3 -> v4: the ``beta_feedback`` / ``failures`` tables are
        created the same way (Phase 8); this only records the version.
        4.1 P2 (item 49): the ``audit_log.prev_hash`` /
        ``audit_log.chain_hash`` columns are added here when missing
        (fresh databases get them from ``_SCHEMA``). Existing rows
        keep their empty links — they are legacy rows, never
        back-filled, and :func:`verify_audit_chain` reports them as
        such. No version bump (see the ``SCHEMA_VERSION`` note).
        """
        columns = [
            row[1]
            for row in self.conn.execute("PRAGMA table_info(deadlines)")
        ]
        if "kind" not in columns:
            self.conn.execute(
                "ALTER TABLE deadlines ADD COLUMN kind TEXT "
                "NOT NULL DEFAULT 'assignment'"
            )
        audit_columns = [
            row[1]
            for row in self.conn.execute("PRAGMA table_info(audit_log)")
        ]
        if "prev_hash" not in audit_columns:
            self.conn.execute(
                "ALTER TABLE audit_log ADD COLUMN prev_hash TEXT "
                "NOT NULL DEFAULT ''"
            )
        if "chain_hash" not in audit_columns:
            self.conn.execute(
                "ALTER TABLE audit_log ADD COLUMN chain_hash TEXT "
                "NOT NULL DEFAULT ''"
            )
        self.conn.execute(
            "INSERT INTO meta(key, value) VALUES ('schema_version', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (str(SCHEMA_VERSION),),
        )

    def close(self) -> None:
        with self._connections_lock:
            connections = list(self._connections)
            self._connections.clear()
        for conn in connections:
            try:
                conn.close()
            except sqlite3.Error:
                pass
        self._local.conn = None

    # -- WAL reliability (PETER 4.1 P6 item 141) -------------------
    def integrity_check(self) -> dict:
        """Run ``PRAGMA integrity_check`` on this store's connection.

        Same ``{"ok", "result", "errors"}`` shape as
        :func:`check_db_integrity`, but against the live (read-write)
        connection, so it also works on a WAL database with
        uncheckpointed frames. Read-only: the pragma itself writes
        nothing. A healthy database returns ``ok: True``; any
        corruption SQLite can see returns ``ok: False`` with the
        error rows. This detects corruption; it does not repair it
        (repair/restore-from-backup is item 173, P9).
        """
        rows = self.conn.execute("PRAGMA integrity_check").fetchall()
        errors = [row[0] for row in rows]
        if errors == ["ok"]:
            return {"ok": True, "result": "ok", "errors": []}
        return {"ok": False, "result": errors[0] if errors else "unknown",
                "errors": errors}

    def checkpoint(self, mode: str = "TRUNCATE") -> dict:
        """Checkpoint the WAL file (``PRAGMA wal_checkpoint(mode)``).

        ``mode`` is one of ``PASSIVE``, ``FULL``, ``RESTART``,
        ``TRUNCATE`` (default): ``TRUNCATE`` checkpoints every
        frame and then truncates the ``-wal`` file to zero bytes,
        so the ``.db`` file alone is a complete, self-consistent
        copy afterwards — the state backups and integrity checks
        need. Returns ``{"busy", "log_frames",
        "checkpointed_frames"}`` from SQLite's single result row.
        The numbers describe the WAL *after* the checkpoint: after
        a successful ``TRUNCATE`` both frame counts are 0 because
        the log was truncated to zero bytes, not because nothing
        was checkpointed (the ``.db`` file grows by the checkpointed
        pages and the ``-wal`` file becomes 0 bytes). ``busy`` is 1
        when another connection blocked the checkpoint. Raises
        ValueError on an unknown mode.
        """
        if mode not in ("PASSIVE", "FULL", "RESTART", "TRUNCATE"):
            raise ValueError(
                f"unknown wal_checkpoint mode: {mode!r} "
                "(expected PASSIVE, FULL, RESTART or TRUNCATE)")
        row = self.conn.execute(
            f"PRAGMA wal_checkpoint({mode})").fetchone()
        return {"busy": row[0], "log_frames": row[1],
                "checkpointed_frames": row[2]}

    # -- retention enforcement (PETER 4.1 P9 item 182) ---------------
    def purge_expired(self, now: str | None = None,
                      policy: dict | None = None) -> dict:
        """Delete expired / over-age rows per the retention policy.

        ``policy`` is a :func:`peter.privacy.load_retention_policy`
        dict (``None`` = defaults: only ``expires_at`` is enforced).
        ``now`` is ``"YYYY-MM-DD HH:MM:SS"`` (default: now). Returns
        ``{"memories", "expenses", "jobs", "audit_log", "total"}``
        counts of rows actually deleted.

        What is enforced:

        - memories whose ``expires_at`` is before ``now`` (the
          per-memory TTL column) — always, even with a default
          policy. Live and undated memories are never touched.
        - memories older than the per-category TTL
          (``memories_ttl_days``) or the global
          ``memories_max_age_days`` (``created_at`` before the
          cutoff) — only when the policy sets them.
        - expenses older than ``expenses_max_age_days`` and
          finished (``done``/``failed``) scheduler jobs older than
          ``jobs_max_age_days`` — only when the policy sets them.
          Pending jobs are never purged: they are scheduled work,
          not expired data.
        - audit rows older than ``audit_log_max_age_days`` — only
          when explicitly set (default: never). NOTE: purging audit
          rows breaks the hash chain for the rows that remain (the
          first surviving row links to a deleted row), so
          ``verify_audit_chain`` will report it afterwards; that
          is the honest consequence of deleting audited history,
          and the reason the default is to keep the audit log.
        """
        import datetime as _dt

        from .privacy import load_retention_policy

        policy = load_retention_policy(policy)
        now_s = now or _now()

        def _parse(ts: str | None):
            if not ts:
                return None
            for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
                try:
                    return _dt.datetime.strptime(ts, fmt)
                except (TypeError, ValueError):
                    continue
            return None

        now_dt = _parse(now_s) or _dt.datetime.now()
        counts = {"memories": 0, "expenses": 0, "jobs": 0, "audit_log": 0}

        # Memories: expired TTLs first (string compare is safe for
        # the ISO formats this column holds), then age cutoffs.
        cur = self.conn.execute(
            "DELETE FROM memories WHERE expires_at IS NOT NULL "
            "AND expires_at != '' AND expires_at < ?", (now_s,))
        counts["memories"] += cur.rowcount
        ttl_days = policy.get("memories_ttl_days") or {}
        for category, days in ttl_days.items():
            cutoff = (now_dt - _dt.timedelta(days=days)).strftime(
                "%Y-%m-%d %H:%M:%S")
            cur = self.conn.execute(
                "DELETE FROM memories WHERE category = ? "
                "AND created_at < ?", (category, cutoff))
            counts["memories"] += cur.rowcount
        max_age = policy.get("memories_max_age_days")
        if max_age is not None:
            cutoff = (now_dt - _dt.timedelta(days=max_age)).strftime(
                "%Y-%m-%d %H:%M:%S")
            cur = self.conn.execute(
                "DELETE FROM memories WHERE created_at < ?", (cutoff,))
            counts["memories"] += cur.rowcount
        max_age = policy.get("expenses_max_age_days")
        if max_age is not None:
            cutoff = (now_dt - _dt.timedelta(days=max_age)).strftime(
                "%Y-%m-%d %H:%M:%S")
            cur = self.conn.execute(
                "DELETE FROM expenses WHERE created_at < ?", (cutoff,))
            counts["expenses"] += cur.rowcount
        max_age = policy.get("jobs_max_age_days")
        if max_age is not None:
            cutoff = (now_dt - _dt.timedelta(days=max_age)).strftime(
                "%Y-%m-%d %H:%M:%S")
            cur = self.conn.execute(
                "DELETE FROM jobs WHERE status IN ('done', 'failed') "
                "AND last_run IS NOT NULL AND last_run < ?", (cutoff,))
            counts["jobs"] += cur.rowcount
        max_age = policy.get("audit_log_max_age_days")
        if max_age is not None:
            cutoff = (now_dt - _dt.timedelta(days=max_age)).strftime(
                "%Y-%m-%d %H:%M:%S")
            cur = self.conn.execute(
                "DELETE FROM audit_log WHERE ts < ?", (cutoff,))
            counts["audit_log"] += cur.rowcount
        self.conn.commit()
        counts["total"] = sum(counts.values())
        return counts

    # -- meta ------------------------------------------------------
    def meta_get(self, key: str) -> str | None:
        row = self.conn.execute(
            "SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def meta_set(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO meta(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        self.conn.commit()

    # -- audit log (S5.1) ------------------------------------------
    def audit(self, action: str, target: str = "", detail: str = "",
              actor: str = "user") -> int:
        """Append one audit row, extending the hash chain (item 49).

        The row's ``chain_hash`` links it to the previous chained
        row (or to the genesis anchor when it is the first chained
        row — including when pre-chain legacy rows exist above it,
        which are left untouched). A lock serialises the read-last /
        insert pair so two threads cannot fork the chain.
        """
        ts = _now()
        with self._audit_lock:
            last = self.conn.execute(
                "SELECT chain_hash FROM audit_log "
                "WHERE chain_hash != '' ORDER BY id DESC LIMIT 1"
            ).fetchone()
            prev_hash = (
                last["chain_hash"] if last else AUDIT_GENESIS_HASH)
            chain_hash = _audit_chain_hash(
                prev_hash, ts, actor, action, target, detail)
            cur = self.conn.execute(
                "INSERT INTO audit_log(ts, actor, action, target, detail, "
                "prev_hash, chain_hash) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (ts, actor, action, target, detail, prev_hash, chain_hash))
            self.conn.commit()
        return cur.lastrowid

    def audit_list(self, limit: int = 100) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    # -- idempotency (S5.8) ----------------------------------------
    def claim_idempotency_key(self, scope: str, key: str) -> bool:
        """True when this (scope, key) is new; False when already seen."""
        try:
            self.conn.execute(
                "INSERT INTO idempotency_keys(key, scope, created_at) "
                "VALUES (?, ?, ?)", (f"{scope}:{key}", scope, _now()))
            self.conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def idempotency_seen(self, scope: str, key: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM idempotency_keys WHERE key = ?",
            (f"{scope}:{key}",)).fetchone()
        return row is not None

    # -- memories (F1.18 schema) -----------------------------------
    @staticmethod
    def _normalize(text: str) -> str:
        """Lowercase + collapse whitespace/punctuation for duplicates."""
        import re

        return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()

    def find_duplicate_memory(self, text: str, category: str = "general") -> int | None:
        """Id of a live memory with the same normalized text, if any (G7)."""
        normalized = self._normalize(text)
        for row in self.list_memories(category=category, limit=1000):
            if self._normalize(row["text"]) == normalized:
                return row["id"]
        return None

    def add_memory(self, text: str, category: str = "general",
                   source: str = "user", confidence: float = 1.0,
                   expires_at: str | None = None,
                   data: dict | None = None) -> int:
        # G7: a near-identical live memory is a duplicate, not a new
        # fact — return the existing id instead of storing it twice.
        existing = self.find_duplicate_memory(text, category)
        if existing is not None:
            return existing
        cur = self.conn.execute(
            "INSERT INTO memories(category, text, source, confidence, "
            "created_at, expires_at, data) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (category, text, source, confidence, _now(), expires_at,
             json.dumps(data or {})),
        )
        self.conn.commit()
        return cur.lastrowid

    def list_memories(self, category: str | None = None,
                      limit: int = 100) -> list[dict]:
        if category:
            rows = self.conn.execute(
                "SELECT * FROM memories WHERE category = ? AND superseded_by IS NULL "
                "ORDER BY id DESC LIMIT ?", (category, limit)).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM memories WHERE superseded_by IS NULL "
                "ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def update_memory(self, memory_id: int, text: str,
                      category: str | None = None) -> bool:
        """Edit a stored memory's text (F1.26 / AD.7)."""
        if category is not None:
            cur = self.conn.execute(
                "UPDATE memories SET text = ?, category = ? WHERE id = ?",
                (text, category, memory_id))
        else:
            cur = self.conn.execute(
                "UPDATE memories SET text = ? WHERE id = ?", (text, memory_id))
        self.conn.commit()
        return cur.rowcount > 0

    def delete_memory(self, memory_id: int) -> bool:
        """Delete one memory (F1.26); True when a row was removed."""
        cur = self.conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
        self.conn.commit()
        return cur.rowcount > 0

    def export_memories(self, path: str) -> int:
        """Export live memories to a JSON file (F1.25); returns count.

        NOTE (PETER 4.1 P2 item 53): this is the legacy PLAINTEXT
        export, kept for backward compatibility (``main.py memory
        export`` and existing callers). Prefer
        :meth:`export_memories_encrypted` for anything that leaves
        the machine, or :meth:`export_memories_plaintext` when you
        explicitly want plaintext — that one warns, so the choice
        is visible instead of silent.
        """
        rows = self.list_memories(limit=10000)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(rows, handle, ensure_ascii=False, indent=2)
        return len(rows)

    # -- encrypted export / import (PETER 4.1 P2 item 53) --------------
    # Stdlib only: PBKDF2-HMAC-SHA256 key derivation (hashlib) +
    # an HMAC-SHA256 keystream XOR "cipher" + HMAC-SHA256 integrity
    # tag. This is NOT AES — there is no AES in the standard library
    # — and it must not be presented as such. What it does provide:
    # the payload is unreadable without the key, and any tampering
    # (or a wrong key) fails the integrity check BEFORE anything is
    # imported.
    #
    # Key selection (DECISION 1): by default the DEVICE key is used
    # — generated on first run by :func:`get_or_create_device_key`
    # and stored mode 0600 in the profile directory — because Peter
    # runs unattended and a passphrase prompt on every start would
    # break that. A passphrase remains an OPT-IN: pass one and it
    # is used exactly as before, never stored, never written to
    # disk, never logged. The envelope records which source was
    # used (``"key_source"``: ``"device"`` or ``"passphrase"``) so
    # an import with the wrong source fails with a clear error
    # instead of a misleading "wrong passphrase". Envelopes written
    # before this field existed have no ``key_source`` and import
    # as passphrase exports, as they were. Device-key envelopes
    # also record ``"key_generation"`` (item 6.3): after a key
    # rotation the import picks the current or the preserved
    # previous key by generation; envelopes without the field
    # import as the current generation.
    # Item 37 (encrypted memory at rest) is a separate, BLOCKED
    # decision about a user-held key for the live database — this
    # export encryption does NOT pre-empt it: the live store stays
    # exactly as it was.
    def export_memories_encrypted(self, path: str,
                                  passphrase: str | None = None,
                                  directory: str | None = None) -> int:
        """Export live memories ENCRYPTED.

        Returns the exported count. The file is a JSON envelope
        (``peter-memories-encrypted-v1``) holding the salt, the
        ciphertext and its HMAC tag, all base64 — the plaintext
        never touches the file. The output file is written mode
        0600.

        Key, by default the DEVICE key (DECISION 1): with no
        ``passphrase`` the key is loaded (or generated on first
        run) by :func:`get_or_create_device_key` from the profile
        directory (``directory`` overrides it, mainly for tests).
        Pass a ``passphrase`` to opt in to the passphrase path
        instead — it is used exactly as before and never stored.
        An explicitly empty passphrase is refused.
        """
        if passphrase is not None and not passphrase:
            raise ValueError(
                "an export passphrase is required — encrypted export "
                "refuses to run without one")
        rows = self.list_memories(limit=10000)
        plaintext = json.dumps(rows, ensure_ascii=False).encode("utf-8")
        salt = os.urandom(_EXPORT_SALT_BYTES)
        if passphrase is None:
            device_key = get_or_create_device_key(directory)
            enc_key, mac_key = _derive_export_keys_from_bytes(
                device_key, salt)
            key_source = "device"
            # Item 6.3: record which key generation sealed this, so
            # it stays importable after a rotation.
            key_generation = _read_key_generation(
                directory or profile_dir())
        else:
            enc_key, mac_key = _derive_export_keys(passphrase, salt)
            key_source = "passphrase"
            key_generation = None
        envelope = _seal_envelope(
            plaintext, enc_key, mac_key, salt, key_source=key_source,
            key_generation=key_generation)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(envelope, handle, indent=2)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return len(rows)

    def export_memories_plaintext(self, path: str) -> int:
        """Explicit PLAINTEXT export (opt-in only, with a warning).

        Same file as :meth:`export_memories`, but the caller has to
        say so by calling this name, and a warning is issued: the
        file contains the memories readable by anyone who can read
        the file. Use :meth:`export_memories_encrypted` whenever
        the export leaves this machine.
        """
        warnings.warn(
            "Plaintext memory export: the file contains your memories "
            "readable by anyone who can read it. Prefer "
            "export_memories_encrypted when the "
            "export leaves this machine.",
            UserWarning, stacklevel=2)
        return self.export_memories(path)

    def import_memories_encrypted(self, path: str,
                                  passphrase: str | None = None,
                                  directory: str | None = None) -> int:
        """Import memories from an encrypted export (item 53).

        The integrity tag is verified BEFORE any decryption or
        import, so a wrong key — or a tampered file — fails cleanly
        with ValueError and imports NOTHING.

        Key, by default the DEVICE key (DECISION 1): with no
        ``passphrase`` the key is loaded by
        :func:`get_or_create_device_key` from the profile directory
        (``directory`` overrides it, mainly for tests). Pass a
        ``passphrase`` to import an export that was made with one.
        The envelope's ``key_source`` decides which is expected:
        a device-key export imported with a passphrase (or a
        passphrase export imported without one) fails with a clear
        error instead of a misleading "wrong passphrase". Exports
        written before ``key_source`` existed are treated as
        passphrase exports and still require one. A device-key
        export's ``key_generation`` (item 6.3) picks the current or
        the preserved previous key; an export without the field
        imports as the current generation. Raises
        ValueError on a non-encrypted file, an unknown envelope
        format or key source, a failed integrity check, a key
        generation this device no longer keeps, or a
        payload that is not a memory list.
        """
        with open(path, encoding="utf-8") as handle:
            envelope = json.load(handle)
        if not isinstance(envelope, dict) or \
                envelope.get("format") != _ENCRYPTED_EXPORT_FORMAT:
            raise ValueError(
                "not an encrypted Peter memory export — use "
                "import_memories for plaintext exports")
        field_error = ("corrupt encrypted export: missing or "
                       "malformed envelope fields")
        integrity_error = ("wrong passphrase or corrupted export: "
                           "integrity check failed — nothing was "
                           "imported")
        salt, _, _ = _decode_envelope_fields(envelope,
                                             field_error=field_error)
        key_source = envelope.get("key_source", "passphrase")
        if key_source == "device":
            if passphrase is not None:
                raise ValueError(
                    "this export was made with the device key — "
                    "import it without a passphrase")
            # Item 6.3: the envelope's generation picks the key.
            # No generation field (pre-rotation envelope) imports
            # as the current generation, as before.
            generation = envelope.get("key_generation")
            if generation is None:
                device_key = get_or_create_device_key(directory)
            else:
                try:
                    generation = int(generation)
                except (TypeError, ValueError) as exc:
                    raise ValueError(
                        "corrupt encrypted export: bad "
                        "key_generation") from exc
                device_key = get_device_key_for_generation(
                    directory, generation)
            enc_key, mac_key = _derive_export_keys_from_bytes(
                device_key, salt)
        elif key_source == "passphrase":
            if not passphrase:
                raise ValueError(
                    "an import passphrase is required — encrypted "
                    "import refuses to run without one")
            enc_key, mac_key = _derive_export_keys(passphrase, salt)
        else:
            raise ValueError(
                "corrupt encrypted export: unknown key source")
        plaintext = _open_envelope(
            envelope, enc_key, mac_key,
            format_marker=_ENCRYPTED_EXPORT_FORMAT,
            field_error=field_error, integrity_error=integrity_error)
        try:
            rows = json.loads(plaintext.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise ValueError(
                "corrupt encrypted export: payload is not valid "
                "JSON") from exc
        if not isinstance(rows, list):
            raise ValueError(
                "corrupt encrypted export: payload is not a memory list")
        return self._import_memory_rows(rows)

    def _import_memory_rows(self, rows: list) -> int:
        """Shared dedup import loop for plaintext + encrypted rows."""
        added = 0
        for row in rows:
            if not isinstance(row, dict) or not row.get("text"):
                continue
            before = self.conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
            self.add_memory(
                row["text"], category=row.get("category", "general"),
                source=row.get("source", "import"),
                confidence=float(row.get("confidence", 1.0)),
                expires_at=row.get("expires_at"),
                data=json.loads(row["data"]) if isinstance(row.get("data"), str) else row.get("data"),
            )
            after = self.conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
            added += after - before
        return added

    def import_memories(self, path: str) -> int:
        """Import memories from a JSON file (F1.25); returns new count.

        Duplicates (same normalized text + category) are skipped.
        An ENCRYPTED export is refused here with a clear ValueError
        — use :meth:`import_memories_encrypted` with the passphrase
        instead of silently importing nothing.
        """
        with open(path, encoding="utf-8") as handle:
            rows = json.load(handle)
        if isinstance(rows, dict) and \
                rows.get("format") == _ENCRYPTED_EXPORT_FORMAT:
            raise ValueError(
                "this is an encrypted Peter memory export — import it "
                "with import_memories_encrypted (device key by "
                "default, or the passphrase it was exported with)")
        if not isinstance(rows, list):
            raise ValueError("memory export must be a JSON list")
        return self._import_memory_rows(rows)

    def supersede_memory(self, memory_id: int, replacement_id: int) -> None:
        self.conn.execute(
            "UPDATE memories SET superseded_by = ? WHERE id = ?",
            (replacement_id, memory_id))
        self.conn.commit()

    # -- durable scheduler jobs (S5.7) -----------------------------
    def add_job(self, name: str, run_at: str, payload: dict | None = None) -> int:
        cur = self.conn.execute(
            "INSERT INTO jobs(name, run_at, payload) VALUES (?, ?, ?)",
            (name, run_at, json.dumps(payload or {})))
        self.conn.commit()
        return cur.lastrowid

    def due_jobs(self, now: str | None = None) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM jobs WHERE status = 'pending' AND run_at <= ? "
            "ORDER BY run_at", (now or _now(),)).fetchall()
        return [dict(r) for r in rows]

    def mark_job(self, job_id: int, status: str, error: str = "") -> None:
        self.conn.execute(
            "UPDATE jobs SET status = ?, last_run = ?, last_error = ? WHERE id = ?",
            (status, _now(), error, job_id))
        self.conn.commit()

    # -- goals (Phase 6, 3E.35) --------------------------------------
    def add_goal(self, title: str, target: float, unit: str = "",
                 deadline: str | None = None,
                 milestones: list[str] | None = None,
                 created_at: str | None = None) -> int:
        """Insert a goal + its milestones; returns the goal id."""
        cur = self.conn.execute(
            "INSERT INTO goals(title, target, unit, current, deadline, "
            "created_at, data) VALUES (?, ?, ?, 0, ?, ?, '{}')",
            (title, target, unit, deadline,
             created_at or _now()[:10]))
        goal_id = cur.lastrowid
        for name in milestones or []:
            self.conn.execute(
                "INSERT INTO goal_milestones(goal_id, title, done) "
                "VALUES (?, ?, 0)", (goal_id, name))
        self.conn.commit()
        return goal_id

    def list_goals(self) -> list[dict]:
        """All goals, each with a ``milestones`` list of dicts."""
        rows = self.conn.execute(
            "SELECT * FROM goals ORDER BY id").fetchall()
        goals = []
        for row in rows:
            goal = dict(row)
            goal["milestones"] = [
                dict(m) for m in self.conn.execute(
                    "SELECT id, title, done FROM goal_milestones "
                    "WHERE goal_id = ? ORDER BY id", (goal["id"],)).fetchall()
            ]
            goals.append(goal)
        return goals

    def get_goal(self, goal_id: int) -> dict | None:
        for goal in self.list_goals():
            if goal["id"] == goal_id:
                return goal
        return None

    def update_goal_current(self, goal_id: int, current: float) -> bool:
        cur = self.conn.execute(
            "UPDATE goals SET current = ? WHERE id = ?",
            (current, goal_id))
        self.conn.commit()
        return cur.rowcount > 0

    def set_milestone_done(self, goal_id: int, title: str) -> bool:
        cur = self.conn.execute(
            "UPDATE goal_milestones SET done = 1 WHERE goal_id = ? "
            "AND lower(title) = lower(?)", (goal_id, title.strip()))
        self.conn.commit()
        return cur.rowcount > 0

    def delete_goal(self, goal_id: int) -> bool:
        self.conn.execute(
            "DELETE FROM goal_milestones WHERE goal_id = ?", (goal_id,))
        cur = self.conn.execute(
            "DELETE FROM goals WHERE id = ?", (goal_id,))
        self.conn.commit()
        return cur.rowcount > 0

    # -- smart reminders (Phase 6, 3E.30) ---------------------------
    def add_reminder(self, title: str, due: str,
                     recurrence: str = "none") -> int:
        """Insert a reminder; ``due`` is \"YYYY-MM-DD HH:MM:SS\"."""
        cur = self.conn.execute(
            "INSERT INTO reminders(title, due, recurrence, created_at) "
            "VALUES (?, ?, ?, ?)",
            (title, due, recurrence, _now()))
        self.conn.commit()
        return cur.lastrowid

    def list_reminders(self, active_only: bool = True) -> list[dict]:
        query = "SELECT * FROM reminders"
        if active_only:
            query += " WHERE done = 0"
        rows = self.conn.execute(query + " ORDER BY due, id").fetchall()
        return [dict(r) for r in rows]

    def get_reminder(self, reminder_id: int) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
        return dict(row) if row else None

    def update_reminder(self, reminder_id: int, **fields) -> bool:
        """Update reminder columns (title/due/recurrence/snoozed_until/done)."""
        allowed = {"title", "due", "recurrence", "snoozed_until", "done"}
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            return False
        assignments = ", ".join(f"{k} = ?" for k in updates)
        cur = self.conn.execute(
            f"UPDATE reminders SET {assignments} WHERE id = ?",
            (*updates.values(), reminder_id))
        self.conn.commit()
        return cur.rowcount > 0

    def delete_reminder(self, reminder_id: int) -> bool:
        cur = self.conn.execute(
            "DELETE FROM reminders WHERE id = ?", (reminder_id,))
        self.conn.commit()
        return cur.rowcount > 0


def _typed_import(store: PeterStore, filename: str, data) -> int:
    """Best-effort typed import; returns rows imported (0 on unknown shape)."""
    conn = store.conn
    if filename == "expenses.json" and isinstance(data, list):
        for e in data:
            if isinstance(e, dict) and "amount" in e:
                conn.execute(
                    "INSERT OR IGNORE INTO expenses(amount, note, date, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (float(e["amount"]), str(e.get("note", "")),
                     str(e.get("date", "")), _now()))
        return len(data)
    if filename == "deadlines.json" and isinstance(data, list):
        for d in data:
            if isinstance(d, dict):
                conn.execute(
                    "INSERT INTO deadlines(title, due, created_at, kind) "
                    "VALUES (?, ?, ?, ?)",
                    (str(d.get("title", d.get("text", ""))),
                     str(d.get("due", d.get("date", ""))), _now(),
                     str(d.get("kind", "assignment"))))
        return len(data)
    if filename == "schedules.json" and isinstance(data, list):
        for s in data:
            if isinstance(s, dict):
                conn.execute(
                    "INSERT INTO schedules(text, due, kind) VALUES (?, ?, ?)",
                    (str(s.get("text", s.get("task", ""))),
                     str(s.get("due", s.get("time", ""))),
                     str(s.get("kind", "reminder"))))
        return len(data)
    if filename == "alarms.json" and isinstance(data, list):
        for a in data:
            if isinstance(a, dict):
                conn.execute(
                    "INSERT INTO alarms(time, label, recurring) VALUES (?, ?, ?)",
                    (str(a.get("time", "")), str(a.get("label", "")),
                     str(a.get("recurring", ""))))
        return len(data)
    if filename == "contacts.json":
        items = data.items() if isinstance(data, dict) else (
            [(d.get("name", ""), d.get("phone", "")) for d in data]
            if isinstance(data, list) else [])
        for name, phone in items:
            conn.execute(
                "INSERT INTO contacts(name, phone) VALUES (?, ?)",
                (str(name), str(phone)))
        return len(list(items))
    if filename == "habits.json" and isinstance(data, dict):
        for name, value in data.items():
            streak = value.get("streak", 0) if isinstance(value, dict) else 0
            conn.execute(
                "INSERT OR IGNORE INTO habits(name, streak, data) VALUES (?, ?, ?)",
                (str(name), int(streak), json.dumps(value if isinstance(value, dict) else {})))
        return len(data)
    if filename == "memory.json" and isinstance(data, dict):
        for key, value in data.items():
            store.add_memory(f"{key}: {value}", category="taught",
                             source="memory.json")
        return len(data)
    if filename == "history.json" and isinstance(data, list):
        return 0  # history stays a plain log; raw copy is preserved below
    return 0


def migrate_from_json(store: PeterStore, *source_dirs: str) -> dict:
    """Import legacy JSON state files into the store.

    Returns ``{"imported": {filename: rows}, "preserved": [filenames],
    "skipped": [filenames]}``. Every file found is preserved verbatim
    in ``legacy_files`` even when its shape has no typed importer, so
    the migration can never lose data. Re-running is a no-op for
    unchanged files.
    """
    imported: dict[str, int] = {}
    preserved: list[str] = []
    skipped: list[str] = []
    seen_dirs: list[str] = []
    for source_dir in source_dirs:
        if source_dir and os.path.isdir(source_dir) and source_dir not in seen_dirs:
            seen_dirs.append(source_dir)
    for filename in LEGACY_FILES:
        raw = None
        for source_dir in seen_dirs:
            path = os.path.join(source_dir, filename)
            if os.path.isfile(path):
                with open(path, "r", encoding="utf-8") as f:
                    raw = f.read()
                break
        if raw is None:
            skipped.append(filename)
            continue
        marker = f"migrated:{filename}"
        if store.meta_get(marker) == raw:
            preserved.append(filename)
            continue
        try:
            data = json.loads(raw) if raw.strip() else None
        except ValueError:
            data = None
        with store.conn:
            store.conn.execute(
                "INSERT INTO legacy_files(filename, raw_json, migrated_at) "
                "VALUES (?, ?, ?) ON CONFLICT(filename) DO UPDATE SET "
                "raw_json = excluded.raw_json, migrated_at = excluded.migrated_at",
                (filename, raw, _now()))
            rows = 0
            if data is not None:
                try:
                    rows = _typed_import(store, filename, data)
                except (ValueError, TypeError, sqlite3.Error):
                    rows = 0
            store.meta_set(marker, raw)
            imported[filename] = rows
        preserved.append(filename)
    return {"imported": imported, "preserved": preserved, "skipped": skipped}
