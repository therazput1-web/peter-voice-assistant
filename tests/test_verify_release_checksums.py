"""PETER 5.0 Section 10, item 10.34: reproducible releases.

Verifies the two halves checkable in this VM: deterministic
inputs (the lockfile is fully ``==``-pinned) and verifiable
outputs (a SHA256SUMS file round-trips through
``scripts/make_release.py`` and the new verifier, and tampering
is caught). The Windows/Gradle half is documented as the
remaining blocker in ``docs/reproducible-builds.md``.
"""

import subprocess
import sys

from scripts.verify_release_checksums import check_lock_pinned, verify_checksums


def test_real_lockfile_is_fully_pinned() -> None:
    """requirements.lock: every package line is an exact == pin.

    The lock is the Phase 11 per-version-markers hashed lock (68 pinned
    entries — 67 packages: numpy carries two marker variants, 2.4.6 on
    Python < 3.12 and 2.5.5 on >= 3.12, plus pillow 13.0.0 on 3.11 only,
    added 9 Dec 2026; 66 entries before that, since Phase 5, 8 Dec 2026 —
    67 minus setuptools, which left the closure when the webrtcvad-wheels
    swap removed the setuptools<81 cap — each with sha256 hashes on
    continuation lines) — the checker joins the continuations before judging.
    """
    report = check_lock_pinned("requirements.lock")
    assert report["ok"] is True, report["unpinned"]
    assert report["pinned"] == 68
    assert report["unpinned"] == []


def test_check_lock_pinned_rejects_unpinned_lines(tmp_path) -> None:
    lock = tmp_path / "requirements.lock"
    lock.write_text(
        "# comment\n\nrequests==2.34.2\nnumpy>=1.26\npypdf\n"
        "git+https://example.com/x.git\n",
        encoding="utf-8")
    report = check_lock_pinned(str(lock))
    assert report["ok"] is False
    assert report["pinned"] == 1
    assert report["unpinned"] == [
        "numpy>=1.26", "pypdf", "git+https://example.com/x.git"]


def test_check_lock_pinned_joins_hash_continuations(tmp_path) -> None:
    """A pip-compile hashed lock: ``name==version \\`` plus
    indented ``--hash`` lines is ONE pinned entry, not an unpinned
    line per hash — and an unpinned entry among them still fails."""
    lock = tmp_path / "requirements.lock"
    lock.write_text(
        "requests==2.34.2 \\\n"
        "    --hash=sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa \\\n"
        "    --hash=sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\n"
        "numpy>=1.26\n",
        encoding="utf-8")
    report = check_lock_pinned(str(lock))
    assert report["ok"] is False
    assert report["pinned"] == 1
    assert report["unpinned"] == ["numpy>=1.26"]


def test_check_lock_pinned_missing_file() -> None:
    report = check_lock_pinned("/nonexistent/requirements.lock")
    assert report["ok"] is False
    assert report["pinned"] == 0
    assert len(report["unpinned"]) == 1


def test_checksums_round_trip_through_make_release(tmp_path) -> None:
    """make_release writes SHA256SUMS; the verifier accepts it."""
    import sys
    sys.path.insert(0, "scripts")
    from make_release import write_release

    release_dir = tmp_path / "release"
    release_dir.mkdir()
    (release_dir / "peter-5.0.0.zip").write_bytes(b"fake release bytes")
    (release_dir / "notes.txt").write_text("release notes", encoding="utf-8")
    written = write_release(release_dir, "5.0.0")
    report = verify_checksums(str(written["checksums"]))
    assert report["ok"] is True
    assert report["checked"] == 2
    assert report["failed"] == 0
    assert all(row["ok"] for row in report["results"])


def test_checksums_catch_tampered_file(tmp_path) -> None:
    from scripts.verify_release_checksums import sha256_file

    release_dir = tmp_path / "release"
    release_dir.mkdir()
    target = release_dir / "app.bin"
    target.write_bytes(b"original bytes")
    sums = release_dir / "SHA256SUMS"
    sums.write_text(f"{sha256_file(str(target))}  app.bin\n",
                    encoding="utf-8")
    assert verify_checksums(str(sums))["ok"] is True
    target.write_bytes(b"tampered bytes")
    report = verify_checksums(str(sums))
    assert report["ok"] is False
    assert report["failed"] == 1
    assert report["results"][0]["file"] == "app.bin"
    assert "mismatch" in report["results"][0]["detail"]


def test_checksums_catch_missing_file_and_malformed_line(tmp_path) -> None:
    release_dir = tmp_path / "release"
    release_dir.mkdir()
    sums = release_dir / "SHA256SUMS"
    sums.write_text(
        "not-a-hash  gone.bin\n"
        "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        "  empty.bin\n",
        encoding="utf-8")
    report = verify_checksums(str(sums))
    assert report["ok"] is False
    assert report["missing"] == 1
    assert len(report["malformed"]) == 1


def test_verify_script_cli_pass_and_fail(tmp_path) -> None:
    from scripts.verify_release_checksums import sha256_file

    good = tmp_path / "good.bin"
    good.write_bytes(b"good")
    sums = tmp_path / "SHA256SUMS"
    sums.write_text(f"{sha256_file(str(good))}  good.bin\n",
                    encoding="utf-8")
    ok = subprocess.run(
        [sys.executable, "scripts/verify_release_checksums.py", str(sums)],
        capture_output=True, text=True, timeout=60)
    assert ok.returncode == 0, ok.stdout + ok.stderr
    assert "1/1 match" in ok.stdout
    good.write_bytes(b"bad")
    bad = subprocess.run(
        [sys.executable, "scripts/verify_release_checksums.py", str(sums)],
        capture_output=True, text=True, timeout=60)
    assert bad.returncode == 1
    assert "FAIL good.bin" in bad.stdout


def test_check_lock_cli_on_real_lockfile() -> None:
    result = subprocess.run(
        [sys.executable, "scripts/verify_release_checksums.py",
         "--check-lock"],
        capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "68 pinned entries" in result.stdout
