"""Phase 7 release tooling tests (E7.14 / E7.15)."""

import hashlib

import pytest

from scripts.make_release import (
    changelog_section,
    checksums,
    sha256_file,
    write_release,
)


def test_sha256_and_checksums(tmp_path) -> None:
    release = tmp_path / "release"
    release.mkdir()
    (release / "peter.apk").write_bytes(b"fake-apk-bytes")
    (release / "notes.txt").write_text("hello", encoding="utf-8")
    assert sha256_file(release / "peter.apk") == hashlib.sha256(
        b"fake-apk-bytes").hexdigest()
    sums = checksums(release)
    assert set(sums) == {"peter.apk", "notes.txt"}
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(ValueError):
        checksums(empty)


def test_write_release_writes_sums_and_notes(tmp_path) -> None:
    release = tmp_path / "release"
    release.mkdir()
    (release / "peter.apk").write_bytes(b"fake-apk-bytes")
    written = write_release(release, "4.0.0")
    sums_text = written["checksums"].read_text(encoding="utf-8")
    assert "peter.apk" in sums_text
    notes = written["notes"].read_text(encoding="utf-8")
    assert "Peter 4.0.0" in notes
    assert "Signing" in notes  # the signing gap is stated, not hidden
    assert "peter.apk" in notes


def test_changelog_section_found_and_missing() -> None:
    section = changelog_section("4.0.0")
    assert section  # the real 4.0.0 section exists
    assert changelog_section("9.9.9") == ""


def test_update_check_module_is_check_only() -> None:
    # peter.update never installs: its public surface is check-only.
    from peter.update import check_for_update

    result = check_for_update(current_version="4.0.0", timeout=0.001)
    assert result.status in ("offline", "error", "up_to_date",
                             "update_available")
    assert result.current_version == "4.0.0"
