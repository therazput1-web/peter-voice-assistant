"""Release tooling (PETER 4.0, Phase 7 — E7.14 / E7.15).

Generates, from a directory of release files (e.g. a signed APK):

* ``SHA256SUMS`` — one SHA-256 checksum per file, so anyone can
  verify a download.
* ``release-notes.md`` — the version's section from
  ``docs/CHANGELOG.md`` plus the checksum table.

This tool does NOT sign anything and does NOT publish a release:
signing needs the user's decision on signing keys (tracker B10)
and publishing a GitHub Release needs the browser route. What it
does is make the release *verifiable* once those steps happen, and
it refuses to run on files it cannot read, instead of writing a
half-finished release directory.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = REPO_ROOT / "docs" / "CHANGELOG.md"


def sha256_file(path: Path) -> str:
    """SHA-256 hex digest of one file (streamed, any size)."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def checksums(directory: Path) -> dict[str, str]:
    """``{file_name: sha256}`` for every regular file in *directory*."""
    if not directory.is_dir():
        raise ValueError(f"not a directory: {directory}")
    result = {}
    for path in sorted(directory.iterdir()):
        if path.is_file() and path.name not in ("SHA256SUMS", "release-notes.md"):
            result[path.name] = sha256_file(path)
    if not result:
        raise ValueError(f"no release files in {directory}")
    return result


def changelog_section(version: str, changelog: Path = CHANGELOG) -> str:
    """The CHANGELOG section for *version* (``"4.0.0"`` or ``"v4.0.0"``).

    Returns the section text, or an empty string when the version has
    no section yet — the release notes then say so instead of
    inventing one.
    """
    version = version.lstrip("v")
    if not changelog.is_file():
        return ""
    text = changelog.read_text(encoding="utf-8")
    pattern = re.compile(
        r"^## \[?" + re.escape(version) + r"\b.*?$", re.MULTILINE)
    match = pattern.search(text)
    if match is None:
        return ""
    start = match.end()
    next_heading = re.compile(r"^## ", re.MULTILINE).search(text, start)
    end = next_heading.start() if next_heading else len(text)
    return text[start:end].strip()


def write_release(directory: Path, version: str,
                  out_dir: Path | None = None) -> dict[str, Path]:
    """Write SHA256SUMS + release-notes.md for *directory*.

    Returns ``{"checksums": path, "notes": path}``. ``out_dir``
    defaults to *directory* itself.
    """
    sums = checksums(directory)
    out = out_dir or directory
    out.mkdir(parents=True, exist_ok=True)
    sums_path = out / "SHA256SUMS"
    sums_path.write_text(
        "".join(f"{digest}  {name}\n" for name, digest in sums.items()),
        encoding="utf-8")
    section = changelog_section(version)
    notes = [f"# Peter {version}\n"]
    if section:
        notes.append(section + "\n")
    else:
        notes.append(
            f"No CHANGELOG section for {version} yet — see "
            "docs/CHANGELOG.md once it is written.\n")
    notes.append("## Checksums (SHA-256)\n")
    notes.append("Verify a download with: "
                 "`sha256sum -c SHA256SUMS`\n")
    notes.append("```\n" + "".join(
        f"{digest}  {name}\n" for name, digest in sums.items()) + "```\n")
    notes.append(
        "\n> Signing: releases are signed only once the signing-key "
        "decision is made (tracker B10). Until then, verify the "
        "checksums against this page, not against a signature.\n")
    notes_path = out / "release-notes.md"
    notes_path.write_text("\n".join(notes), encoding="utf-8")
    return {"checksums": sums_path, "notes": notes_path}


def main(argv: list[str] | None = None) -> int:
    """CLI: ``python scripts/make_release.py <dir> <version> [--out DIR]``."""
    parser = argparse.ArgumentParser(
        description="Generate SHA256SUMS + release notes for a release directory.")
    parser.add_argument("directory", help="Directory of release files (e.g. a signed APK).")
    parser.add_argument("version", help="Release version, e.g. 4.0.0")
    parser.add_argument("--out", default=None,
                        help="Output directory (default: the release directory).")
    args = parser.parse_args(argv)
    try:
        written = write_release(Path(args.directory), args.version,
                                Path(args.out) if args.out else None)
    except ValueError as exc:
        print(f"Release generation failed: {exc}")
        return 1
    print(f"Wrote {written['checksums']} and {written['notes']}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
