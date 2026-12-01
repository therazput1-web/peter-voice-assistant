"""Tests for peter.devsec.secure (Phase 7, item 54).

Read-only checks over fixture dirs in pytest tmp dirs. Fixture
"secrets" are obviously fake values. Secret values must never appear
in any finding. The sample user in fixtures is fictional.
"""

from __future__ import annotations

import os

from peter.devsec import secure as devsec_secure


def _make_codebase(tmp_path):
    (tmp_path / "app.py").write_text(
        "API_KEY = 'AKIAIOSFODNN7EXAMPLE'\n"
        "password = 'hunter2-secret'\n"
        "def greet():\n    return 'hi Alex'\n",
        encoding="utf-8",
    )
    (tmp_path / "clean.py").write_text("x = 1\n", encoding="utf-8")
    env_file = tmp_path / ".env"
    env_file.write_text("REAL_SECRET=do-not-read-this\n", encoding="utf-8")
    os.chmod(env_file, 0o644)
    return tmp_path


def test_scan_secrets_finds_patterns_without_values(tmp_path) -> None:
    root = _make_codebase(tmp_path)
    result = devsec_secure.scan_secrets(root)
    assert result["ok"] is True
    assert result["files_scanned"] >= 2
    patterns = {f["pattern"] for f in result["findings"]}
    assert "aws_access_key" in patterns
    assert "password_assignment" in patterns
    assert "api_key_assignment" in patterns
    # No secret value may leak into the output.
    blob = repr(result)
    assert "AKIAIOSFODNN7EXAMPLE" not in blob
    assert "hunter2-secret" not in blob
    assert "do-not-read-this" not in blob
    for finding in result["findings"]:
        assert set(finding) == {"file", "line", "pattern", "preview"}
        assert "AKIA" not in finding["preview"]


def test_scan_secrets_never_reads_credential_files(tmp_path) -> None:
    root = _make_codebase(tmp_path)
    result = devsec_secure.scan_secrets(root)
    # The .env contents must not produce a finding (it is never read).
    env_findings = [f for f in result["findings"] if f["file"] == ".env"]
    assert env_findings == []


def test_scan_secrets_clean_codebase(tmp_path) -> None:
    (tmp_path / "clean.py").write_text("x = 1\n", encoding="utf-8")
    result = devsec_secure.scan_secrets(tmp_path)
    assert result["ok"] is True
    assert result["findings"] == []


def test_check_permissions_flags_world_writable(tmp_path) -> None:
    target = tmp_path / "loose.py"
    target.write_text("x = 1\n", encoding="utf-8")
    os.chmod(target, 0o777)
    result = devsec_secure.check_permissions(tmp_path)
    assert result["ok"] is True
    flagged = {f["file"]: f for f in result["findings"]}
    assert "loose.py" in flagged
    assert "world-writable" in flagged["loose.py"]["issue"]


def test_check_permissions_flags_readable_credential_file(tmp_path) -> None:
    root = _make_codebase(tmp_path)
    result = devsec_secure.check_permissions(root)
    flagged = {f["file"]: f for f in result["findings"]}
    assert ".env" in flagged
    assert "0600" in flagged[".env"]["issue"]


def test_find_credential_files_lists_names_only(tmp_path) -> None:
    root = _make_codebase(tmp_path)
    (root / "id_rsa").write_text("fake-key-content\n", encoding="utf-8")
    os.chmod(root / "id_rsa", 0o600)
    result = devsec_secure.find_credential_files(root)
    assert result["ok"] is True
    names = {f["file"] for f in result["files"]}
    assert ".env" in names
    assert "id_rsa" in names
    assert "app.py" not in names
    assert "fake-key-content" not in repr(result)


def test_secure_review_combines_checks(tmp_path) -> None:
    root = _make_codebase(tmp_path)
    result = devsec_secure.secure_review(root)
    assert result["ok"] is True
    assert result["secret_findings"]
    assert result["credential_files"]
    assert len(result["recommendations"]) >= 3
    assert "AKIAIOSFODNN7EXAMPLE" not in repr(result)


def test_secure_functions_reject_bad_paths(tmp_path) -> None:
    assert devsec_secure.scan_secrets(tmp_path / "missing")["ok"] is False
    assert devsec_secure.check_permissions(tmp_path / "missing")["ok"] is False
    assert devsec_secure.find_credential_files(tmp_path / "missing")["ok"] is False
