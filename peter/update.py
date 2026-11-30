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
"""

from __future__ import annotations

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
    the check could not determine the latest release."""

    status: str  # "update_available" | "up_to_date" | "offline" | "error"
    current_version: str
    latest_version: str | None
    release_url: str | None
    message: str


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

    if latest_parsed > current_parsed:
        return UpdateCheckResult(
            status="update_available",
            current_version=current,
            latest_version=latest,
            release_url=url,
            message=f"Peter {latest} is available (installed: {current}).",
        )
    return UpdateCheckResult(
        status="up_to_date",
        current_version=current,
        latest_version=latest,
        release_url=url,
        message=f"Peter is up to date ({current}).",
    )


def main(argv: list[str] | None = None) -> int:
    """CLI entry point: ``python -m peter.update``.

    Prints one human-readable line. Exit 0 = up to date, 1 = update
    available, 2 = could not check (offline / error).
    """
    result = check_for_update()
    print(result.message)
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
