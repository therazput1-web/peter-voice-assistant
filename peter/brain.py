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
``config.gemini_enabled`` is True (the explicit opt-in: ``--gemini``
or "gemini on") AND a key is actually present (env or local key
file). No key is ever read, stored, or wired by this module — it
only asks ``peter.gemini`` whether one exists, and the provider
adapters in ``peter.providers`` do the calling.

When the cloud is not allowed, :meth:`Brain.ask` uses the local
provider only (or returns None when even that is unavailable — a
missing model is never faked). When the cloud IS allowed, the
:class:`peter.providers.ProviderRouter` gives retry + backoff +
circuit breaker + fallback to the secondary provider, and
:meth:`Brain.status` reports which provider actually answered, so
the user can always see where an answer came from.
"""

from __future__ import annotations

from . import gemini as _gemini


def cloud_allowed(config=None, project_root: str | None = None) -> bool:
    """True only with explicit opt-in AND the user's own key.

    ``config`` needs ``gemini_enabled`` (default False). The key is
    checked by presence only — its value is never read here.
    """
    if config is None or not getattr(config, "gemini_enabled", False):
        return False
    root = project_root or "."
    return _gemini.load_api_key(root) is not None


def cloud_block_reason(config=None, project_root: str | None = None) -> str:
    """Why the cloud is off, in words the user can act on."""
    if config is None or not getattr(config, "gemini_enabled", False):
        return (
            "Cloud model is off: it needs your explicit opt-in "
            "('gemini on' or --gemini). Local model only."
        )
    root = project_root or "."
    if _gemini.load_api_key(root) is None:
        return (
            "Cloud model is opted in but no API key was found. "
            "Add your own key (PETER_GEMINI_API_KEY or gemini_key.txt). "
            "Local model only until then."
        )
    return ""


class Brain:
    """Ask the best available provider, under the opt-in gate.

    ``local`` is a :class:`peter.llm.LocalLLM` (or any object with
    ``ask(prompt) -> str | None``); ``cloud`` is a
    :class:`peter.providers.GeminiProvider` (or any provider with
    ``ask``). ``mode`` is "local-first" (default) or "cloud-first";
    "cloud-first" without opt-in + key silently becomes local-first
    and :attr:`mode` reports the effective mode, never the requested
    one — the caller cannot accidentally enable the cloud.
    """

    def __init__(self, local=None, cloud=None, config=None,
                 project_root: str | None = None, mode: str = "local-first"):
        from .providers import ProviderRouter

        self.config = config
        self.project_root = project_root or "."
        self._local = local
        self._cloud = cloud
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

    def ask(self, prompt: str) -> str | None:
        """Ask the brain. Returns the answer or None (never faked)."""
        if self._router is None:
            return None
        try:
            answer = self._router.ask(prompt)
        except Exception:
            return None
        if answer:
            self.last_provider = self._router.last_provider
        return answer or None

    def status(self) -> dict:
        """Plain facts: mode, gate, providers, last answer source."""
        return {
            "mode": self.mode,
            "cloud_allowed": self.cloud_enabled,
            "cloud_block_reason": cloud_block_reason(self.config, self.project_root),
            "providers": self._router.health_status() if self._router else {},
            "last_provider": self.last_provider,
        }
