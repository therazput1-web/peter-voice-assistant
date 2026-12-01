"""Universal AI Brain + opt-in gate (Phase 2, A2.8 / A2.13, G3)."""

from types import SimpleNamespace

from peter.brain import Brain, cloud_allowed, cloud_block_reason


class _FakeProvider:
    def __init__(self, name, answer=None, fail=False):
        self.name = name
        self._answer = answer
        self.fail = fail
        self.asked = []

    def ask(self, prompt):
        self.asked.append(prompt)
        if self.fail:
            raise RuntimeError("provider down")
        return self._answer


def _config(gemini_enabled=False):
    return SimpleNamespace(gemini_enabled=gemini_enabled)


def test_cloud_off_by_default() -> None:
    assert cloud_allowed(_config(False), ".") is False
    reason = cloud_block_reason(_config(False), ".")
    assert "opt-in" in reason


def test_cloud_needs_key_even_when_opted_in(tmp_path, monkeypatch) -> None:
    # Opt-in on, but no key anywhere: still off.
    monkeypatch.delenv("PETER_GEMINI_API_KEY", raising=False)
    assert cloud_allowed(_config(True), str(tmp_path)) is False
    assert "API key" in cloud_block_reason(_config(True), str(tmp_path))


def test_cloud_allowed_with_opt_in_and_key(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_GEMINI_API_KEY", "test-key-not-real")
    assert cloud_allowed(_config(True), str(tmp_path)) is True
    assert cloud_block_reason(_config(True), str(tmp_path)) == ""


def test_brain_local_first_default() -> None:
    local = _FakeProvider("local", "local answer")
    brain = Brain(local=local, config=_config(False))
    assert brain.mode == "local-first"
    assert brain.ask("hello") == "local answer"
    assert brain.last_provider == "local"
    assert brain.cloud_enabled is False


def test_brain_cloud_first_without_opt_in_becomes_local() -> None:
    local = _FakeProvider("local", "local answer")
    cloud = _FakeProvider("gemini", "cloud answer")
    brain = Brain(local=local, cloud=cloud, config=_config(False),
                  mode="cloud-first")
    assert brain.mode == "local-first"
    assert brain.ask("hello") == "local answer"
    assert cloud.asked == []  # cloud never consulted


def test_brain_cloud_first_with_opt_in_and_key(monkeypatch) -> None:
    monkeypatch.setenv("PETER_GEMINI_API_KEY", "test-key-not-real")
    local = _FakeProvider("local", "local answer")
    cloud = _FakeProvider("gemini", "cloud answer")
    brain = Brain(local=local, cloud=cloud, config=_config(True),
                  mode="cloud-first")
    assert brain.mode == "cloud-first"
    assert brain.ask("hello") == "cloud answer"
    assert brain.last_provider == "gemini"


def test_brain_falls_back_to_local_when_cloud_fails(monkeypatch) -> None:
    monkeypatch.setenv("PETER_GEMINI_API_KEY", "test-key-not-real")
    local = _FakeProvider("local", "local answer")
    cloud = _FakeProvider("gemini", fail=True)
    brain = Brain(local=local, cloud=cloud, config=_config(True),
                  mode="cloud-first")
    assert brain.ask("hello") == "local answer"
    assert brain.last_provider == "local"


def test_brain_no_provider_returns_none() -> None:
    brain = Brain(local=None, cloud=None, config=_config(False))
    assert brain.ask("hello") is None
    status = brain.status()
    assert status["mode"] == "local-first"
    assert status["cloud_allowed"] is False


def test_brain_status_names_the_block_reason() -> None:
    brain = Brain(local=_FakeProvider("local", "x"), config=_config(False))
    assert "opt-in" in brain.status()["cloud_block_reason"]
