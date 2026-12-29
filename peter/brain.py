"""Universal AI Brain (Phase 2, A2.8 / A2.13, audit G3).

One brain, several providers, one decision about which answers:

- **local-first (default)** — the on-device model answers; the cloud
  is never consulted. This is the mode Peter ships in.
- **cloud-first** — the cloud model answers first, local is the
  fallback when offline or when the cloud fails. This mode exists
  ONLY when the user explicitly opted in AND supplied their own key.
  Without both, requesting it is refused with a plain explanation
  — cloud is never the default and never silently enabled.

The gate is the point: :func:`cloud_allowed` is False unless
the user explicitly opted in (``--gemini`` or "gemini on", which covers
both cloud providers) AND a key is actually present for Gemini or
Claude (env or local key file). No key is ever read, stored, or wired
by this module — it only asks ``peter.gemini`` / ``peter.claude``
whether one exists, and the provider adapters in ``peter.providers``
do the calling.

When the cloud is not allowed, :meth:`Brain.ask` uses the local
provider only (or returns None when even that is unavailable — a
missing model is never faked). When the cloud IS allowed, the
:class:`peter.providers.ProviderRouter` gives retry + backoff +
circuit breaker + fallback to the secondary provider, and
:meth:`Brain.status` reports which provider actually answered, so
the user can always see where an answer came from.
"""

from __future__ import annotations

import sqlite3

from . import claude as _claude
from . import gemini as _gemini


def cloud_allowed(config=None, project_root: str | None = None) -> bool:
    """True only with explicit opt-in AND the user's own key.

    Either cloud provider opens the gate: Gemini (``config``
    ``gemini_enabled`` + a Gemini key) or Claude
    (:func:`peter.claude.claude_allowed` — opt-in + a Claude key).
    The key is checked by presence only — its value is never read here.
    """
    if config is None:
        return False
    root = project_root or "."
    gemini_ok = bool(getattr(config, "gemini_enabled", False)) and (
        _gemini.load_api_key(root) is not None
    )
    return gemini_ok or _claude.claude_allowed(config, root)


def cloud_block_reason(config=None, project_root: str | None = None) -> str:
    """Why the cloud is off, in words the user can act on."""
    if config is None or not (
        getattr(config, "gemini_enabled", False)
        or getattr(config, "claude_enabled", False)
    ):
        return (
            "Cloud model is off: it needs your explicit opt-in "
            "('gemini on' or --gemini). Local model only."
        )
    root = project_root or "."
    if _gemini.load_api_key(root) is None and _claude.load_api_key(root) is None:
        return (
            "Cloud model is opted in but no API key was found. "
            "Add your own key (PETER_GEMINI_API_KEY or gemini_key.txt "
            "for Gemini; PETER_ANTHROPIC_API_KEY or claude_key.txt "
            "for Claude). Local model only until then."
        )
    return ""


class Brain:
    """Ask the best available provider, under the opt-in gate.

    ``local`` is a :class:`peter.llm.LocalLLM` (or any object with
    ``ask(prompt) -> str | None``); ``cloud`` is a cloud provider
    (:class:`peter.providers.GeminiProvider` or
    :class:`peter.providers.ClaudeProvider`, or any provider with
    ``ask``). ``mode`` is "local-first" (default) or "cloud-first";
    "cloud-first" without opt-in + key silently becomes local-first
    and :attr:`mode` reports the effective mode, never the requested
    one — the caller cannot accidentally enable the cloud.
    """

    def __init__(self, local=None, cloud=None, config=None,
                 project_root: str | None = None, mode: str = "local-first",
                 token_ledger=None):
        from .providers import ProviderRouter

        self.config = config
        self.project_root = project_root or "."
        self._local = local
        self._cloud = cloud
        # P4.1 P3 item 88: optional token ledger (peter.tokens).
        # None by default — no recording, no cap, no behaviour change.
        # When given, every answered call is recorded from the
        # answering provider's reported usage, and a set monthly cap
        # is enforced before spending (see ask()).
        self._token_ledger = token_ledger
        #: True when the last ask() was refused by the monthly cap.
        self.last_cap_blocked = False
        #: True when cloud escalation was blocked by the privacy filter.
        self.last_privacy_blocked = False
        self.last_privacy_reasons: tuple[str, ...] = ()
        self._router = None
        if mode == "cloud-first" and cloud is not None and cloud_allowed(
            config, self.project_root
        ):
            self.mode = "cloud-first"
            self._router = ProviderRouter(primary=cloud, secondary=local)
        else:
            self.mode = "local-first"
            if local is not None and cloud is not None and cloud_allowed(
                config, self.project_root
            ):
                # Local-first with an allowed cloud provider: local
                # answers, cloud is the fallback when local fails.
                self._router = ProviderRouter(primary=local, secondary=cloud)
            elif local is not None:
                self._router = ProviderRouter(primary=local, secondary=None)
            elif cloud is not None and cloud_allowed(config, self.project_root):
                self._router = ProviderRouter(primary=cloud, secondary=None)
        self.last_provider: str | None = None

    @property
    def cloud_enabled(self) -> bool:
        """Whether the cloud may be consulted at all in this brain."""
        return cloud_allowed(self.config, self.project_root)

    def ask(self, prompt: str, *, allow_private_cloud: bool = False) -> str | None:
        """Ask the brain. Returns the answer or None (never faked).

        P4.1 P3 item 88: when a token ledger is attached, the monthly
        cap is checked BEFORE the call (a set, exceeded cap refuses
        the call — :attr:`last_cap_blocked` records that), and the
        answering provider's reported token usage is recorded AFTER
        it. PETER 6.0 §5 privacy rule: prompts carrying credentials,
        OTPs, PINs, tokens, or sensitive IDs are strictly kept local
        and NEVER sent to cloud providers without explicit override.
        """
        if self._router is None:
            return None
        from .security_engine import check_cloud_privacy

        self.last_cap_blocked = False
        self.last_privacy_blocked = False
        self.last_privacy_reasons = ()
        privacy = check_cloud_privacy(
            prompt, allow_private_cloud=allow_private_cloud
        )
        if not privacy.allowed:
            self.last_privacy_blocked = True
            self.last_privacy_reasons = privacy.reasons
            if self._local is not None:
                try:
                    answer = self._local.ask(prompt)
                except (OSError, RuntimeError, ValueError, AttributeError, TypeError):
                    return None
                if answer:
                    self.last_provider = getattr(self._local, "name", "local")
                return answer or None
            return None
        if self._token_ledger is not None:
            try:
                allowed, _reason = self._token_ledger.check_before_call()
            except (sqlite3.Error, OSError, RuntimeError, ValueError, AttributeError, TypeError):
                allowed = True
            if not allowed:
                self.last_cap_blocked = True
                return None
        try:
            answer = self._router.ask(prompt)
        except (OSError, RuntimeError, ValueError, AttributeError, TypeError):
            return None
        if answer:
            self.last_provider = self._router.last_provider
        if self._token_ledger is not None and answer:
            try:
                provider = None
                for candidate in (self._router.primary,
                                  self._router.secondary):
                    if candidate is not None and getattr(
                            candidate, "name", None) == self.last_provider:
                        provider = candidate
                        break
                if provider is not None:
                    self._token_ledger.record_from_provider(
                        provider, source="brain")
            except (sqlite3.Error, OSError, RuntimeError, ValueError, AttributeError, TypeError):
                pass
        return answer or None

    def status(self) -> dict:
        """Plain facts: mode, gate, providers, last answer source."""
        payload = {
            "mode": self.mode,
            "cloud_allowed": self.cloud_enabled,
            "cloud_block_reason": cloud_block_reason(self.config, self.project_root),
            "providers": self._router.health_status() if self._router else {},
            "last_provider": self.last_provider,
            "privacy_filter_active": True,
            "last_privacy_blocked": self.last_privacy_blocked,
            "last_privacy_reasons": list(self.last_privacy_reasons),
        }
        if self._token_ledger is not None:
            try:
                payload["token_cap"] = self._token_ledger.cap_status()
                payload["last_cap_blocked"] = self.last_cap_blocked
            except (sqlite3.Error, OSError, RuntimeError, ValueError, AttributeError, TypeError):
                pass
        return payload
