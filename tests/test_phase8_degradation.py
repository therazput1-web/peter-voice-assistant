"""Phase 8 tests: network-failure handling — every case of the
Phase 1 degradation matrix (3I.70 / 2D.25) actually behaves as
documented. A case that only exists on paper fails here.
"""

import requests

from peter.assistant import Assistant
from peter.config import Config
from peter.degradation import MATRIX, degradation_status, detect
from peter.providers import CircuitBreaker, ProviderRouter, RetryPolicy
from peter.skills import weather as weather_handler


class _Ctx:
    def __init__(self, config):
        self.said = []
        self.config = config
        self.project_root = "/tmp"
        self.store = None

    def say(self, text):
        self.said.append(str(text))

    def t(self, key, **kwargs):
        from peter.strings import STRINGS

        template = STRINGS.get("en", {}).get(key, key)
        try:
            return template.format(**kwargs)
        except (KeyError, IndexError):
            return template


def test_matrix_covers_every_capability_with_a_fallback() -> None:
    assert set(MATRIX) == {"local_llm", "network", "microphone", "tts",
                           "wake_word", "gemini"}
    for name, info in MATRIX.items():
        assert info["requires"], f"{name} has no requires"
        assert info["fallback"], f"{name} has no fallback"


def test_degradation_status_marks_unavailable_as_degraded() -> None:
    rows = degradation_status({"local_llm": False, "network": False,
                               "microphone": False, "tts": False,
                               "wake_word": False, "gemini": False})
    assert len(rows) == 6
    for row in rows:
        assert row["status"] == "degraded"
        assert row["fallback"], f"{row['capability']} has no fallback text"
    ok = degradation_status({name: True for name in MATRIX})
    assert all(row["status"] == "ok" for row in ok)
    unknown = degradation_status({})
    assert all(row["status"] == "unknown" for row in unknown)


def test_detect_never_raises_and_reports_all_capabilities() -> None:
    result = detect()
    assert set(result) == set(MATRIX)
    assert all(isinstance(v, bool) for v in result.values())


def test_model_missing_means_llm_step_skipped_not_a_crash(tmp_path,
                                                          monkeypatch) -> None:
    monkeypatch.setenv("PETER_PROFILE_DIR", str(tmp_path / "profile"))
    monkeypatch.setenv("PETER_DB_PATH", str(tmp_path / "peter.db"))
    monkeypatch.setenv("PETER_TRACE_FILE", "")
    config = Config.load("config.example.json")
    config.llm_enabled = False
    assistant = Assistant(config, ".", text_mode=True)
    said = []
    assistant.say = said.append
    assistant.handle("asdfghjkl zxcvbnm")
    assert said, "no reply at all when the LLM is off"
    assert "did not understand" in " ".join(said).lower() or \
        "didn't understand" in " ".join(said).lower() or \
        "sorry" in " ".join(said).lower()


def test_text_mode_is_the_microphone_fallback(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_PROFILE_DIR", str(tmp_path / "profile"))
    monkeypatch.setenv("PETER_DB_PATH", str(tmp_path / "peter.db"))
    monkeypatch.setenv("PETER_TRACE_FILE", "")
    config = Config.load("config.example.json")
    config.llm_enabled = False
    assistant = Assistant(config, ".", text_mode=True)
    said = []
    assistant.say = said.append
    assistant.handle("what is the time")
    assert said and "It is" in said[0]


def test_network_down_weather_says_so_instead_of_inventing(monkeypatch) -> None:
    def _down(*args, **kwargs):
        raise requests.exceptions.ConnectionError("network is down")

    monkeypatch.setattr(requests, "get", _down)
    config = Config.load("config.example.json")
    config.default_city = "Delhi"
    ctx = _Ctx(config)
    weather_handler(ctx, "weather in Delhi")
    assert ctx.said
    assert "could not reach the weather service" in ctx.said[0]
    assert "Smoky" not in ctx.said[0] and "°F" not in ctx.said[0]


def test_provider_network_failure_falls_back_to_secondary():
    class _Down:
        name = "gemini"

        def ask(self, prompt):
            raise requests.exceptions.ConnectionError("network is down")

    class _Local:
        name = "local"

        def ask(self, prompt):
            return "local answer"

    router = ProviderRouter(_Down(), _Local(),
                            retry=RetryPolicy(max_retries=0),
                            breaker=CircuitBreaker(failure_threshold=99),
                            sleep=lambda s: None)
    assert router.ask("hi") == "local answer"
    assert router.last_provider == "local"


def test_provider_both_down_raises_plainly_not_a_crash() -> None:
    class _Down:
        name = "gemini"

        def ask(self, prompt):
            raise requests.exceptions.ConnectionError("network is down")

    router = ProviderRouter(_Down(), None,
                            retry=RetryPolicy(max_retries=0),
                            breaker=CircuitBreaker(failure_threshold=99),
                            sleep=lambda s: None)
    try:
        router.ask("hi")
    except RuntimeError as exc:
        assert "failed and no secondary" in str(exc)
    else:
        raise AssertionError("expected RuntimeError when every provider is down")
