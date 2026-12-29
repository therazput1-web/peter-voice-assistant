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

import re
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from .reliability import RateLimitTracker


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
                 clock: Callable[[], float] = time.monotonic):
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
        # ask_gemini needs a str key ("" behaves exactly like None
        # inside it - a falsy key returns None) and returns None on
        # failure; the Provider contract is -> str, so normalise the
        # failure to "" instead of leaking None to callers.
        answer = self._gemini.ask_gemini(prompt, api_key=self._api_key or "")
        return answer or ""


class ClaudeProvider:
    """Adapter over Claude / Anthropic (cloud; needs the user's key + opt-in).

    Same gate as Gemini (see :func:`peter.claude.claude_allowed`):
    explicit cloud opt-in AND the user's own Anthropic key. No key
    is stored here beyond the one the caller passes in, and it is
    never logged.

    Unlike :class:`GeminiProvider` (which returns None on failure),
    this adapter raises :class:`RuntimeError` when the key is missing
    or Claude returns no answer — so :class:`ProviderRouter` treats
    it as a failure and falls back to the secondary provider instead
    of silently ending the turn with no answer.
    """

    name = "claude"

    def __init__(self, api_key: str | None = None):
        from . import claude

        self._claude = claude
        self._api_key = api_key

    def ask(self, prompt: str) -> str:
        if not self._api_key:
            raise RuntimeError(
                "Claude API key missing — add your own key "
                "(PETER_ANTHROPIC_API_KEY or claude_key.txt)."
            )
        answer = self._claude.ask_claude(prompt, api_key=self._api_key)
        if not answer:
            raise RuntimeError("Claude returned no answer.")
        return answer


#: Every provider Peter can route to, in registry order.
PROVIDER_NAMES = ("local", "gemini", "claude")


def build_provider(name: str, *, api_key: str | None = None,
                   llm=None) -> Provider:
    """Build a provider adapter by name.

    ``local`` needs the on-device LLM object (``llm``); ``gemini``
    and ``claude`` take the user's own API key (None means "no key
    yet" — the adapter then refuses/fails at ask time, it never
    invents a key). Unknown names raise ValueError.
    """
    if name == "local":
        if llm is None:
            raise ValueError("local provider needs an LLM object (llm=...).")
        return LocalProvider(llm)
    if name == "gemini":
        return GeminiProvider(api_key)
    if name == "claude":
        return ClaudeProvider(api_key)
    raise ValueError(
        f"unknown provider {name!r} (local, gemini or claude)")


class ProviderRouter:
    """Primary + secondary provider with retry, breaker and fallback."""

    def __init__(self, primary: Provider, secondary: Provider | None = None,
                 retry: RetryPolicy | None = None,
                 breaker: CircuitBreaker | None = None,
                 sleep: Callable[[float], None] = time.sleep,
                 rate_limits: "RateLimitTracker | None" = None):
        self.primary = primary
        self.secondary = secondary
        self.retry = retry or RetryPolicy()
        self.breaker = breaker or CircuitBreaker()
        self._sleep = sleep
        #: Name of the provider that answered the last call (Phase 2).
        self.last_provider: str | None = None
        #: Per-provider 429 state (Phase 8, 3I.71). When given, a
        #: rate-limit error from a provider is recorded there and a
        #: success clears it; the router never invents a limit.
        self.rate_limits = rate_limits

    def _ask_once(self, provider: Provider, prompt: str) -> str:
        last_error: Exception | None = None
        for attempt in range(1, self.retry.max_retries + 2):
            try:
                answer = provider.ask(prompt)
                if self.rate_limits is not None:
                    self.rate_limits.record_success(provider.name)
                return answer
            except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: providers are pluggable; ANY provider failure must trigger retry/fallback, not crash the turn
                # failure must trigger retry/fallback, not crash the turn.
                last_error = exc
                if self.rate_limits is not None and _is_rate_limit(exc):
                    # Phase 8 (3I.71): a real 429 / rate-limit error
                    # is recorded with the provider's Retry-After
                    # when one is given.
                    self.rate_limits.record_429(
                        provider.name,
                        retry_after=_retry_after_seconds(exc))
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
            except Exception:  # noqa: BLE001 - DELIBERATE broad: providers are pluggable; ANY primary failure records a breaker failure and tries the secondary
                self.breaker.record_failure()
        if self.secondary is not None:
            answer = self._ask_once(self.secondary, prompt)
            self.last_provider = getattr(self.secondary, "name", "secondary")
            return answer
        raise RuntimeError(f"provider {self.primary.name} failed and no secondary")

    def health_status(self) -> dict:
        """Health of both providers (for the dashboard / status command)."""
        status: dict[str, dict[str, Any]] = {
            self.primary.name: {
                "circuit": "open" if self.breaker.is_open else "closed",
                "failures": self.breaker.failures,
            },
            (self.secondary.name if self.secondary else "none"): {
                "circuit": "closed",
                "failures": 0,
            },
        }
        if self.rate_limits is not None:
            # Phase 8 (3I.71): per-provider rate-limit state, from
            # real 429s only — a provider with no recorded 429 has
            # no entry here.
            for provider, row in self.rate_limits.status().items():
                status.setdefault(provider, {}).update(
                    {"rate_limited": True, "rate_limit": row})
        return status


def _is_rate_limit(exc: Exception) -> bool:
    """True when the error is a rate-limit error (HTTP 429 or the
    words 'rate limit' / 'too many requests')."""
    text = str(exc).lower()
    return "429" in text or "rate limit" in text or "too many requests" in text


def _retry_after_seconds(exc: Exception) -> float | None:
    """A Retry-After value carried by the error, if any.

    Providers surface it differently; this reads the common forms:
    an exception attribute (``retry_after`` / ``retry_after_seconds``)
    or ``Retry-After: N`` / ``retry_after=N`` in the message. None
    when nothing is given — the tracker then uses its 60 s default.
    """
    for attr in ("retry_after", "retry_after_seconds"):
        value = getattr(exc, attr, None)
        if isinstance(value, (int, float)) and value >= 0:
            return float(value)
    match = re.search(r"retry[-_ ]after[:=]\s*(\d+(?:\.\d+)?)",
                      str(exc), re.IGNORECASE)
    if match:
        return float(match.group(1))
    return None


class TaskAwareRouter:
    """Per-task provider choice on top of :class:`ProviderRouter`.

    The stored mode ("local-first" / "cloud-first") is a coarse
    default; this router asks the task policy
    (:func:`peter.model_selector.route_for_task`) which provider
    should answer *this* prompt — by task complexity, cost, latency
    and privacy — and then asks through a :class:`ProviderRouter`
    with that provider as primary and the policy's fallback as
    secondary. Retry, circuit breaker and fallback behaviour are
    exactly the router's: a failed primary still falls back to the
    secondary, and :attr:`last_provider` still records who answered.

    ``providers`` maps provider name -> provider object; only the
    providers actually passed in are candidates (so a cloud provider
    the user never configured simply is not in the dict). ``route_fn``
    is injectable for tests and is called as
    ``route_fn(prompt, task=task, candidates=[...])``; the default is
    the real policy with no config, which gates cloud providers off
    (no opt-in / no key passed in) — callers that want cloud routing
    pass a ``route_fn`` bound to the user's config, e.g.::

        lambda prompt, task=None, candidates=None: route_for_task(
            prompt, task=task, config=config, project_root=root,
            candidates=candidates)
    """

    def __init__(self, providers: dict[str, Provider],
                 route_fn=None,
                 retry: RetryPolicy | None = None,
                 breaker: CircuitBreaker | None = None,
                 sleep: Callable[[float], None] = time.sleep,
                 rate_limits: "RateLimitTracker | None" = None):
        if not providers:
            raise ValueError("TaskAwareRouter needs at least one provider.")
        if "local" not in providers:
            raise ValueError(
                "TaskAwareRouter needs a 'local' provider — the offline "
                "fallback must always exist.")
        self.providers = dict(providers)
        self._route_fn = route_fn
        self._retry = retry
        self._breaker = breaker
        self._sleep = sleep
        self._rate_limits = rate_limits
        #: One router per (primary, secondary) pair, reused so the
        #: circuit breaker keeps its state across turns.
        self._routers: dict[tuple[str, str | None], ProviderRouter] = {}
        #: Last routing decision (provider, fallback, reason, scores).
        self.last_decision: dict | None = None
        #: Name of the provider that answered the last call.
        self.last_provider: str | None = None

    def _route(self, prompt: str, task: dict | None = None) -> dict:
        if self._route_fn is not None:
            return self._route_fn(prompt, task=task,
                                  candidates=list(self.providers))
        from .model_selector import route_for_task

        return route_for_task(prompt, task=task,
                              candidates=list(self.providers))

    def ask(self, prompt: str, task: dict | None = None) -> str:
        """Ask the provider the task policy picks for this prompt.

        ``task`` is an optional pre-classified task dict (see
        :func:`peter.model_selector.classify_task`); when given it is
        passed through to the routing function instead of
        re-classifying the prompt text.
        """
        decision = self._route(prompt, task)
        from .security_engine import check_cloud_privacy

        privacy = check_cloud_privacy(prompt)
        if not privacy.allowed:
            decision = dict(decision)
            decision["privacy_forced_local"] = True
            decision["privacy_reasons"] = list(privacy.reasons)
            if "local" in self.providers:
                decision["provider"] = "local"
                decision["fallback"] = None
            else:
                self.last_decision = decision
                self.last_provider = None
                raise RuntimeError(
                    "cloud provider blocked by privacy filter and no local "
                    "provider is available"
                )
        self.last_decision = decision
        primary_name = decision["provider"]
        fallback_name = decision.get("fallback")
        if primary_name not in self.providers:
            raise RuntimeError(
                f"routing picked unavailable provider {primary_name!r}")
        key = (primary_name, fallback_name)
        router = self._routers.get(key)
        if router is None:
            secondary = (self.providers.get(fallback_name)
                         if fallback_name and fallback_name != primary_name
                         else None)
            router = ProviderRouter(
                primary=self.providers[primary_name],
                secondary=secondary,
                retry=self._retry or RetryPolicy(),
                breaker=self._breaker or CircuitBreaker(),
                sleep=self._sleep,
                rate_limits=self._rate_limits,
            )
            self._routers[key] = router
        answer = router.ask(prompt)
        self.last_provider = router.last_provider
        return answer

    def health_status(self) -> dict:
        """Health of every provider this router knows about."""
        status = {}
        for name in self.providers:
            status[name] = {"circuit": "closed", "failures": 0}
        for router in self._routers.values():
            status.update(router.health_status())
        return status
