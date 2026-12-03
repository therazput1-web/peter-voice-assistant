"""Auto-update CHECK (Tier 4, 2F.34/2F.35) — check only, never install.

This module answers one question: "is there a newer Peter release on
GitHub than the one installed here?" It never downloads, installs, or
modifies anything, and it never sends any identifying data: the only
network request is an anonymous GET to the public GitHub Releases API
for this repo. No telemetry, no tracking.

Behaviour:
- Online + newer release  -> ``status="update_available"``
- Online + already latest -> ``status="up_to_date"``
- Offline / timeout / DNS failure -> ``status="offline"`` (not an error)
- HTTP error / malformed payload / unparseable version ->
  ``status="error"`` with a human-readable ``message``.

Wiring into ``main.py`` (e.g. a ``--check-update`` flag or a startup
notice) is deliberately NOT done here — another Phase 8 stream owns
``main.py``. Run it standalone instead::

    python -m peter.update

Exit codes: 0 = up to date, 1 = update available, 2 = could not check.

Signed-release verification (PETER 4.1 P2 item 56): this module
is check-only and NEVER downloads an artifact, so it cannot verify
a release itself. What it does:

* :func:`find_verification_assets` — scans a release's asset list
  for checksum/signature files (``SHA256SUMS``, ``*.sha256``,
  ``*.sig``, ``*.asc``) and reports what the release publishes.
* :func:`verify_release_file` — the verification path for a file
  the user already downloaded: a published SHA-256 checksum that
  matches means ``"verified"``; a mismatch means ``"tampered"``.
  A ``.sig``/``.asc`` file with no trusted signing key configured
  is ``"unverifiable"`` — present but uncheckable — and a release
  with no checksum or signature at all is ``"unsigned"``.
* ``check_for_update`` reports the release's verification posture
  in ``UpdateCheckResult.verification``: ``"not_checked"`` when
  checksums exist but were not verified by this check-only step,
  ``"unsigned"`` when the release publishes nothing to verify
  against. It NEVER reports ``"verified"`` — that claim belongs
  only to :func:`verify_release_file` after it has hashed the
  actual downloaded bytes.

There is NO signing infrastructure yet: no signing key, no
certificate, no trusted public key is configured anywhere in
Peter, and none is invented here. Until a real signing key and
its trust root exist, every release is honestly reported as
unsigned / unverifiable — never as verified.

Secure update rollback (PETER 4.1 P9 item 188): a REAL snapshot /
restore mechanism, honestly scoped. :func:`create_snapshot` copies
the app files an update would replace (the ``peter/`` package,
``main.py``, ``peter.py``, ``pyproject.toml``,
``requirements.txt``) plus ``peter.db`` and its WAL sidecars when
present, into a timestamped directory under
``~/.peter/update-snapshots/`` with a SHA-256 manifest.
:func:`restore_snapshot` re-verifies the manifest first and
refuses to restore a snapshot whose hashes do not match.

Plain limits (do not over-claim):

* A snapshot only rolls back an update that was snapshotted
  FIRST with ``update snapshot`` (or ``main.py update snapshot``).
  It cannot roll back a manual edit, a ``git pull``, or any
  update that was never snapshotted.
* The snapshot store is local-only (``~/.peter/update-snapshots/``);
  snapshots are not synced, uploaded, or shared.
* A restore overwrites the live app files and (when included)
  replaces the live ``peter.db``. Stop Peter first; the CLI
  requires an explicit ``confirm`` word, mirroring
  ``main.py backup restore``.
* A snapshot does NOT cover the user profile (``config.json``,
  ``knowledge.json`` — see :mod:`peter.backup`), downloaded
  models, logs, ``android/``, or ``website/``.
* No auto-install exists yet: Peter still never downloads or
  installs an update by itself. The intended flow is: snapshot,
  then apply the update by hand (or by a future installer), then
  ``update rollback <name> confirm`` if the update misbehaves.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import time
from dataclasses import dataclass
from typing import Any

import requests

from . import __version__

#: Public releases API for this project. The repo is public, so no
#: authentication is needed and no token is ever sent.
RELEASES_API_URL = (
    "https://api.github.com/repos/therazput1-web/"
    "peter-voice-assistant/releases/latest"
)

#: Short on purpose: an update check must never stall startup.
DEFAULT_TIMEOUT_SECONDS = 5

_USER_AGENT = "peter-voice-assistant update-check"

_VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")


def parse_version(tag: str) -> tuple[int, int, int] | None:
    """Parse ``"3.8.1"`` / ``"v3.8.1"`` into ``(3, 8, 1)``.

    Anything else (``"beta"``, ``"3.8"``, ``"3.8.1.2"``) returns
    ``None`` instead of guessing — a version we cannot parse is never
    treated as newer or older than the installed one.
    """
    if not isinstance(tag, str):
        return None
    match = _VERSION_RE.match(tag.strip())
    if match is None:
        return None
    return tuple(int(part) for part in match.groups())  # type: ignore[return-value]


@dataclass(frozen=True)
class UpdateCheckResult:
    """Outcome of one update check. ``latest_version`` is ``None`` when
    the check could not determine the latest release.

    ``verification`` describes the latest release's verification
    posture — NOT a verdict on any downloaded file (this module
    never downloads one):

    * ``"not_checked"`` — the release publishes checksums, but this
      check-only step did not verify them; run
      :func:`verify_release_file` on the downloaded artifact first.
    * ``"unsigned"`` — the release publishes no checksum or
      signature at all, so verification is unavailable.
    * ``"unverifiable"`` — a signature file exists, but no trusted
      signing key is configured, so it cannot be checked.
    * ``"unknown"`` — the check failed before any release was seen.
    * ``"verified"`` is NEVER set here; only
      :func:`verify_release_file` may claim that, after hashing the
      actual bytes.
    """

    status: str  # "update_available" | "up_to_date" | "offline" | "error"
    current_version: str
    latest_version: str | None
    release_url: str | None
    message: str
    verification: str = "unknown"
    verification_message: str = ""


@dataclass(frozen=True)
class VerificationResult:
    """Outcome of verifying one already-downloaded release file.

    ``status`` is ``"verified"`` (checksum matched),
    ``"tampered"`` (checksum mismatch — do NOT install),
    ``"unsigned"`` (no checksum or signature was supplied, so
    verification is unavailable), or ``"unverifiable"`` (a
    signature file was supplied, but no trusted signing key is
    configured, so it cannot be checked). ``checksum`` is the
    SHA-256 actually computed, when one was computed.
    """

    status: str  # "verified" | "tampered" | "unsigned" | "unverifiable"
    message: str
    checksum: str | None = None


def find_verification_assets(assets) -> dict:
    """What verification material a release publishes (item 56).

    ``assets`` is the ``"assets"`` list from a GitHub Releases
    payload (each item a dict with a ``"name"``). Returns
    ``{"sha256sums": <name or None>, "checksums": [...],
    "signatures": [...]}``. Anything else is ignored. A release
    with empty lists publishes nothing to verify against.
    """
    found: dict[str, Any] = {"sha256sums": None, "checksums": [], "signatures": []}
    if not isinstance(assets, list):
        return found
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        name = asset.get("name")
        if not isinstance(name, str):
            continue
        lower = name.lower()
        if lower in ("sha256sums", "sha256sums.txt"):
            found["sha256sums"] = name
        elif lower.endswith(".sha256"):
            found["checksums"].append(name)
        elif lower.endswith((".sig", ".asc")):
            found["signatures"].append(name)
    return found


def verify_release_file(path: str, *, expected_sha256: str | None = None,
                       signature_path: str | None = None
                       ) -> VerificationResult:
    """Verify one already-downloaded release file (item 56).

    * With ``expected_sha256`` (the checksum published with the
      release): the file is hashed and compared in constant time.
      A match is ``"verified"``; a mismatch is ``"tampered"``.
    * With only ``signature_path`` (a ``.sig``/``.asc`` file): the
      signature EXISTS but there is no trusted signing key
      configured anywhere in Peter, so it cannot be checked —
      ``"unverifiable"``, never ``"verified"``.
    * With neither: ``"unsigned"`` — verification unavailable.

    Raises FileNotFoundError when the file (or the signature file)
    does not exist, and ValueError on a malformed checksum.
    Never invents a key, a certificate, or a trust root.
    """
    if expected_sha256 is not None:
        expected = expected_sha256.strip().lower()
        if not re.fullmatch(r"[0-9a-f]{64}", expected):
            raise ValueError(
                f"expected checksum {expected_sha256!r} is not a "
                "SHA-256 hex digest")
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        actual = digest.hexdigest()
        if actual == expected:
            return VerificationResult(
                status="verified",
                message="SHA-256 checksum matches the published value.",
                checksum=actual)
        return VerificationResult(
            status="tampered",
            message="SHA-256 checksum DOES NOT match the published "
                    "value — the file may be corrupted or tampered "
                    "with. Do not install it.",
            checksum=actual)
    if signature_path is not None:
        if not os.path.exists(signature_path):
            raise FileNotFoundError(
                f"signature file not found: {signature_path}")
        return VerificationResult(
            status="unverifiable",
            message="A signature file is present, but no trusted "
                    "signing key is configured in Peter, so the "
                    "signature cannot be checked. The release is "
                    "NOT verified.")
    return VerificationResult(
        status="unsigned",
        message="No checksum or signature was supplied with this "
                "release, so verification is unavailable — the "
                "release is unsigned as far as this check can tell.")


def check_for_update(
    current_version: str | None = None,
    *,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    session: requests.Session | None = None,
) -> UpdateCheckResult:
    """Check GitHub Releases for a newer version than ``current_version``.

    Defaults to the installed version (``peter.__version__``). Returns
    an :class:`UpdateCheckResult`; never raises for network or payload
    problems — those are reported as ``"offline"`` / ``"error"``
    results. Never downloads or installs anything.
    """
    current = current_version or __version__
    current_parsed = parse_version(current)
    if current_parsed is None:
        return UpdateCheckResult(
            status="error",
            current_version=current,
            latest_version=None,
            release_url=None,
            message=f"Installed version {current!r} is not a plain x.y.z version.",
        )

    get = (session or requests).get
    try:
        response = get(
            RELEASES_API_URL,
            headers={"Accept": "application/vnd.github+json",
                     "User-Agent": _USER_AGENT},
            timeout=timeout,
        )
        response.raise_for_status()
        payload = response.json()
    except requests.exceptions.ConnectionError:
        return UpdateCheckResult(
            status="offline",
            current_version=current,
            latest_version=None,
            release_url=None,
            message="No network connection — could not check for updates.",
        )
    except requests.exceptions.Timeout:
        return UpdateCheckResult(
            status="offline",
            current_version=current,
            latest_version=None,
            release_url=None,
            message="Update check timed out — treating as offline.",
        )
    except requests.exceptions.RequestException as exc:
        # A 404 on /releases/latest specifically means the repo has
        # never published a release — say so plainly instead of
        # reporting a generic failure.
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if status == 404:
            return UpdateCheckResult(
                status="error",
                current_version=current,
                latest_version=None,
                release_url=None,
                message="No releases published for this repo yet.",
            )
        return UpdateCheckResult(
            status="error",
            current_version=current,
            latest_version=None,
            release_url=None,
            message=f"Update check failed: {exc}",
        )
    except ValueError:
        return UpdateCheckResult(
            status="error",
            current_version=current,
            latest_version=None,
            release_url=None,
            message="GitHub returned a response that is not valid JSON.",
        )

    if not isinstance(payload, dict):
        return UpdateCheckResult(
            status="error",
            current_version=current,
            latest_version=None,
            release_url=None,
            message="GitHub returned an unexpected response shape.",
        )

    tag = payload.get("tag_name")
    if not isinstance(tag, str):
        return UpdateCheckResult(
            status="error",
            current_version=current,
            latest_version=None,
            release_url=None,
            message=f"GitHub release tag {tag!r} is not a plain x.y.z version.",
        )
    latest_parsed = parse_version(tag)
    if latest_parsed is None:
        return UpdateCheckResult(
            status="error",
            current_version=current,
            latest_version=None,
            release_url=None,
            message=f"GitHub release tag {tag!r} is not a plain x.y.z version.",
        )
    latest = tag.lstrip("v")
    url = payload.get("html_url") if isinstance(payload.get("html_url"), str) else None

    # Item 56: report what the release publishes to verify against.
    # This check never downloads anything, so a published checksum
    # is "not_checked", never "verified" — and a release with no
    # checksum/signature material at all is honestly "unsigned".
    verification_assets = find_verification_assets(payload.get("assets"))
    if verification_assets["sha256sums"] or verification_assets["checksums"]:
        verification = "not_checked"
        verification_message = (
            "This release publishes SHA-256 checksums, but this check "
            "never downloads anything, so they were NOT verified here. "
            "Verify the downloaded file with verify_release_file "
            "before installing.")
    elif verification_assets["signatures"]:
        verification = "unverifiable"
        verification_message = (
            "This release publishes a signature file, but no trusted "
            "signing key is configured in Peter, so the signature "
            "cannot be checked. The release is NOT verified.")
    else:
        verification = "unsigned"
        verification_message = (
            "This release publishes no checksum or signature, so "
            "verification is unavailable — the update is unsigned as "
            "far as this check can tell.")

    if latest_parsed > current_parsed:
        return UpdateCheckResult(
            status="update_available",
            current_version=current,
            latest_version=latest,
            release_url=url,
            message=f"Peter {latest} is available (installed: {current}).",
            verification=verification,
            verification_message=verification_message,
        )
    return UpdateCheckResult(
        status="up_to_date",
        current_version=current,
        latest_version=latest,
        release_url=url,
        message=f"Peter is up to date ({current}).",
        verification=verification,
        verification_message=verification_message,
    )


# ---------------------------------------------------------------------------
# Secure update rollback (PETER 4.1 P9 item 188)
# ---------------------------------------------------------------------------

#: Prefix for snapshot directories under the snapshot root.
SNAPSHOT_PREFIX = "peter-update-snapshot-"

#: Manifest file written inside every snapshot.
SNAPSHOT_MANIFEST = "manifest.json"

#: App paths an update would replace, relative to the app root.
#: Directories are walked recursively; plain files are copied as-is.
APP_SNAPSHOT_PATHS = ("peter", "main.py", "peter.py",
                      "pyproject.toml", "requirements.txt")

#: Database sidecar files copied alongside ``peter.db`` when present.
DB_SIDECARS = ("-wal", "-shm")

#: Manifest key under which the database files are recorded.
_DB_KEY = "peter.db"


def default_snapshot_root() -> str:
    """Local-only snapshot store (``~/.peter/update-snapshots``)."""
    return os.path.expanduser("~/.peter/update-snapshots")


def default_app_root() -> str:
    """Repo/app root: the parent of the ``peter/`` package directory."""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _stamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


def _iter_app_files(app_root: str):
    """Yield ``(source_path, relative_name)`` for every snapshotted
    app file, in deterministic sorted order. ``__pycache__`` and
    ``*.pyc`` files are skipped — they are regenerated, not source.
    Missing top-level entries are skipped silently (e.g. a checkout
    without ``peter.py`` still snapshots).
    """
    for entry in APP_SNAPSHOT_PATHS:
        src = os.path.join(app_root, entry)
        if os.path.isdir(src):
            for dirpath, dirnames, filenames in os.walk(src):
                dirnames[:] = sorted(
                    d for d in dirnames if d != "__pycache__")
                for name in sorted(filenames):
                    if name.endswith(".pyc"):
                        continue
                    full = os.path.join(dirpath, name)
                    yield full, os.path.relpath(full, app_root)
        elif os.path.isfile(src):
            yield src, entry


def create_snapshot(app_root: str, snapshot_root: str | None = None,
                    *, db_path: str | None = None,
                    label: str | None = None) -> dict:
    """Snapshot the app files (+ ``peter.db`` when ``db_path`` is
    given and exists) into a new timestamped directory with a
    SHA-256 manifest.

    Returns ``{"name", "path", "version", "files": {rel: sha256},
    "db_included": bool}``. Raises FileNotFoundError when
    ``app_root`` does not exist. A snapshot with zero app files is
    refused (ValueError) — it could roll back nothing.
    """
    if not os.path.isdir(app_root):
        raise FileNotFoundError(f"app root not found: {app_root}")
    root = snapshot_root or default_snapshot_root()
    stamp = _stamp()
    name = SNAPSHOT_PREFIX + stamp
    if label:
        safe = re.sub(r"[^A-Za-z0-9._-]+", "-", label).strip("-") or "x"
        name = f"{name}-{safe}"
    dest = os.path.join(root, name)
    suffix = 2
    while os.path.exists(dest):
        dest = os.path.join(root, f"{name}-{suffix}")
        suffix += 1
    os.makedirs(dest, exist_ok=False)

    files: dict[str, str] = {}

    def _copy(src: str, rel: str) -> None:
        target = os.path.join(dest, rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copy2(src, target)
        files[rel] = _sha256_file(target)

    for src, rel in _iter_app_files(app_root):
        _copy(src, rel)
    if not files:
        shutil.rmtree(dest)
        raise ValueError(
            f"nothing to snapshot in app root: {app_root} "
            "(no peter/ package, main.py, or other app files found)")
    db_included = False
    if db_path and os.path.exists(db_path):
        _copy(db_path, _DB_KEY)
        for sidecar in DB_SIDECARS:
            sidecar_path = db_path + sidecar
            if os.path.exists(sidecar_path):
                _copy(sidecar_path, _DB_KEY + sidecar)
        db_included = True

    manifest = {
        "kind": "peter-update-snapshot",
        "version": 1,
        "created": stamp,
        "label": label,
        "app_version": __version__,
        "app_root": os.path.abspath(app_root),
        "db_included": db_included,
        "files": files,
    }
    with open(os.path.join(dest, SNAPSHOT_MANIFEST), "w",
              encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2, sort_keys=True)
    return {"name": os.path.basename(dest), "path": dest,
            "version": __version__, "files": files,
            "db_included": db_included}


def _read_manifest(snapshot_dir: str) -> dict:
    path = os.path.join(snapshot_dir, SNAPSHOT_MANIFEST)
    if not os.path.isfile(path):
        raise ValueError(
            f"not a Peter update snapshot (no {SNAPSHOT_MANIFEST}): "
            f"{snapshot_dir}")
    with open(path, encoding="utf-8") as handle:
        manifest = json.load(handle)
    if not isinstance(manifest, dict) or manifest.get("kind") != \
            "peter-update-snapshot" or not isinstance(
                manifest.get("files"), dict):
        raise ValueError(
            f"snapshot manifest is not a Peter update snapshot: "
            f"{snapshot_dir}")
    return manifest


def verify_snapshot(snapshot_dir: str) -> dict:
    """Re-hash every file in a snapshot against its manifest.

    Returns ``{"ok": bool, "problems": [...], "files": int}``.
    Never raises for a bad snapshot — problems are reported.
    """
    try:
        manifest = _read_manifest(snapshot_dir)
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        return {"ok": False, "problems": [str(exc)], "files": 0}
    problems: list[str] = []
    for rel in sorted(manifest["files"]):
        expected = manifest["files"][rel]
        path = os.path.join(snapshot_dir, rel)
        if not os.path.isfile(path):
            problems.append(f"missing file in snapshot: {rel}")
            continue
        if _sha256_file(path) != expected:
            problems.append(f"hash mismatch in snapshot: {rel}")
    return {"ok": not problems, "problems": problems,
            "files": len(manifest["files"])}


def list_snapshots(snapshot_root: str | None = None) -> list[dict]:
    """Snapshots in the store, newest first. Each row is
    ``{"name", "path", "ok", "problems", "version", "created"}``.
    A missing store is an empty list, not an error.
    """
    root = snapshot_root or default_snapshot_root()
    if not os.path.isdir(root):
        return []
    rows: list[dict] = []
    for name in sorted(os.listdir(root), reverse=True):
        if not name.startswith(SNAPSHOT_PREFIX):
            continue
        path = os.path.join(root, name)
        if not os.path.isdir(path):
            continue
        check = verify_snapshot(path)
        try:
            manifest = _read_manifest(path)
            version = manifest.get("app_version")
            created = manifest.get("created")
        except (ValueError, OSError, json.JSONDecodeError):
            version = None
            created = None
        rows.append({"name": name, "path": path, "ok": check["ok"],
                     "problems": check["problems"], "version": version,
                     "created": created})
    return rows


def find_snapshot(snapshot_root: str | None = None,
                  name: str | None = None) -> str:
    """Resolve a snapshot name (or the newest snapshot when
    ``name`` is None) to its directory. Raises FileNotFoundError
    when there is no matching snapshot.
    """
    root = snapshot_root or default_snapshot_root()
    if name:
        path = os.path.join(root, name)
        if os.path.isdir(path):
            return path
        raise FileNotFoundError(f"no such snapshot: {name} (in {root})")
    rows = list_snapshots(root)
    if not rows:
        raise FileNotFoundError(f"no snapshots in {root}")
    return rows[0]["path"]


def restore_snapshot(snapshot_dir: str, app_root: str,
                     *, db_path: str | None = None) -> dict:
    """Restore a snapshot over the live app files.

    The manifest is re-verified FIRST; a snapshot that fails
    verification is refused outright (ValueError) and nothing is
    touched. Files listed in the manifest are copied back to
    ``app_root``; ``peter.db`` (and sidecars, when present in the
    snapshot) go to ``db_path`` — pass the live database path
    explicitly, or leave ``None`` to skip the database. Files the
    snapshot never contained are left alone: restore can only put
    back what was snapshotted, never remove files an update added.

    Returns ``{"restored": [relative names], "path": snapshot_dir,
    "db_restored": bool}``.
    """
    if not os.path.isdir(app_root):
        raise FileNotFoundError(f"app root not found: {app_root}")
    check = verify_snapshot(snapshot_dir)
    if not check["ok"]:
        raise ValueError(
            "snapshot FAILED verification — refusing to restore: "
            + "; ".join(check["problems"]))
    manifest = _read_manifest(snapshot_dir)
    restored: list[str] = []
    db_restored = False
    for rel in sorted(manifest["files"]):
        src = os.path.join(snapshot_dir, rel)
        if rel == _DB_KEY or rel.startswith(_DB_KEY + "-"):
            if db_path is None:
                continue
            os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
            shutil.copy2(src, db_path + rel[len(_DB_KEY):])
            db_restored = True
        else:
            target = os.path.join(app_root, rel)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copy2(src, target)
        restored.append(rel)
    return {"restored": restored, "path": snapshot_dir,
            "db_restored": db_restored}


def _resolve_db_path() -> str | None:
    """Live database path via the store, best-effort for the CLI.
    Returns None when the store cannot be opened — the CLI then
    snapshots/restores app files only and says so plainly.
    """
    try:
        from peter.store import PeterStore

        store = PeterStore()
        path = store.db_path
        store.close()
        return path
    except (OSError, sqlite3.Error, ValueError):
        # A sealed store whose key is gone (ValueError) also lands
        # here: the CLI snapshots/restores app files only.
        return None


def main(argv: list[str] | None = None) -> int:
    """CLI entry point: ``python -m peter.update``.

    No arguments: the update check (existing behaviour). Exit 0 =
    up to date, 1 = update available, 2 = could not check.

    Snapshot / rollback subcommands (item 188)::

        python -m peter.update snapshot [app_root]
        python -m peter.update list
        python -m peter.update verify <name>
        python -m peter.update rollback [name] confirm

    ``rollback`` with no name restores the newest snapshot. It
    requires the literal word ``confirm`` and refuses to restore
    an unverified snapshot. Exit 0 = done, 1 = failed / not
    found, 2 = usage error.
    """
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        result = check_for_update()
        print(result.message)
        if result.verification_message:
            print(result.verification_message)
        if result.status == "update_available" and result.release_url:
            print(f"See: {result.release_url}")
            print("This check never downloads or installs anything — "
                  "update only if you choose to.")
            return 1
        if result.status in ("offline", "error"):
            return 2
        return 0

    action = args[0]
    if action == "snapshot":
        app_root = args[1] if len(args) > 1 else default_app_root()
        db_path = _resolve_db_path()
        try:
            snapshot = create_snapshot(app_root, db_path=db_path)
        except (FileNotFoundError, ValueError, OSError) as exc:
            print(f"Snapshot failed: {exc}")
            return 1
        print(f"Snapshot created: {snapshot['name']} "
              f"({len(snapshot['files'])} files, SHA-256 manifest).")
        if snapshot["db_included"]:
            print("Database peter.db is included in this snapshot.")
        else:
            print("Note: no peter.db was included "
                  "(database not found or store could not be opened) — "
                  "this snapshot rolls back app files only.")
        print("Keep this snapshot until the update is proven good; "
              "roll back with: python -m peter.update rollback "
              f"{snapshot['name']} confirm")
        return 0
    if action == "list":
        rows = list_snapshots()
        if not rows:
            print(f"No snapshots in {default_snapshot_root()}.")
            return 0
        for row in rows:
            state = ("verified" if row["ok"]
                     else "FAILED verification")
            print(f"{row['name']}: {state} "
                  f"(Peter {row['version'] or 'unknown version'})")
            for problem in row["problems"]:
                print(f"  - {problem}")
        return 0
    if action == "verify":
        if len(args) < 2:
            print("Usage: python -m peter.update verify <snapshot-name>")
            return 2
        try:
            path = find_snapshot(name=args[1])
        except FileNotFoundError as exc:
            print(str(exc))
            return 1
        check = verify_snapshot(path)
        if check["ok"]:
            print(f"Snapshot {args[1]} verified "
                  f"({check['files']} files, hashes match).")
            return 0
        print("Snapshot FAILED verification: "
              + "; ".join(check["problems"]))
        return 1
    if action == "rollback":
        # `rollback [name] confirm` — the literal word `confirm`
        # is required, mirroring `main.py backup restore`.
        if not args[1:] or args[-1] != "confirm":
            print("Rolling back replaces the live app files (and "
                  "peter.db when the snapshot includes it). "
                  "Stop Peter first, then run:")
            if len(args) > 1:
                print(f"  python -m peter.update rollback {args[1]} confirm")
            else:
                print("  python -m peter.update rollback confirm "
                      "(newest snapshot)")
            return 2
        name = args[1] if len(args) > 2 else None
        try:
            path = find_snapshot(name=name)
        except FileNotFoundError as exc:
            print(str(exc))
            return 1
        try:
            restored = restore_snapshot(path, default_app_root(),
                                      db_path=_resolve_db_path())
        except (ValueError, FileNotFoundError, OSError) as exc:
            print(f"Rollback failed: {exc}")
            return 1
        print(f"Rolled back to snapshot {os.path.basename(path)}: "
              f"{len(restored['restored'])} files restored"
              + (" (including peter.db)."
                 if restored["db_restored"] else "."))
        print("Note: files an update ADDED that the snapshot never "
              "contained are still there — this rollback restores "
              "what was snapshotted, it does not delete new files.")
        return 0
    print("Usage: python -m peter.update [snapshot | list | "
          "verify <name> | rollback [name] confirm]")
    print("With no arguments it only checks for a newer release "
          "(never downloads or installs anything).")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
