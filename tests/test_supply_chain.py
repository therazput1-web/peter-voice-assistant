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
- the lock header still carries the Phase 5 note for the
  webrtcvad-wheels swap that removed the old load-bearing
  setuptools pin (dropping that note in a regeneration is a
  fail, not a quiet fix).

The check runs against the live environment, so it enforces the
lock in CI (``pytest tests/``) as well as locally.

Per-version markers (Phase 11, 9 Dec 2026): the lock carries
marker-qualified pins — numpy 2.4.6 on Python < 3.12 and 2.5.5 on
>= 3.12, pillow 13.0.0 on Python == 3.11 only (pyscreeze declares
Pillow only for 3.11). ``_parse_lock`` therefore returns, per
package, a {marker: version} map (marker "" for an unqualified
pin) and hashes per version, and the installed-vs-lock check
compares against the variant whose marker matches the running
interpreter. A package with no matching variant on this
interpreter (pillow on 3.12) is out of the lock's scope here and
is skipped, exactly like a package that is not installed.
"""

import importlib.metadata as metadata
import os
import re

from packaging.markers import Marker

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _parse_lock() -> tuple[dict, dict]:
    """(pins, hashes).

    pins: name -> {marker: version} — marker "" for an unqualified
    pin. A package may carry several marker-qualified pins
    (numpy 2.4.6 / 2.5.5, pillow on 3.11 only); each variant is a
    separate entry and must carry its own hashes.
    hashes: name -> {version: [sha256, ...]}.

    pip-compile can qualify a pin with extras
    (``cachecontrol[filecache]==0.15.0``) — the name pattern
    allows an optional ``[...]`` so those pins are counted too.
    """
    pins: dict[str, dict[str, str]] = {}
    hashes: dict[str, dict[str, list[str]]] = {}
    name = None
    version = None
    with open(os.path.join(REPO_ROOT, "requirements.lock"),
              encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            pin = re.match(
                r"^([A-Za-z0-9_.\-]+)(?:\[.*\])?==([^\s;]+)"
                r"(?:\s*;\s*(.+?))?\s*\\?$", stripped)
            if pin:
                name = _norm(pin.group(1))
                version = pin.group(2)
                marker = (pin.group(3) or "").strip()
                pins.setdefault(name, {})[marker] = version
                hashes.setdefault(name, {}).setdefault(version, [])
                continue
            digest = re.match(r"^--hash=sha256:([0-9a-f]{64})$", stripped)
            if digest and name and version:
                hashes[name][version].append(digest.group(1))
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
    # NOTE (Phase 11, 9 Dec 2026): the old "numpy": "2.5.5" drift
    # entry is GONE — the lock now pins numpy per interpreter
    # (2.4.6 on Python < 3.12, 2.5.5 on >= 3.12), so there is no
    # drift any more: the installed-vs-lock check below compares
    # against the variant whose marker matches the running
    # interpreter. Removing the entry is what proves the drift
    # disappeared; if the per-version markers ever regress to a
    # single numpy pin, the 3.11 CI job will fail this test again
    # instead of silently passing on an allowlist.
    # NOTE (Phase 5, 8 Dec 2026): the old "setuptools": "80.10.2"
    # drift entry is GONE — setuptools is no longer pinned in the
    # lock at all (the webrtcvad-wheels swap removed the
    # setuptools<81 cap, and setuptools is not in the requirements
    # closure, so pip-compile drops it). The test venv still has
    # setuptools 80.10.2 installed alongside the old webrtcvad
    # 2.0.10 — deliberately, so the VAD tests keep running against
    # the old package, whose behaviour was measured identical to
    # the wheels fork (1931/1931 frames, see
    # docs/voice-activity-detection-decision.md). Since setuptools
    # is not a lock pin any more, nothing here compares it.
}


def test_lockfile_pins_have_hashes() -> None:
    pins, hashes = _parse_lock()
    # 67 pins since Phase 11 (9 Dec 2026): 66 plus pillow, which is
    # 3.11-only (pyscreeze declares Pillow only for
    # python_version == "3.11") — 68 pin entries in total, because
    # numpy carries two marker-qualified variants.
    assert len(pins) == 67
    assert sum(len(variants) for variants in pins.values()) == 68
    for name, variants in pins.items():
        for version in variants.values():
            digests = hashes[name][version]
            assert digests, f"{name} {version} has no sha256 hashes"
            assert len(set(digests)) == len(digests), (
                f"{name} {version} has duplicate hashes")


def test_lockfile_marker_variants() -> None:
    """The per-version markers are exactly the intended ones.

    Phase 11 (9 Dec 2026): only numpy and pillow carry markers,
    and their markers/versions are fixed — a regeneration that
    silently adds, drops or changes a variant fails here instead
    of passing on a stale assumption.
    """
    pins, _ = _parse_lock()
    assert pins["numpy"] == {
        'python_version < "3.12"': "2.4.6",
        'python_version >= "3.12"': "2.5.5",
    }
    assert pins["pillow"] == {'python_version == "3.11"': "13.0.0"}
    for name, variants in pins.items():
        if name in ("numpy", "pillow"):
            continue
        assert list(variants) == [""], (
            f"{name} unexpectedly carries a marker: {variants}")


def test_lockfile_pins_every_requirement() -> None:
    pins, _ = _parse_lock()
    reqs = _parse_requirements("requirements-dev.txt")
    assert len(reqs) > 10
    for name, version in reqs.items():
        assert name in pins, f"requirement not pinned in lock: {name}"
        if version is not None:
            assert version in pins[name].values(), (
                f"{name}: lock pins {sorted(pins[name].values())} but "
                f"requirements state {version}")


def test_installed_packages_match_lock() -> None:
    pins, _ = _parse_lock()
    for name, variants in sorted(pins.items()):
        # The variant that applies on this interpreter: an
        # unqualified pin always applies; a marker-qualified one
        # applies only when its marker evaluates true here.
        # Exactly one variant must apply (numpy: one of the two;
        # pillow: none on 3.12, one on 3.11). Zero applicable
        # variants means pip would not install this package from
        # the lock on this interpreter, so it is out of scope here
        # — skipped, exactly like a package that is not installed.
        applicable = [
            version for marker, version in variants.items()
            if marker == "" or Marker(marker).evaluate()
        ]
        assert len(applicable) <= 1, (
            f"{name}: several lock variants apply on this "
            f"interpreter: {variants}")
        if not applicable:
            continue
        locked = applicable[0]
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


def test_lockfile_header_carries_the_vad_swap_note() -> None:
    """The webrtcvad-wheels swap note must survive a regeneration.

    Phase 5 (8 Dec 2026) replaced unmaintained webrtcvad 2.0.10
    with the maintained webrtcvad-wheels fork and removed the
    load-bearing setuptools<81 cap, closing the two setuptools
    CVEs. If the lock is ever regenerated, the note recording
    that swap — and the closed CVE IDs — must survive with it;
    a regeneration that silently drops the note fails here.
    """
    pins, _ = _parse_lock()
    assert pins["webrtcvad-wheels"] == {"": "2.0.14.post1"}
    assert "webrtcvad" not in pins
    assert "setuptools" not in pins
    with open(os.path.join(REPO_ROOT, "requirements.lock"),
              encoding="utf-8") as handle:
        header = handle.read()
    for finding in ("PYSEC-2026-3447", "GHSA-xmj3-9gf7-h52w"):
        assert finding in header, f"swap note lost: {finding}"
    assert "webrtcvad-wheels" in header
    assert "pytest==9.0.3" in header
    assert "bandit==1.9.4" in header
