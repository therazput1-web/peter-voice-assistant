"""Provider adapters: retry, backoff, circuit breaker, fallback
(Phase 1, F1.17).

The AI brain talks to providers through this layer, never directly:

- :class:`RetryPolicy` — bounded retries with exponential backoff.
- :class:`CircuitBreaker` — after N consecutive failures the provider
  is skipped for a cooldown, so a dead provider does not stall every
  turn.
- :class:`ProviderRouter` — primary + secondary provider; a failed
  primary falls back to the secondary, and :meth:`health_status`
  reports both.

Providers are plain objects with ``ask(prompt) -> str`` and a
``name``. The local LLM and Gemini adapters below wrap the existing
implementations; tests use tiny fakes.
"""

from __future__ import annotations

import time
from typing import Protocol


class Provider(Protocol):
    name: str

    def ask(self, prompt: str) -> str:
        ...


class RetryPolicy:
    """Bounded retries with exponential backoff (no jitter — deterministic)."""

    def __init__(self, max_retries: int = 2, base_delay: float = 0.5,
                 factor: float = 2.0):
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.factor = factor

    def delay(self, attempt: int) -> float:
        """Delay before retry number ``attempt`` (1-based)."""
        return self.base_delay * (self.factor ** (attempt - 1))


class CircuitBreaker:
    """Skip a provider for a while after repeated failures."""

    def __init__(self, failure_threshold: int = 3, cooldown_s: float = 60.0,
                 clock: callable = time.monotonic):
        self.failure_threshold = failure_threshold
        self.cooldown_s = cooldown_s
        self._clock = clock
        self.failures = 0
        self.opened_at: float | None = None

    @property
    def is_open(self) -> bool:
        if self.opened_at is None:
            return False
        if self._clock() - self.opened_at >= self.cooldown_s:
            self.opened_at = None
            self.failures = 0
            return False
        return True

    def record_success(self) -> None:
        self.failures = 0
        self.opened_at = None

    def record_failure(self) -> None:
        self.failures += 1
        if self.failures >= self.failure_threshold:
            self.opened_at = self._clock()


class LocalProvider:
    """Adapter over the on-device llama.cpp brain (``peter.llm``)."""

    name = "local"

    def __init__(self, llm):
        self._llm = llm

    def ask(self, prompt: str) -> str:
        return self._llm.ask(prompt)


class GeminiProvider:
    """Adapter over Gemini (cloud; needs the user's key + opt-in)."""

    name = "gemini"

    def __init__(self, api_key: str | None = None):
        from . import gemini

        self._gemini = gemini
        self._api_key = api_key

    def ask(self, prompt: str) -> str:
        return self._gemini.ask_gemini(prompt, api_key=self._api_key)


class ProviderRouter:
    """Primary + secondary provider with retry, breaker and fallback."""

    def __init__(self, primary: Provider, secondary: Provider | None = None,
                 retry: RetryPolicy | None = None,
                 breaker: CircuitBreaker | None = None,
                 sleep: callable = time.sleep):
        self.primary = primary
        self.secondary = secondary
        self.retry = retry or RetryPolicy()
        self.breaker = breaker or CircuitBreaker()
        self._sleep = sleep
        #: Name of the provider that answered the last call (Phase 2).
        self.last_provider: str | None = None

    def _ask_once(self, provider: Provider, prompt: str) -> str:
        last_error: Exception | None = None
        for attempt in range(1, self.retry.max_retries + 2):
            try:
                return provider.ask(prompt)
            except Exception as exc:  # noqa: BLE001 — any provider
                # failure must trigger retry/fallback, not crash the turn.
                last_error = exc
                if attempt <= self.retry.max_retries:
                    self._sleep(self.retry.delay(attempt))
        raise last_error  # type: ignore[misc]

    def ask(self, prompt: str) -> str:
        """Ask the primary; on failure, fall back to the secondary.

        Phase 2: :attr:`last_provider` records which provider
        actually answered (the brain reports it so the user can see
        where an answer came from).
        """
        if not self.breaker.is_open:
            try:
                answer = self._ask_once(self.primary, prompt)
                self.breaker.record_success()
                self.last_provider = getattr(self.primary, "name", "primary")
                return answer
            except Exception:
                self.breaker.record_failure()
        if self.secondary is not None:
            answer = self._ask_once(self.secondary, prompt)
            self.last_provider = getattr(self.secondary, "name", "secondary")
            return answer
        raise RuntimeError(f"provider {self.primary.name} failed and no secondary")

    def health_status(self) -> dict:
        """Health of both providers (for the dashboard / status command)."""
        return {
            self.primary.name: {
                "circuit": "open" if self.breaker.is_open else "closed",
                "failures": self.breaker.failures,
            },
            (self.secondary.name if self.secondary else "none"): {
                "circuit": "closed",
                "failures": 0,
            },
        }
