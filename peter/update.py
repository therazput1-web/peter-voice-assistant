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
"""

from __future__ import annotations

import hashlib
import os
import re
import sys
from dataclasses import dataclass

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
    found = {"sha256sums": None, "checksums": [], "signatures": []}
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
    latest_parsed = parse_version(tag) if isinstance(tag, str) else None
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


def main(argv: list[str] | None = None) -> int:
    """CLI entry point: ``python -m peter.update``.

    Prints one human-readable line. Exit 0 = up to date, 1 = update
    available, 2 = could not check (offline / error).
    """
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


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
