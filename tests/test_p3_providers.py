"""PETER 4.1 P3 — Claude provider + provider registry (items 62–63).

No live network calls anywhere: the HTTP layer is faked with an
injectable opener, exactly like ``tests/llm/test_gemini.py``. No
real API key is used — the "keys" below are fake strings.
"""

import json

import pytest

from peter import claude, llm, model_selector as ms
from peter.providers import (
    ClaudeProvider,
    GeminiProvider,
    LocalProvider,
    ProviderRouter,
    RetryPolicy,
    build_provider,
)


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self._payload).encode("utf-8")


def _ok_opener(payload, capture=None):
    def opener(req, timeout=None):
        if capture is not None:
            capture.append(req)
        return _FakeResponse(payload)

    return opener


_CLAUDE_OK = {
    "id": "msg_01test",
    "type": "message",
    "role": "assistant",
    "model": "claude-haiku-4-5",
    "content": [{"type": "text", "text": "Paris is the capital of France."}],
    "stop_reason": "end_turn",
    "usage": {"input_tokens": 10, "output_tokens": 8},
}


class _Config:
    def __init__(self, gemini_enabled=False, claude_enabled=False):
        self.gemini_enabled = gemini_enabled
        self.claude_enabled = claude_enabled


# --- ask_claude: request shape (Messages API) -------------------------------


def test_ask_claude_returns_answer_text() -> None:
    assert (
        claude.ask_claude("capital of france", "fake-key",
                          opener=_ok_opener(_CLAUDE_OK))
        == "Paris is the capital of France."
    )


def test_ask_claude_sends_messages_api_shape() -> None:
    captured = []
    claude.ask_claude("hello", "fake-key-123",
                      opener=_ok_opener(_CLAUDE_OK, captured))
    req = captured[0]
    assert req.full_url == "https://api.anthropic.com/v1/messages"
    assert req.get_header("X-api-key") == "fake-key-123"
    assert req.get_header("Anthropic-version") == "2023-06-01"
    assert req.get_header("Content-type") == "application/json"
    body = json.loads(req.data.decode("utf-8"))
    assert body["model"] == claude.DEFAULT_MODEL
    assert body["max_tokens"] == 512
    assert body["messages"] == [{"role": "user", "content": "hello"}]


def test_ask_claude_joins_text_blocks_only() -> None:
    payload = {"content": [
        {"type": "text", "text": "first "},
        {"type": "tool_use", "text": "must be ignored"},
        {"type": "text", "text": "second"},
    ]}
    assert (claude.ask_claude("hi", "fake-key", opener=_ok_opener(payload))
            == "first second")


def test_ask_claude_returns_none_on_empty_response() -> None:
    assert claude.ask_claude("hi", "fake-key", opener=_ok_opener({})) is None
    assert (claude.ask_claude("hi", "fake-key",
                              opener=_ok_opener({"content": []})) is None)
    assert (claude.ask_claude(
        "hi", "fake-key",
        opener=_ok_opener({"content": [{"type": "text", "text": "  "}]}))
        is None)


def test_ask_claude_returns_none_on_transport_failure() -> None:
    def failing_opener(req, timeout=None):
        raise OSError("no network")

    assert claude.ask_claude("hi", "fake-key", opener=failing_opener) is None


def test_ask_claude_needs_key_and_prompt() -> None:
    assert claude.ask_claude("hi", "") is None
    assert claude.ask_claude("   ", "fake-key") is None


def test_ask_claude_model_override() -> None:
    captured = []
    claude.ask_claude("hi", "fake-key", model="claude-sonnet-5",
                      opener=_ok_opener(_CLAUDE_OK, captured))
    body = json.loads(captured[0].data.decode("utf-8"))
    assert body["model"] == "claude-sonnet-5"


# --- key loading: env / file, never in code --------------------------------


def test_load_api_key_prefers_env(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_ANTHROPIC_API_KEY", "env-key-123")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert claude.load_api_key(str(tmp_path)) == "env-key-123"
    assert claude.key_source(str(tmp_path)) == "env"


def test_load_api_key_honours_standard_env_var(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("PETER_ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "std-key-456")
    assert claude.load_api_key(str(tmp_path)) == "std-key-456"


def test_load_api_key_reads_local_file(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("PETER_ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    (tmp_path / "claude_key.txt").write_text("file-key-789\n",
                                             encoding="utf-8")
    assert claude.load_api_key(str(tmp_path)) == "file-key-789"
    assert claude.key_source(str(tmp_path)) == "file"


def test_load_api_key_none_when_absent(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("PETER_ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert claude.load_api_key(str(tmp_path)) is None
    assert claude.key_source(str(tmp_path)) is None


# --- gate: same opt-in + own-key rule as Gemini ----------------------------


def test_claude_gate_refused_without_opt_in(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_ANTHROPIC_API_KEY", "test-key-not-real")
    assert claude.claude_allowed(_Config(), str(tmp_path)) is False
    assert "opt-in" in claude.claude_block_reason(_Config(), str(tmp_path))


def test_claude_gate_refused_without_key(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("PETER_ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    config = _Config(gemini_enabled=True)
    assert claude.claude_allowed(config, str(tmp_path)) is False
    assert "no API key" in claude.claude_block_reason(config, str(tmp_path))


def test_claude_gate_allowed_with_opt_in_and_key(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_ANTHROPIC_API_KEY", "test-key-not-real")
    # Either the shared cloud opt-in or a claude-specific one opens it.
    assert claude.claude_allowed(_Config(gemini_enabled=True),
                                 str(tmp_path)) is True
    assert claude.claude_allowed(_Config(claude_enabled=True),
                                 str(tmp_path)) is True


def test_claude_gate_is_per_provider_not_gemini_key(tmp_path, monkeypatch) -> None:
    # A Gemini key alone must NOT open Claude: each cloud provider
    # needs its own key.
    monkeypatch.setenv("PETER_GEMINI_API_KEY", "gemini-key-not-real")
    monkeypatch.delenv("PETER_ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert claude.claude_allowed(_Config(gemini_enabled=True),
                                 str(tmp_path)) is False


# --- ClaudeProvider adapter + router registration --------------------------


def test_claude_provider_asks_via_claude_module(monkeypatch):
    seen = {}

    def fake_ask(prompt, api_key, model=claude.DEFAULT_MODEL, **_kw):
        seen["prompt"] = prompt
        seen["api_key"] = api_key
        return "claude answer"

    monkeypatch.setattr(claude, "ask_claude", fake_ask)
    provider = ClaudeProvider(api_key="fake-key")
    assert provider.name == "claude"
    assert provider.ask("hello?") == "claude answer"
    assert seen == {"prompt": "hello?", "api_key": "fake-key"}


def test_claude_provider_raises_without_key_so_router_falls_back() -> None:
    provider = ClaudeProvider(api_key=None)
    with pytest.raises(RuntimeError, match="API key missing"):
        provider.ask("hello?")


def test_claude_provider_raises_on_empty_answer(monkeypatch) -> None:
    monkeypatch.setattr(claude, "ask_claude", lambda *a, **k: None)
    with pytest.raises(RuntimeError, match="no answer"):
        ClaudeProvider(api_key="fake-key").ask("hello?")


def test_router_falls_back_from_claude_to_local(monkeypatch):
    monkeypatch.setattr(claude, "ask_claude", lambda *a, **k: None)

    class _Local:
        name = "local"

        def ask(self, prompt):
            return "local answer"

    router = ProviderRouter(ClaudeProvider(api_key="fake-key"),
                            secondary=_Local(),
                            retry=RetryPolicy(max_retries=0),
                            sleep=lambda s: None)
    assert router.ask("hello?") == "local answer"
    assert router.last_provider == "local"


def test_build_provider_factory():
    class _LLM:
        def ask(self, prompt):
            return "x"

    assert isinstance(build_provider("local", llm=_LLM()), LocalProvider)
    assert isinstance(build_provider("gemini", api_key="k"), GeminiProvider)
    assert isinstance(build_provider("claude", api_key="k"), ClaudeProvider)
    with pytest.raises(ValueError, match="unknown provider"):
        build_provider("openai")
    with pytest.raises(ValueError, match="needs an LLM"):
        build_provider("local")


# --- selector: claude registered behind the gate ---------------------------


@pytest.fixture()
def sel_env(tmp_path, monkeypatch):
    monkeypatch.setenv("PETER_MODEL_SELECTION_FILE",
                       str(tmp_path / "model-selection.json"))
    monkeypatch.setenv("PETER_MODELS_DIR", str(tmp_path / "models"))
    return tmp_path


def test_selector_lists_claude_as_gated_cloud(sel_env) -> None:
    providers = ms.available_providers(_Config(), ".")
    assert [p["name"] for p in providers] == ["local", "gemini", "claude"]
    claude_row = next(p for p in providers if p["name"] == "claude")
    assert claude_row["kind"] == "cloud"
    assert claude_row["available"] is False


def test_selector_select_claude_refused_without_gate(sel_env) -> None:
    with pytest.raises(ValueError, match="opt-in"):
        ms.select("claude", config=_Config(), project_root=".")


def test_selector_select_claude_allowed_with_opt_in_and_key(
        sel_env, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_ANTHROPIC_API_KEY", "test-key-not-real")
    chosen = ms.select("claude", config=_Config(gemini_enabled=True),
                       project_root=".")
    assert chosen == {"provider": "claude", "model": None}
    assert ms.current_selection()["provider"] == "claude"


def test_selector_select_claude_refused_with_gemini_key_only(
        sel_env, tmp_path, monkeypatch) -> None:
    # Gemini's key must not open Claude's gate.
    monkeypatch.setenv("PETER_GEMINI_API_KEY", "gemini-key-not-real")
    monkeypatch.delenv("PETER_ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(ValueError, match="no API key"):
        ms.select("claude", config=_Config(gemini_enabled=True),
                  project_root=".")


# --- item 63: Qwen 3B + Gemma registered, 7B ruled out ---------------------


def test_known_local_models_include_3b_and_gemma() -> None:
    assert "qwen2.5-3b-instruct-q4_k_m.gguf" in ms.KNOWN_LOCAL_MODELS
    assert "gemma-2-2b-it-Q4_K_M.gguf" in ms.KNOWN_LOCAL_MODELS
    assert "qwen2.5-1.5b-instruct-q4_k_m.gguf" in ms.KNOWN_LOCAL_MODELS
    assert "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf" in ms.KNOWN_LOCAL_MODELS


def test_7b_never_registered_as_usable() -> None:
    assert "qwen2.5-7b-instruct-q4_k_m.gguf" not in ms.KNOWN_LOCAL_MODELS
    assert "qwen2.5-7b-instruct-q4_k_m.gguf" in llm.RULED_OUT_LOCAL_MODELS
    assert "6 GB" in llm.RULED_OUT_LOCAL_MODELS[
        "qwen2.5-7b-instruct-q4_k_m.gguf"]


def test_llm_catalog_matches_selector_registry() -> None:
    for entry in llm.LOCAL_MODEL_OPTIONS:
        assert entry["file"] in ms.KNOWN_LOCAL_MODELS
        assert entry["url"].startswith("https://huggingface.co/")
    # The new options are honest about being estimates, not downloads.
    assert llm.QWEN_3B_MODEL.get("size_estimated") is True
    assert llm.GEMMA_2B_MODEL.get("size_estimated") is True
    assert "phone_note" in llm.QWEN_3B_MODEL
    assert "phone_note" in llm.GEMMA_2B_MODEL


def test_hardware_notes_cover_every_known_model() -> None:
    for name in ms.KNOWN_LOCAL_MODELS:
        note = ms.hardware_note(name)
        assert note is not None, name
        assert note["phone_usable"] is True
        assert note["size_human"]
        assert note["note"]
    # 3B carries its headroom caveat in plain words.
    note_3b = ms.hardware_note("qwen2.5-3b-instruct-q4_k_m.gguf")
    assert "headroom" in note_3b["note"] or "free RAM" in note_3b["note"]
    assert ms.hardware_note("qwen2.5-7b-instruct-q4_k_m.gguf") is None


def test_list_local_models_reports_hardware_notes(sel_env) -> None:
    models_dir = sel_env / "models"
    models_dir.mkdir()
    (models_dir / "qwen2.5-3b-instruct-q4_k_m.gguf").write_bytes(b"fake")
    (models_dir / "mystery-model.gguf").write_bytes(b"fake")
    rows = {m["name"]: m for m in ms.list_local_models()}
    assert rows["qwen2.5-3b-instruct-q4_k_m.gguf"]["known"] is True
    assert rows["qwen2.5-3b-instruct-q4_k_m.gguf"]["phone_usable"] is True
    assert rows["mystery-model.gguf"]["known"] is False
    assert rows["mystery-model.gguf"]["phone_usable"] is None


def test_select_3b_requires_download_like_other_locals(sel_env) -> None:
    with pytest.raises(ValueError, match="not downloaded"):
        ms.select("local", "qwen2.5-3b-instruct-q4_k_m.gguf")
    models_dir = sel_env / "models"
    models_dir.mkdir()
    (models_dir / "qwen2.5-3b-instruct-q4_k_m.gguf").write_bytes(b"fake")
    chosen = ms.select("local", "qwen2.5-3b-instruct-q4_k_m.gguf")
    assert chosen["model"] == "qwen2.5-3b-instruct-q4_k_m.gguf"
