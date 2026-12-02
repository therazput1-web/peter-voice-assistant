"""PETER 5.0 Section 10, item 10.30: network interruption recovery.

No real network calls anywhere in this file: the "network" is a
fake provider whose ``ask`` raises ``ConnectionError`` on demand,
so a dropped connection, a mid-session outage and a recovery are
all simulated deterministically. What is verified:

* a transient failure is retried and then succeeds (recovery);
* a dead primary falls back to the secondary (local/offline)
  provider and the answer still arrives;
* the circuit breaker opens after repeated failures — the dead
  provider is skipped, not hammered — and closes again after
  the cooldown, so a recovered provider is used again;
* a mid-session outage (works, then drops, then recovers) ends
  with the primary answering again;
* the degradation matrix reports the offline fallback honestly
  when the network is down.
"""

from peter.degradation import MATRIX, degradation_status
from peter.providers import (CircuitBreaker, ProviderRouter, RetryPolicy)


class _ConnectionDrop(ConnectionError):
    """A simulated transport failure (mocked network loss)."""


class _FlakyPrimary:
    """Fails the first ``fail_first`` asks, then answers."""

    name = "gemini"

    def __init__(self, fail_first: int):
        self.fail_first = fail_first
        self.calls = 0

    def ask(self, prompt: str) -> str:
        self.calls += 1
        if self.calls <= self.fail_first:
            raise _ConnectionDrop("simulated network loss")
        return f"cloud answer to {prompt}"


class _DeadPrimary:
    """Never answers — the network is down for the whole session."""

    name = "gemini"

    def __init__(self):
        self.calls = 0

    def ask(self, prompt: str) -> str:
        self.calls += 1
        raise _ConnectionDrop("simulated network loss")


class _LocalFallback:
    """Offline-only provider: answers without any network."""

    name = "local"

    def __init__(self):
        self.calls = 0

    def ask(self, prompt: str) -> str:
        self.calls += 1
        return f"offline answer to {prompt}"


class _Clock:
    def __init__(self, now: float = 1000.0):
        self.now = now

    def __call__(self) -> float:
        return self.now


def _router(primary, secondary=None, *, threshold=3, cooldown=60.0,
            clock=None, max_retries=2):
    breaker = CircuitBreaker(failure_threshold=threshold, cooldown_s=cooldown,
                             clock=clock or _Clock())
    return ProviderRouter(primary, secondary,
                          retry=RetryPolicy(max_retries=max_retries),
                          breaker=breaker, sleep=lambda _s: None)


def test_transient_failure_recovers_via_retry() -> None:
    """One dropped ask is retried; the same call then succeeds."""
    primary = _FlakyPrimary(fail_first=1)
    router = _router(primary)
    assert router.ask("hello") == "cloud answer to hello"
    assert primary.calls == 2  # 1 failed + 1 retried
    assert router.last_provider == "gemini"
    assert router.breaker.failures == 0  # a success resets the breaker


def test_dead_primary_falls_back_to_offline_provider() -> None:
    """Network down for the whole session: local answers instead."""
    primary = _DeadPrimary()
    local = _LocalFallback()
    router = _router(primary, local)
    assert router.ask("what is the time") == "offline answer to what is the time"
    assert router.last_provider == "local"
    assert local.calls == 1
    assert router.breaker.failures == 1


def test_breaker_opens_and_skips_dead_provider() -> None:
    """After 3 failed turns the breaker opens: the dead provider
    is not even called on the next turn — it is skipped, not
    hammered — and the fallback answers immediately."""
    primary = _DeadPrimary()
    local = _LocalFallback()
    router = _router(primary, local, threshold=3)
    for _ in range(3):
        assert router.ask("q").startswith("offline answer")
    assert primary.calls == 3 * (2 + 1)  # 3 turns x (1 + 2 retries)
    assert router.breaker.is_open is True
    before = primary.calls
    assert router.ask("q").startswith("offline answer")
    assert primary.calls == before  # skipped while the breaker is open


def test_breaker_closes_after_cooldown_and_primary_recovers() -> None:
    """The outage ends during the cooldown: once the cooldown
    passes, the primary is tried again and answers."""
    clock = _Clock()
    primary = _FlakyPrimary(fail_first=9)  # dead for the first 3 turns
    local = _LocalFallback()
    router = _router(primary, local, threshold=3, cooldown=60.0, clock=clock)
    for _ in range(3):
        assert router.ask("q").startswith("offline answer")
    assert router.breaker.is_open is True
    clock.now += 59.0
    assert router.ask("q").startswith("offline answer")  # still cooling down
    clock.now += 2.0  # past the 60 s cooldown
    assert router.ask("q") == "cloud answer to q"  # primary recovered
    assert router.last_provider == "gemini"
    assert router.breaker.is_open is False


def test_mid_session_outage_then_recovery() -> None:
    """Works, drops mid-session, recovers: the session survives
    the outage on the fallback and returns to the primary."""
    primary = _FlakyPrimary(fail_first=0)
    local = _LocalFallback()
    router = _router(primary, local)

    assert router.ask("one") == "cloud answer to one"  # healthy
    # The network drops mid-session: the next 3 asks all fail.
    primary.fail_first = 10**9
    primary.calls = 0
    assert router.ask("two").startswith("offline answer")  # fallback holds
    assert local.calls == 1
    # The network comes back: the primary answers again.
    primary.fail_first = 0
    assert router.ask("three") == "cloud answer to three"
    assert router.last_provider == "gemini"


def test_health_status_reports_breaker_state() -> None:
    """health_status shows the open circuit while the outage lasts."""
    primary = _DeadPrimary()
    local = _LocalFallback()
    router = _router(primary, local, threshold=1)
    router.ask("q")
    status = router.health_status()
    assert status["gemini"]["circuit"] == "open"
    assert status["gemini"]["failures"] == 1
    assert status["local"]["circuit"] == "closed"


def test_no_secondary_means_honest_failure_not_silent_answer() -> None:
    """With no fallback configured, a dead network raises — Peter
    must not invent an answer when nothing can answer."""
    primary = _DeadPrimary()
    router = _router(primary, max_retries=0)
    try:
        router.ask("q")
    except RuntimeError as exc:
        assert "failed and no secondary" in str(exc)
    else:
        raise AssertionError("expected RuntimeError")


def test_degradation_matrix_offline_fallback() -> None:
    """The matrix maps 'network down' to offline-only answers."""
    assert MATRIX["network"]["fallback"].startswith("Offline-only answers")
    rows = {row["capability"]: row for row in
            degradation_status({"network": False, "local_llm": True})}
    assert rows["network"]["available"] is False
    assert "Offline-only" in rows["network"]["fallback"]
    assert rows["local_llm"]["available"] is True
