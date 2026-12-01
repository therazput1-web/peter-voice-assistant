"""PETER 4.1 P3 — task-aware model routing (items 64–65).

Pure policy tests: no network, no models, no keys. Fake providers
answer from canned strings; the routing policy only ever sees the
prompt text and the gate state.
"""

import pytest

from peter import model_selector as ms
from peter.providers import RetryPolicy, TaskAwareRouter


class _Config:
    def __init__(self, gemini_enabled=False, claude_enabled=False):
        self.gemini_enabled = gemini_enabled
        self.claude_enabled = claude_enabled


class _Fake:
    def __init__(self, name, answer, fail=False):
        self.name = name
        self._answer = answer
        self._fail = fail
        self.asked = []

    def ask(self, prompt):
        self.asked.append(prompt)
        if self._fail:
            raise RuntimeError(f"{self.name} is down")
        return self._answer


@pytest.fixture()
def gated_env(tmp_path, monkeypatch):
    """Both cloud keys present, so the gate passes for both."""
    monkeypatch.setenv("PETER_GEMINI_API_KEY", "gemini-key-not-real")
    monkeypatch.setenv("PETER_ANTHROPIC_API_KEY", "claude-key-not-real")
    return tmp_path


# --- classify_task ----------------------------------------------------------


def test_classify_simple_prompt_is_low_and_latency_sensitive() -> None:
    task = ms.classify_task("what time is it?")
    assert task["complexity"] == "low"
    assert task["latency_sensitive"] is True
    assert task["privacy"] == "low"


def test_classify_complex_prompt_is_high() -> None:
    task = ms.classify_task(
        "Explain the difference between TCP and UDP and compare them.")
    assert task["complexity"] == "high"
    assert task["latency_sensitive"] is False
    assert "explain" in task["signals"]


def test_classify_long_prompt_is_high_even_without_keywords() -> None:
    task = ms.classify_task("word " * 300)
    assert task["complexity"] == "high"
    assert task["length_chars"] > 1000


def test_classify_medium_prompt_by_length() -> None:
    task = ms.classify_task("please tell me about the weather " * 20)
    assert task["complexity"] == "medium"


def test_classify_private_prompt_is_high_privacy() -> None:
    task = ms.classify_task("remember my password is hunter2")
    assert task["privacy"] == "high"
    assert "password" in task["signals"]


def test_classify_empty_prompt_is_medium_not_crash() -> None:
    task = ms.classify_task("")
    assert task["complexity"] == "medium"
    assert task["privacy"] == "low"


# --- score_providers --------------------------------------------------------


def test_scores_local_wins_simple_task_when_cloud_gated() -> None:
    task = ms.classify_task("what time is it?")
    scores = ms.score_providers(task, config=_Config(), project_root=".")
    assert scores["local"]["available"] is True
    assert scores["gemini"]["available"] is False
    assert scores["claude"]["available"] is False
    assert scores["gemini"]["score"] == 0.0
    assert scores["claude"]["score"] == 0.0


def test_scores_cloud_beats_local_on_complex_task(gated_env) -> None:
    config = _Config(gemini_enabled=True)
    task = ms.classify_task("Write an essay comparing TCP and UDP.")
    scores = ms.score_providers(task, config=config,
                                project_root=str(gated_env))
    assert scores["gemini"]["available"] is True
    assert scores["gemini"]["score"] > scores["local"]["score"]
    assert "complex task" in " ".join(scores["gemini"]["reasons"])


def test_scores_local_beats_cloud_on_private_task(gated_env) -> None:
    config = _Config(gemini_enabled=True, claude_enabled=True)
    task = ms.classify_task("remember my diary entry about my bank account")
    scores = ms.score_providers(task, config=config,
                                project_root=str(gated_env))
    assert scores["local"]["score"] > scores["gemini"]["score"]
    assert scores["local"]["score"] > scores["claude"]["score"]
    assert "on-device" in " ".join(scores["local"]["reasons"])


def test_scores_local_wins_simple_task_even_when_cloud_allowed(gated_env) -> None:
    config = _Config(gemini_enabled=True, claude_enabled=True)
    task = ms.classify_task("what time is it?")
    scores = ms.score_providers(task, config=config,
                                project_root=str(gated_env))
    assert scores["local"]["score"] > scores["gemini"]["score"]
    assert scores["local"]["score"] > scores["claude"]["score"]


def test_scores_unknown_candidate_ignored() -> None:
    task = ms.classify_task("hello")
    scores = ms.score_providers(task, candidates=["local", "openai"])
    assert set(scores) == {"local"}


# --- route_for_task ---------------------------------------------------------


def test_route_simple_task_is_local_with_no_fallback_when_gated() -> None:
    decision = ms.route_for_task("what time is it?", config=_Config(),
                                 project_root=".")
    assert decision["provider"] == "local"
    assert decision["fallback"] is None
    assert "local" in decision["reason"].lower() or "simple" in decision[
        "reason"].lower()


def test_route_complex_task_is_cloud_with_local_fallback(gated_env) -> None:
    decision = ms.route_for_task(
        "Explain how TCP congestion control works and compare it with UDP.",
        config=_Config(gemini_enabled=True), project_root=str(gated_env))
    assert decision["provider"] in ("gemini", "claude")
    assert decision["fallback"] == "local"
    assert decision["scores"][decision["provider"]]["available"] is True


def test_route_private_task_stays_local_even_when_cloud_allowed(gated_env) -> None:
    decision = ms.route_for_task(
        "remember my password is hunter2",
        config=_Config(gemini_enabled=True, claude_enabled=True),
        project_root=str(gated_env))
    assert decision["provider"] == "local"
    assert decision["fallback"] in ("gemini", "claude")


def test_route_never_picks_gated_off_cloud(gated_env) -> None:
    # Gemini key present but Claude key removed: claude can never win.
    import os
    os.environ.pop("PETER_ANTHROPIC_API_KEY", None)
    decision = ms.route_for_task(
        "Write a detailed essay comparing TCP and UDP protocols.",
        config=_Config(gemini_enabled=True, claude_enabled=True),
        project_root=str(gated_env))
    assert decision["provider"] == "gemini"
    assert "claude" not in (decision["provider"], decision["fallback"]) \
        or decision["fallback"] is None


def test_route_respects_candidate_restriction() -> None:
    decision = ms.route_for_task(
        "Write a detailed essay comparing TCP and UDP protocols.",
        candidates=["local"])
    assert decision["provider"] == "local"
    assert decision["fallback"] is None


def test_route_stored_mode_does_not_override_task_policy(gated_env) -> None:
    # The task policy REPLACES the stored-mode-only choice: a stored
    # "gemini" does not drag a private prompt to the cloud, and a
    # stored "local" does not keep a complex prompt local.
    private = ms.route_for_task(
        "remember my password is hunter2",
        config=_Config(gemini_enabled=True, claude_enabled=True),
        project_root=str(gated_env),
        stored={"provider": "gemini", "model": None})
    assert private["provider"] == "local"
    complex_task = ms.route_for_task(
        "Write a detailed essay comparing TCP and UDP protocols.",
        config=_Config(gemini_enabled=True),
        project_root=str(gated_env),
        stored={"provider": "local", "model": None})
    # Either cloud provider is a task-policy win over stored local;
    # the two clouds tie on score and claude wins alphabetically.
    assert complex_task["provider"] in ("gemini", "claude")


def test_route_returns_task_scores_and_reason() -> None:
    decision = ms.route_for_task("what time is it?")
    assert decision["task"]["complexity"] == "low"
    assert set(decision["scores"]) >= {"local", "gemini", "claude"}
    assert decision["reason"]
    assert decision["model"] is None


def test_route_local_model_comes_from_stored_selection() -> None:
    decision = ms.route_for_task(
        "what time is it?",
        stored={"provider": "local",
                "model": "qwen2.5-3b-instruct-q4_k_m.gguf"})
    assert decision["provider"] == "local"
    assert decision["model"] == "qwen2.5-3b-instruct-q4_k_m.gguf"


# --- TaskAwareRouter: policy + existing fallback behaviour ------------------


def _route_fn_with_config(config, project_root):
    def route(prompt, task=None, candidates=None):
        return ms.route_for_task(prompt, task=task, config=config,
                                 project_root=project_root,
                                 candidates=candidates)

    return route


def test_task_router_asks_local_for_simple_prompt() -> None:
    local = _Fake("local", "local answer")
    cloud = _Fake("gemini", "cloud answer")
    router = TaskAwareRouter({"local": local, "gemini": cloud},
                             route_fn=_route_fn_with_config(_Config(), "."),
                             sleep=lambda s: None)
    assert router.ask("what time is it?") == "local answer"
    assert router.last_provider == "local"
    assert router.last_decision["provider"] == "local"
    assert cloud.asked == []


def test_task_router_asks_cloud_for_complex_prompt(gated_env) -> None:
    local = _Fake("local", "local answer")
    cloud = _Fake("gemini", "cloud answer")
    router = TaskAwareRouter(
        {"local": local, "gemini": cloud},
        route_fn=_route_fn_with_config(_Config(gemini_enabled=True),
                                       str(gated_env)),
        sleep=lambda s: None)
    assert router.ask("Write an essay comparing TCP and UDP in detail.") \
        == "cloud answer"
    assert router.last_provider == "gemini"
    assert router.last_decision["fallback"] == "local"


def test_task_router_falls_back_to_local_when_cloud_fails(gated_env) -> None:
    local = _Fake("local", "local answer")
    cloud = _Fake("gemini", "cloud answer", fail=True)
    router = TaskAwareRouter(
        {"local": local, "gemini": cloud},
        route_fn=_route_fn_with_config(_Config(gemini_enabled=True),
                                       str(gated_env)),
        retry=RetryPolicy(max_retries=0),
        sleep=lambda s: None)
    # Policy picks cloud for the complex prompt; the cloud fails;
    # the existing ProviderRouter fallback answers from local.
    assert router.ask("Write an essay comparing TCP and UDP in detail.") \
        == "local answer"
    assert router.last_provider == "local"


def test_task_router_private_task_never_touches_cloud(gated_env) -> None:
    local = _Fake("local", "local answer")
    cloud = _Fake("gemini", "cloud answer")
    router = TaskAwareRouter(
        {"local": local, "gemini": cloud},
        route_fn=_route_fn_with_config(
            _Config(gemini_enabled=True, claude_enabled=True),
            str(gated_env)),
        sleep=lambda s: None)
    assert router.ask("remember my password is hunter2") == "local answer"
    assert cloud.asked == []


def test_task_router_default_route_gates_cloud_off() -> None:
    # No route_fn and no config: the default policy has no opt-in,
    # so even a present cloud provider is never picked.
    local = _Fake("local", "local answer")
    cloud = _Fake("gemini", "cloud answer")
    router = TaskAwareRouter({"local": local, "gemini": cloud},
                            sleep=lambda s: None)
    assert router.ask("Write an essay comparing TCP and UDP in detail.") \
        == "local answer"
    assert cloud.asked == []


def test_task_router_needs_local_provider() -> None:
    with pytest.raises(ValueError, match="'local' provider"):
        TaskAwareRouter({"gemini": _Fake("gemini", "x")})
    with pytest.raises(ValueError, match="at least one provider"):
        TaskAwareRouter({})


def test_task_router_accepts_preclassified_task():
    local = _Fake("local", "local answer")
    cloud = _Fake("gemini", "cloud answer")
    seen = {}

    def route(prompt, task=None, candidates=None):
        seen["task"] = task
        return {"provider": "gemini", "model": None, "fallback": "local",
                "task": task or {}, "scores": {}, "reason": "test"}

    router = TaskAwareRouter({"local": local, "gemini": cloud},
                             route_fn=route, sleep=lambda s: None)
    task = ms.classify_task("Write an essay comparing TCP and UDP.")
    assert router.ask("anything", task=task) == "cloud answer"
    assert seen["task"] == task


def test_task_router_health_status_lists_all_providers() -> None:
    router = TaskAwareRouter({"local": _Fake("local", "x"),
                              "gemini": _Fake("gemini", "x")},
                             sleep=lambda s: None)
    status = router.health_status()
    assert set(status) == {"local", "gemini"}


def test_router_pair_reused_so_breaker_state_survives() -> None:
    # Two identical complex asks share one ProviderRouter instance:
    # the breaker is not reset between turns.
    local = _Fake("local", "local answer")
    cloud = _Fake("gemini", "cloud answer", fail=True)
    router = TaskAwareRouter(
        {"local": local, "gemini": cloud},
        route_fn=lambda p, task=None, candidates=None: {
            "provider": "gemini", "model": None, "fallback": "local",
            "task": {}, "scores": {}, "reason": "test"},
        retry=RetryPolicy(max_retries=0), sleep=lambda s: None)
    router.ask("complex question one")
    router.ask("complex question two")
    assert len(router._routers) == 1
    assert router.last_provider == "local"
