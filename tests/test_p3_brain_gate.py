"""P4.1 P3: Brain cloud-gate generalisation (item 61 caveat fix).

``cloud_allowed`` used to check the Gemini key only, so a Brain built
with a ClaudeProvider would gate on the Gemini key and never consult
Claude. The gate now passes for EITHER provider's key + opt-in.
Keys are fake in these tests; ``load_api_key`` is monkeypatched.
"""

from types import SimpleNamespace

import peter.brain as brain


def _cfg(**kw):
    d = {"gemini_enabled": False, "claude_enabled": False}
    d.update(kw)
    return SimpleNamespace(**d)


def test_claude_key_only_with_opt_in_allows_cloud(monkeypatch) -> None:
    monkeypatch.setattr(brain._gemini, "load_api_key", lambda root: None)
    monkeypatch.setattr(brain._claude, "load_api_key", lambda root: "fake-claude-key")
    assert brain.cloud_allowed(_cfg(gemini_enabled=True)) is True


def test_gemini_key_only_with_opt_in_allows_cloud(monkeypatch) -> None:
    monkeypatch.setattr(brain._gemini, "load_api_key", lambda root: "fake-gemini-key")
    monkeypatch.setattr(brain._claude, "load_api_key", lambda root: None)
    assert brain.cloud_allowed(_cfg(gemini_enabled=True)) is True


def test_no_opt_in_blocks_both_keys(monkeypatch) -> None:
    monkeypatch.setattr(brain._gemini, "load_api_key", lambda root: "fake-gemini-key")
    monkeypatch.setattr(brain._claude, "load_api_key", lambda root: "fake-claude-key")
    assert brain.cloud_allowed(_cfg()) is False


def test_opt_in_but_no_key_blocks(monkeypatch) -> None:
    monkeypatch.setattr(brain._gemini, "load_api_key", lambda root: None)
    monkeypatch.setattr(brain._claude, "load_api_key", lambda root: None)
    assert brain.cloud_allowed(_cfg(gemini_enabled=True)) is False
    assert "API key" in brain.cloud_block_reason(_cfg(gemini_enabled=True))
