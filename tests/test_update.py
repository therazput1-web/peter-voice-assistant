"""Tests for the auto-update checker (Tier 4, 2F.34/2F.35).

All network access is mocked — no test ever touches the real GitHub
API. Covered: newer version available, up to date, offline (connection
error / timeout), malformed responses, and version parsing.
"""

from unittest.mock import Mock, patch

import pytest
import requests

from peter.update import (
    UpdateCheckResult,
    check_for_update,
    main,
    parse_version,
)

RELEASES_URL = (
    "https://api.github.com/repos/therazput1-web/"
    "peter-voice-assistant/releases/latest"
)


def _mock_response(tag="v3.8.2", url="https://github.com/x/releases/tag/v3.8.2"):
    response = Mock()
    response.json.return_value = {"tag_name": tag, "html_url": url}
    response.raise_for_status.return_value = None
    return response


def _check(tag=None, current="3.8.1", side_effect=None, json_value=None):
    """Run check_for_update with requests.get patched."""
    response = _mock_response(tag) if tag is not None else Mock()
    if json_value is not None:
        response.json.return_value = json_value
    with patch("peter.update.requests.get",
               return_value=response, side_effect=side_effect) as get:
        result = check_for_update(current)
    return result, get


# -- version parsing ---------------------------------------------------------

@pytest.mark.parametrize("tag, expected", [
    ("3.8.1", (3, 8, 1)),
    ("v3.8.1", (3, 8, 1)),
    ("v10.0.0", (10, 0, 0)),
    ("  v3.8.1  ", (3, 8, 1)),
    ("beta", None),
    ("3.8", None),
    ("3.8.1.2", None),
    ("v3.8.1-rc1", None),
    ("", None),
    (None, None),
    (123, None),
])
def test_parse_version(tag, expected) -> None:
    assert parse_version(tag) == expected


# -- happy paths -------------------------------------------------------------

def test_newer_version_available() -> None:
    result, get = _check(tag="v3.9.0", current="3.8.1")
    assert result.status == "update_available"
    assert result.current_version == "3.8.1"
    assert result.latest_version == "3.9.0"
    assert result.release_url == "https://github.com/x/releases/tag/v3.8.2"
    get.assert_called_once()
    assert get.call_args.args[0] == RELEASES_URL
    # Short timeout: the check must never stall startup.
    assert get.call_args.kwargs["timeout"] == 5


def test_patch_release_counts_as_newer() -> None:
    result, _ = _check(tag="v3.8.2", current="3.8.1")
    assert result.status == "update_available"
    assert result.latest_version == "3.8.2"


def test_up_to_date_same_version() -> None:
    result, _ = _check(tag="v3.8.1", current="3.8.1")
    assert result.status == "up_to_date"
    assert result.latest_version == "3.8.1"
    assert "up to date" in result.message.lower()


def test_up_to_date_when_installed_is_newer() -> None:
    result, _ = _check(tag="v3.8.0", current="3.8.1")
    assert result.status == "up_to_date"


def test_tag_without_v_prefix() -> None:
    result, _ = _check(tag="3.9.0", current="3.8.1")
    assert result.status == "update_available"
    assert result.latest_version == "3.9.0"


# -- offline / network failure ----------------------------------------------

def test_offline_on_connection_error() -> None:
    result, _ = _check(tag=None,
                       side_effect=requests.exceptions.ConnectionError("no route"))
    assert result.status == "offline"
    assert result.latest_version is None
    assert "offline" in result.message.lower() or "connection" in result.message.lower()


def test_offline_on_timeout() -> None:
    result, _ = _check(tag=None,
                       side_effect=requests.exceptions.Timeout("slow"))
    assert result.status == "offline"
    assert result.latest_version is None


def test_http_error_is_error_not_crash() -> None:
    response = Mock()
    response.raise_for_status.side_effect = requests.exceptions.HTTPError("404")
    with patch("peter.update.requests.get", return_value=response):
        result = check_for_update("3.8.1")
    assert result.status == "error"
    assert result.latest_version is None


def test_http_404_means_no_releases_yet() -> None:
    error = requests.exceptions.HTTPError("404 Not Found")
    error.response = Mock(status_code=404)
    response = Mock()
    response.raise_for_status.side_effect = error
    with patch("peter.update.requests.get", return_value=response):
        result = check_for_update("3.8.1")
    assert result.status == "error"
    assert "no releases" in result.message.lower()


# -- malformed responses ------------------------------------------------------

def test_malformed_non_json_response() -> None:
    response = Mock()
    response.json.side_effect = ValueError("not json")
    response.raise_for_status.return_value = None
    with patch("peter.update.requests.get", return_value=response):
        result = check_for_update("3.8.1")
    assert result.status == "error"
    assert result.latest_version is None


def test_malformed_non_dict_payload() -> None:
    result, _ = _check(tag=None, json_value=["not", "a", "dict"])
    assert result.status == "error"


def test_malformed_missing_tag() -> None:
    result, _ = _check(tag=None, json_value={"html_url": "https://example.com"})
    assert result.status == "error"


def test_malformed_unparseable_tag() -> None:
    result, _ = _check(tag="nightly-2026-11-30", current="3.8.1")
    assert result.status == "error"
    assert result.latest_version is None


def test_malformed_current_version() -> None:
    result, _ = _check(tag="v3.9.0", current="dev")
    assert result.status == "error"


def test_missing_release_url_still_reports_update() -> None:
    response = Mock()
    response.json.return_value = {"tag_name": "v3.9.0"}
    response.raise_for_status.return_value = None
    with patch("peter.update.requests.get", return_value=response):
        result = check_for_update("3.8.1")
    assert result.status == "update_available"
    assert result.release_url is None


# -- result type / CLI ---------------------------------------------------------

def test_result_is_frozen_dataclass() -> None:
    result = UpdateCheckResult("up_to_date", "3.8.1", "3.8.1", None, "ok")
    with pytest.raises(AttributeError):
        result.status = "offline"


def test_cli_exit_codes(capsys) -> None:
    with patch("peter.update.check_for_update",
               return_value=UpdateCheckResult(
                   "up_to_date", "3.8.1", "3.8.1", None, "up to date")):
        assert main([]) == 0
    with patch("peter.update.check_for_update",
               return_value=UpdateCheckResult(
                   "update_available", "3.8.1", "3.9.0",
                   "https://example.com/r", "new version")):
        assert main([]) == 1
        assert "example.com" in capsys.readouterr().out
    with patch("peter.update.check_for_update",
               return_value=UpdateCheckResult(
                   "offline", "3.8.1", None, None, "offline")):
        assert main([]) == 2
