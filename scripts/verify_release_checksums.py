#!/usr/bin/env python3
"""Verify release checksums + lockfile pins (PETER 5.0 Section 10,
item 10.34, reproducible releases).

Two checks, one script:

* ``python scripts/verify_release_checksums.py <SHA256SUMS> [--dir DIR]``
  — re-hash every file listed in a ``SHA256SUMS`` file (the format
  ``scripts/make_release.py`` writes: ``"<sha256>  <name>"`` per
  line, GNU ``sha256sum`` style) and report per-file pass/fail.
  A tampered file, a missing file, or a malformed line fails the
  run and is named. Exit 0 only when every listed file matches.
  ``--dir`` is the directory holding the files (default: the
  directory holding the SHA256SUMS file).
* ``python scripts/verify_release_checksums.py --check-lock
  [requirements.lock]`` — every non-comment, non-blank line of
  the lockfile must be an exact ``name==version`` pin. An unpinned
  line (``>=``, a bare name, a URL) fails the run and is named:
  a lockfile that is not fully pinned is not a reproducible input.

What this does NOT do: it does not rebuild anything and does not
sign anything. It verifies the two halves of reproducibility that
can be checked in this VM — deterministic inputs (the pinned
lockfile) and verifiable outputs (the checksums). The remaining
half — a byte-identical rebuild of the Windows installer and the
Android APK — cannot be verified here: the Windows build needs
Inno Setup on Windows and the APK needs the Gradle toolchain
(see ``docs/reproducible-builds.md``).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: One SHA256SUMS line: "<64 hex>  <file name>" (GNU sha256sum
#: format — two spaces, or " *" for binary mode; both accepted).
SUMS_LINE = re.compile(r"^([0-9a-f]{64}) [ *](.+)$")

#: A pinned lockfile line: "name==version" (extras and markers
#: allowed after the version, e.g. "pkg==1.0; python_version>'3.9'").
PINNED_LINE = re.compile(r"^[A-Za-z0-9_.\-]+(\[[^\]]*\])?==[^ \s]+.*$")


def sha256_file(path: str) -> str:
    """SHA-256 hex digest of one file (streamed, any size)."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_checksums(sums_path: str, directory: str | None = None) -> dict:
    """Verify every entry of a SHA256SUMS file.

    Returns ``{"ok", "checked", "failed", "missing", "malformed",
    "results": [{"file", "ok", "detail"}]}``. ``ok`` is True only
    when every listed file exists and matches its recorded hash.
    """
    base = Path(directory) if directory else Path(sums_path).parent
    results: list[dict] = []
    malformed: list[str] = []
    try:
        lines = Path(sums_path).read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        return {"ok": False, "checked": 0, "failed": 0, "missing": 0,
                "malformed": [f"cannot read {sums_path}: {exc}"],
                "results": results}
    for line in lines:
        if not line.strip():
            continue
        match = SUMS_LINE.match(line)
        if match is None:
            malformed.append(line)
            results.append({"file": line, "ok": False,
                            "detail": "malformed SHA256SUMS line"})
            continue
        expected, name = match.group(1), match.group(2)
        path = base / name
        if not path.is_file():
            results.append({"file": name, "ok": False,
                            "detail": "missing file"})
            continue
        actual = sha256_file(str(path))
        if actual == expected:
            results.append({"file": name, "ok": True, "detail": "match"})
        else:
            results.append({"file": name, "ok": False,
                            "detail": f"hash mismatch: expected "
                                      f"{expected[:12]}…, got "
                                      f"{actual[:12]}…"})
    failed = [r for r in results if not r["ok"]]
    missing = [r for r in results if r["detail"] == "missing file"]
    return {"ok": not failed and not malformed,
            "checked": len(results),
            "failed": len(failed),
            "missing": len(missing),
            "malformed": malformed,
            "results": results}


def check_lock_pinned(lock_path: str) -> dict:
    """Every package line of a lockfile must be an exact ``==`` pin.

    Returns ``{"ok", "pinned", "unpinned": [lines]}``. Comments
    and blank lines are skipped, not counted. ``ok`` is True only
    when there are no unpinned lines at all.

    pip-compile hashed lockfiles are supported: an entry spans
    several physical lines (``name==version \\`` followed by
    indented ``--hash=sha256:... \\`` lines), so backslash
    continuations are joined into one logical line first and the
    ``--hash`` parts are part of that pinned entry, not packages.
    """
    try:
        lines = Path(lock_path).read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        return {"ok": False, "pinned": 0,
                "unpinned": [f"cannot read {lock_path}: {exc}"]}
    logical: list[str] = []
    current = ""
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.endswith("\\"):
            current += stripped[:-1].rstrip() + " "
            continue
        current += stripped
        logical.append(current)
        current = ""
    if current.strip():
        logical.append(current.strip())
    pinned = 0
    unpinned: list[str] = []
    for entry in logical:
        if PINNED_LINE.match(entry):
            pinned += 1
        else:
            unpinned.append(entry)
    return {"ok": not unpinned, "pinned": pinned, "unpinned": unpinned}


def main(argv: list[str] | None = None) -> int:
    """CLI entry point: verify checksums, or check the lockfile."""
    parser = argparse.ArgumentParser(
        description="Verify a release SHA256SUMS file or a lockfile's pins.")
    parser.add_argument("sums", nargs="?",
                        help="SHA256SUMS file to verify "
                             "(omit with --check-lock).")
    parser.add_argument("--dir", default=None,
                        help="Directory holding the files (default: the "
                             "directory holding the SHA256SUMS file).")
    parser.add_argument("--check-lock", default=None, nargs="?", const="",
                        metavar="LOCKFILE",
                        help="Check that LOCKFILE (default "
                             "requirements.lock) is fully ==-pinned.")
    args = parser.parse_args(argv)
    if args.check_lock is not None:
        lock = args.check_lock or os.path.join(ROOT, "requirements.lock")
        report = check_lock_pinned(lock)
        if report["ok"]:
            print(f"lockfile OK: {report['pinned']} pinned entries in {lock}")
            return 0
        print(f"lockfile NOT fully pinned ({lock}):")
        for line in report["unpinned"]:
            print(f"  unpinned: {line}")
        return 1
    if not args.sums:
        parser.error("give a SHA256SUMS file, or use --check-lock")
    report = verify_checksums(args.sums, args.dir)
    for row in report["results"]:
        mark = "OK  " if row["ok"] else "FAIL"
        print(f"{mark} {row['file']}: {row['detail']}")
    for line in report["malformed"]:
        print(f"FAIL malformed line: {line!r}")
    print(f"checksums: {report['checked'] - report['failed']}/"
          f"{report['checked']} match"
          + (f", {report['missing']} missing" if report["missing"] else ""))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
