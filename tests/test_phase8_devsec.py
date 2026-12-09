"""Phase 8 tests: devsec tool wiring (3G.46–55) + provider rate-limit
hook (3I.71) + Phase 8 CLI commands."""

import pytest

from peter.agents import AGENT_SPECS
from peter.providers import (CircuitBreaker, ProviderRouter, RetryPolicy)
from peter.reliability import RateLimitTracker
from peter.tools import all_tools, get_tool


class _Ctx:
    def __init__(self):
        self.said = []
        self.config = None
        self.project_root = "/tmp"
        self.store = None

    def say(self, text):
        self.said.append(str(text))

    def t(self, key, **kwargs):
        return key


def test_devsec_tool_registers_and_counts() -> None:
    names = {t.name for t in all_tools()}
    assert "devsec" in names
    assert len(all_tools()) == 79
    assert get_tool("devsec").read_only is True
    # The coding + security agents gained the tool (3G wiring).
    assert "devsec" in AGENT_SPECS["coding"]["tools"]
    assert "devsec" in AGENT_SPECS["security"]["tools"]


def test_devsec_tool_analyses_a_repo(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    repo = tmp_path / "my-app"
    repo.mkdir()
    (repo / "main.py").write_text("print('hi')\n")
    (repo / "test_main.py").write_text("def test_x():\n    assert True\n")
    ctx = _Ctx()
    get_tool("devsec").handler(ctx, f"analyse repo {repo}")
    assert ctx.said
    assert "2 files" in ctx.said[0]
    assert "has tests" in ctx.said[0]


def test_devsec_tool_review_checklist(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    repo = tmp_path / "my-app"
    repo.mkdir()
    (repo / "main.py").write_text("print('hi')\n")
    ctx = _Ctx()
    get_tool("devsec").handler(ctx, f"review repo {repo}")
    assert ctx.said and "Review checklist" in ctx.said[0]
    assert "need attention" in ctx.said[0]


def test_devsec_tool_log_summary_and_env(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    log = tmp_path / "app.log"
    log.write_text("2026-12-01 10:00:00 ERROR something failed\n"
                   "2026-12-01 10:01:00 INFO ok\n")
    ctx = _Ctx()
    get_tool("devsec").handler(ctx, f"summarise log {log}")
    assert ctx.said and "2 lines read" in ctx.said[0]
    ctx2 = _Ctx()
    get_tool("devsec").handler(ctx2, "dev environment")
    assert ctx2.said and "Python" in ctx2.said[0]


def test_devsec_tool_snippet_and_scan(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    ctx = _Ctx()
    get_tool("devsec").handler(ctx, "code snippet python function")
    assert ctx.said and "python function template" in ctx.said[0]
    target = tmp_path / "leak.py"
    target.write_text('password = "hunter22"\n')
    ctx2 = _Ctx()
    get_tool("devsec").handler(ctx2, f"scan file {target}")
    assert ctx2.said and "1 finding" in ctx2.said[0]


def test_devsec_tool_refuses_outside_home_and_profile(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PETER_PROFILE_DIR", str(tmp_path / ".peter"))
    ctx = _Ctx()
    get_tool("devsec").handler(ctx, "analyse repo /etc")
    assert ctx.said and "home directory" in ctx.said[0]
    ctx2 = _Ctx()
    get_tool("devsec").handler(ctx2,
                               f"analyse repo {tmp_path / '.peter'}")
    assert ctx2.said and "profile directory" in ctx2.said[0]


def test_devsec_tool_usage_line() -> None:
    ctx = _Ctx()
    get_tool("devsec").handler(ctx, "devsec")
    assert ctx.said and "analyse repo" in ctx.said[0]


class _FlakyProvider:
    name = "gemini"

    def __init__(self, failures):
        self.failures = list(failures)
        self.calls = 0

    def ask(self, prompt):
        self.calls += 1
        if self.failures:
            raise self.failures.pop(0)
        return "answer"


class _RateLimitError(Exception):
    def __init__(self, message, retry_after=None):
        super().__init__(message)
        self.retry_after = retry_after


def test_router_records_429_in_tracker() -> None:
    tracker = RateLimitTracker()
    provider = _FlakyProvider(
        [_RateLimitError("429 Too Many Requests", retry_after=45),
         _RateLimitError("429 Too Many Requests", retry_after=45)])
    router = ProviderRouter(provider, retry=RetryPolicy(max_retries=1),
                            breaker=CircuitBreaker(failure_threshold=99),
                            sleep=lambda s: None, rate_limits=tracker)
    with pytest.raises(RuntimeError):
        router.ask("hi")
    assert tracker.is_limited("gemini") is True
    assert tracker.wait_seconds("gemini") == pytest.approx(45.0, abs=1.0)
    assert tracker.status()["gemini"]["hits"] == 2
    assert "gemini" in router.health_status()
    assert router.health_status()["gemini"]["rate_limited"] is True


def test_router_clears_limit_on_success() -> None:
    tracker = RateLimitTracker()
    provider = _FlakyProvider(
        [_RateLimitError("rate limit exceeded: retry_after=10")])
    router = ProviderRouter(provider, retry=RetryPolicy(max_retries=1),
                            breaker=CircuitBreaker(failure_threshold=99),
                            sleep=lambda s: None, rate_limits=tracker)
    assert router.ask("hi") == "answer"
    assert tracker.status() == {}


def test_router_without_tracker_behaves_as_before() -> None:
    provider = _FlakyProvider([RuntimeError("boom")])
    router = ProviderRouter(provider, retry=RetryPolicy(max_retries=0),
                            breaker=CircuitBreaker(failure_threshold=99),
                            sleep=lambda s: None)
    with pytest.raises(RuntimeError):
        router.ask("hi")
