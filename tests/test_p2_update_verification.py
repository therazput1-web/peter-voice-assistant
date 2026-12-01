"""PETER 4.1 P2 item 56 tests: signed-release verification.

Covers: a signed (checksum-matched) artefact verifies, a tampered
artefact fails, an unsigned artefact reports verification
unavailable, a signature file without a trusted key is
unverifiable, asset scanning, and the update checker never
claiming "verified" (there is no signing infrastructure yet).
All network access is mocked.
"""

import hashlib
from unittest.mock import Mock, patch

import pytest

from peter.update import (
    UpdateCheckResult,
    check_for_update,
    find_verification_assets,
    verify_release_file,
)


def _mock_response(payload):
    response = Mock()
    response.json.return_value = payload
    response.raise_for_status.return_value = None
    return response


# -- verify_release_file ------------------------------------------------------

def test_signed_artefact_verifies(tmp_path) -> None:
    artefact = tmp_path / "Peter-Setup-4.0.0.exe"
    artefact.write_bytes(b"fictional installer bytes")
    expected = hashlib.sha256(b"fictional installer bytes").hexdigest()
    result = verify_release_file(str(artefact), expected_sha256=expected)
    assert result.status == "verified"
    assert result.checksum == expected
    assert "matches" in result.message


def test_tampered_artefact_fails(tmp_path) -> None:
    artefact = tmp_path / "Peter-Setup-4.0.0.exe"
    artefact.write_bytes(b"fictional installer bytes")
    expected = hashlib.sha256(b"fictional installer bytes").hexdigest()
    artefact.write_bytes(b"fictional installer bytes, altered")
    result = verify_release_file(str(artefact), expected_sha256=expected)
    assert result.status == "tampered"
    assert "Do not install" in result.message
    assert result.checksum != expected


def test_unsigned_artefact_reports_unavailable(tmp_path) -> None:
    artefact = tmp_path / "Peter-Setup-4.0.0.exe"
    artefact.write_bytes(b"fictional installer bytes")
    result = verify_release_file(str(artefact))
    assert result.status == "unsigned"
    assert "verification is unavailable" in result.message
    assert "unsigned" in result.message


def test_signature_without_trusted_key_is_unverifiable(tmp_path) -> None:
    artefact = tmp_path / "Peter-Setup-4.0.0.exe"
    artefact.write_bytes(b"fictional installer bytes")
    sig = tmp_path / "Peter-Setup-4.0.0.exe.sig"
    sig.write_bytes(b"fictional signature bytes")
    result = verify_release_file(str(artefact), signature_path=str(sig))
    assert result.status == "unverifiable"
    assert "no trusted signing key" in result.message
    assert "NOT verified" in result.message


def test_missing_signature_file_raises(tmp_path) -> None:
    artefact = tmp_path / "Peter-Setup-4.0.0.exe"
    artefact.write_bytes(b"fictional installer bytes")
    with pytest.raises(FileNotFoundError):
        verify_release_file(str(artefact),
                            signature_path=str(tmp_path / "nope.sig"))


def test_malformed_checksum_raises(tmp_path) -> None:
    artefact = tmp_path / "Peter-Setup-4.0.0.exe"
    artefact.write_bytes(b"fictional installer bytes")
    with pytest.raises(ValueError, match="not a SHA-256 hex digest"):
        verify_release_file(str(artefact), expected_sha256="xyz")


def test_missing_artefact_raises(tmp_path) -> None:
    with pytest.raises(FileNotFoundError):
        verify_release_file(str(tmp_path / "nope.exe"),
                            expected_sha256="0" * 64)


# -- find_verification_assets ---------------------------------------------------

def test_asset_scan_finds_checksums_and_signatures() -> None:
    found = find_verification_assets([
        {"name": "Peter-Setup-4.0.0.exe"},
        {"name": "SHA256SUMS"},
        {"name": "Peter-Setup-4.0.0.exe.sig"},
        {"name": "notes.txt"},
    ])
    assert found["sha256sums"] == "SHA256SUMS"
    assert found["signatures"] == ["Peter-Setup-4.0.0.exe.sig"]
    assert found["checksums"] == []


def test_asset_scan_empty_when_nothing_published() -> None:
    assert find_verification_assets([]) == {
        "sha256sums": None, "checksums": [], "signatures": []}
    assert find_verification_assets(None) == {
        "sha256sums": None, "checksums": [], "signatures": []}
    assert find_verification_assets([{"name": "Peter-Setup-4.0.0.exe"}]) == {
        "sha256sums": None, "checksums": [], "signatures": []}


# -- check_for_update verification posture --------------------------------------

def test_update_with_checksums_is_not_checked_not_verified() -> None:
    payload = {"tag_name": "v3.9.0",
               "html_url": "https://example.com/r",
               "assets": [{"name": "SHA256SUMS"},
                          {"name": "Peter-Setup-3.9.0.exe"}]}
    with patch("peter.update.requests.get",
               return_value=_mock_response(payload)):
        result = check_for_update("3.8.1")
    assert result.status == "update_available"
    assert result.verification == "not_checked"
    assert result.verification != "verified"
    assert "NOT verified" in result.verification_message


def test_update_without_assets_is_unsigned() -> None:
    payload = {"tag_name": "v3.9.0",
               "html_url": "https://example.com/r",
               "assets": [{"name": "Peter-Setup-3.9.0.exe"}]}
    with patch("peter.update.requests.get",
               return_value=_mock_response(payload)):
        result = check_for_update("3.8.1")
    assert result.status == "update_available"
    assert result.verification == "unsigned"
    assert "unsigned" in result.verification_message
    assert "verification is unavailable" in result.verification_message


def test_update_with_signature_only_is_unverifiable() -> None:
    payload = {"tag_name": "v3.9.0",
               "html_url": "https://example.com/r",
               "assets": [{"name": "Peter-Setup-3.9.0.exe"},
                          {"name": "Peter-Setup-3.9.0.exe.asc"}]}
    with patch("peter.update.requests.get",
               return_value=_mock_response(payload)):
        result = check_for_update("3.8.1")
    assert result.verification == "unverifiable"
    assert "NOT verified" in result.verification_message


def test_check_never_reports_verified_even_when_up_to_date() -> None:
    payload = {"tag_name": "v3.8.1",
               "html_url": "https://example.com/r",
               "assets": [{"name": "SHA256SUMS"}]}
    with patch("peter.update.requests.get",
               return_value=_mock_response(payload)):
        result = check_for_update("3.8.1")
    assert result.status == "up_to_date"
    assert result.verification != "verified"


def test_result_defaults_to_unknown_when_check_fails() -> None:
    result = UpdateCheckResult("error", "3.8.1", None, None, "boom")
    assert result.verification == "unknown"
    assert result.verification_message == ""
