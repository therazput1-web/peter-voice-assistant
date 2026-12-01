"""Tests for the optional Gemini fallback (v3.2.0).

Run:  python -m pytest tests/test_gemini.py -q
The HTTP call is faked — no key and no network are needed.
"""

import json


from peter import gemini


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self._payload).encode("utf-8")


def _ok_opener(payload):
    def opener(req, timeout=None):
        return _FakeResponse(payload)

    return opener


def test_ask_gemini_returns_answer_text() -> None:
    payload = {
        "candidates": [
            {"content": {"parts": [{"text": "Paris is the capital of France."}]}}
        ]
    }
    assert (
        gemini.ask_gemini("capital of france", "fake-key", opener=_ok_opener(payload))
        == "Paris is the capital of France."
    )


def test_ask_gemini_returns_none_on_empty_response() -> None:
    assert gemini.ask_gemini("hi", "fake-key", opener=_ok_opener({})) is None
    assert (
        gemini.ask_gemini(
            "hi", "fake-key", opener=_ok_opener({"candidates": []})
        )
        is None
    )


def test_ask_gemini_returns_none_on_transport_failure() -> None:
    def failing_opener(req, timeout=None):
        raise OSError("no network")

    assert gemini.ask_gemini("hi", "fake-key", opener=failing_opener) is None


def test_ask_gemini_needs_key_and_prompt() -> None:
    assert gemini.ask_gemini("hi", "") is None
    assert gemini.ask_gemini("   ", "fake-key") is None


def test_load_api_key_prefers_env(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_GEMINI_API_KEY", "env-key-123")
    assert gemini.load_api_key(str(tmp_path)) == "env-key-123"
    assert gemini.key_source(str(tmp_path)) == "env"


def test_load_api_key_reads_local_file(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("PETER_GEMINI_API_KEY", raising=False)
    (tmp_path / "gemini_key.txt").write_text("file-key-456\n", encoding="utf-8")
    assert gemini.load_api_key(str(tmp_path)) == "file-key-456"
    assert gemini.key_source(str(tmp_path)) == "file"


def test_load_api_key_none_when_absent(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("PETER_GEMINI_API_KEY", raising=False)
    assert gemini.load_api_key(str(tmp_path)) is None
    assert gemini.key_source(str(tmp_path)) is None
