"""Supply-chain protection (PETER 5.0 Section 10, item 10.27).

``requirements.lock`` is the hashed, exact-pin closure of
``requirements.txt`` + ``requirements-dev.txt`` (pip-compile
--generate-hashes, 2 Dec 2026). These tests enforce its freshness
so the lock cannot silently rot:

- every pin carries at least one sha256 hash (hash verification,
  not just version pins);
- every requirement is pinned in the lock, at the required version
  where one is stated;
- every package installed in the running environment matches the
  lock, except the documented drift allowlist below;
- the lock header still carries the known pip-audit triage note
  for the load-bearing setuptools pin (bumping setuptools without
  updating the triage is a fail, not a quiet fix).

The check runs against the live environment, so it enforces the
lock in CI (``pytest tests/``) as well as locally.
"""

import importlib.metadata as metadata
import os
import re

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _parse_lock() -> tuple[dict, dict]:
    """(pins, hashes): name -> version, name -> [sha256, ...].

    pip-compile can qualify a pin with extras
    (``cachecontrol[filecache]==0.15.0``) — the name pattern
    allows an optional ``[...]`` so those pins are counted too.
    """
    pins: dict[str, str] = {}
    hashes: dict[str, list[str]] = {}
    name = None
    with open(os.path.join(REPO_ROOT, "requirements.lock"),
              encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            match = re.match(
                r"^([A-Za-z0-9_.\-]+)(?:\[.*\])?==([^\s;]+)", line)
            if match:
                name = _norm(match.group(1))
                pins[name] = match.group(2)
                hashes.setdefault(name, [])
                continue
            digest = re.match(r"^--hash=sha256:([0-9a-f]{64})$", line)
            if digest and name:
                hashes[name].append(digest.group(1))
    return pins, hashes


def _parse_requirements(path: str) -> dict:
    """name -> pinned version (None when unpinned). Follows -r."""
    reqs: dict[str, str | None] = {}
    with open(os.path.join(REPO_ROOT, path), encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("-r "):
                reqs.update(_parse_requirements(line[3:].strip()))
                continue
            match = re.match(
                r"^([A-Za-z0-9_.\-]+)(?:\[.*\])?(?:==([^\s;]+))?", line)
            if match:
                reqs[_norm(match.group(1))] = match.group(2)
    return reqs


#: Installed-vs-lock drift that is documented and deliberate —
#: name -> locked version. Anything else that differs is a fail.
ALLOWED_DRIFT = {
    # Lock is ahead of the main test venv (8.3.4): the 9.0.3
    # upgrade was verified in the isolated trial venv
    # (peter-73-pytest9-venv) and the venv upgrade is still pending.
    "pytest": "9.0.3",
    # Runs from the 7.3 tools venv; not installed in the test venv.
    "bandit": "1.9.4",
    # The installer itself: the venv's pip is whatever created it
    # (24.0); the lock records the pip-compile run's pip (26.3).
    "pip": "26.3",
    # CI runners resolve soupsieve 4.1.4 (transitive dep, no direct
    # pin anywhere) while the lock pins 4.1.3; the local test venv
    # has 4.1.3, so this drift only shows in CI (run 46926867525).
    # Remove this entry when the lock is regenerated with 4.1.4.
    "soupsieve": "4.1.3",
    # numpy 2.5.5 requires Python >=3.12, so the CI 3.11 job
    # resolves the latest 3.11-compatible release, 2.4.6, while the
    # lock (generated on 3.12) pins 2.5.5. Same class of drift as
    # soupsieve; shows only in CI (run 47049687634).
    "numpy": "2.5.5",
    # setuptools is pre-installed with the runner's Python
    # (79.0.1 on the 3.11 runner) and nothing in
    # requirements-dev.txt upgrades it; the lock pins 80.10.2
    # because of the setuptools<81 cap (webrtcvad imports
    # pkg_resources). Same class as pip — the environment's
    # build tool is whatever the Python install shipped.
    # Shows only in CI (run 47068264920).
    "setuptools": "80.10.2",
}


def test_lockfile_pins_have_hashes() -> None:
    pins, hashes = _parse_lock()
    assert len(pins) == 67
    missing = [name for name in pins if not hashes.get(name)]
    assert missing == [], f"pins without sha256 hashes: {missing}"
    for name, digests in hashes.items():
        assert len(digests) >= 1
        assert len(set(digests)) == len(digests)


def test_lockfile_pins_every_requirement() -> None:
    pins, _ = _parse_lock()
    reqs = _parse_requirements("requirements-dev.txt")
    assert len(reqs) > 10
    for name, version in reqs.items():
        assert name in pins, f"requirement not pinned in lock: {name}"
        if version is not None:
            assert pins[name] == version, (
                f"{name}: lock pins {pins[name]} but requirements "
                f"state {version}")


def test_installed_packages_match_lock() -> None:
    pins, _ = _parse_lock()
    for name, locked in sorted(pins.items()):
        try:
            installed = metadata.version(name)
        except metadata.PackageNotFoundError:
            # Not installed in this environment (a requirement the
            # venv never installed, e.g. pyautogui on Linux, or an
            # allowlisted drift such as bandit) — nothing to compare.
            continue
        if installed != locked:
            assert name in ALLOWED_DRIFT, (
                f"{name}: installed {installed} != locked {locked} "
                f"(not in the documented drift allowlist)")
            assert ALLOWED_DRIFT[name] == locked


def test_lockfile_header_carries_the_audit_triage() -> None:
    """The setuptools triage note must survive a regeneration.

    setuptools==80.10.2 carries 3 known pip-audit findings that
    are unfixable without dropping webrtcvad. If the pin is ever
    bumped, this note must be updated with it — a regeneration
    that silently drops the note fails here.
    """
    pins, _ = _parse_lock()
    assert pins["setuptools"] == "80.10.2"
    with open(os.path.join(REPO_ROOT, "requirements.lock"),
              encoding="utf-8") as handle:
        header = handle.read()
    for finding in ("PYSEC-2026-3447", "GHSA-xmj3-9gf7-h52w"):
        assert finding in header, f"audit triage note lost: {finding}"
    assert "webrtcvad" in header
    assert "pytest==9.0.3" in header
    assert "bandit==1.9.4" in header
