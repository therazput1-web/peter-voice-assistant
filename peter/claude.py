"""Optional Claude (Anthropic) fallback — off by default, key stays on the device.

Mirrors :mod:`peter.gemini`: Peter answers from its own skills first,
then the free DuckDuckGo web search. Only when both fail — and only
when the user explicitly opted into cloud models AND supplied their
own Anthropic key — does it ask Claude. The API key comes from the
``PETER_ANTHROPIC_API_KEY`` environment variable (``ANTHROPIC_API_KEY``
is also honoured), or a local ``claude_key.txt`` file next to the
project root. That file is gitignored and never pushed, never logged,
and never sent anywhere except to Anthropic's API over HTTPS.

No key in code, no key in any repo file, no live calls in tests
(the HTTP layer is injectable — see ``opener``).

API shape (verified 1 Dec 2026 against Anthropic's documented
Messages API as reported by multiple independent write-ups of the
official docs — NOT live-verified, no live call has been made):

- ``POST https://api.anthropic.com/v1/messages``
- Headers: ``x-api-key: <key>``, ``anthropic-version: 2023-06-01``,
  ``content-type: application/json``.
- Body: ``{"model": ..., "max_tokens": ..., "messages": [{"role":
  "user", "content": <prompt>}]}``.
- Response: ``{"content": [{"type": "text", "text": ...}], ...}`` —
  the answer is the joined ``text`` of every block whose ``type``
  is ``"text"`` (other block types, e.g. ``tool_use``, are ignored).

Model IDs change as Anthropic releases models. ``DEFAULT_MODEL``
(``claude-haiku-4-5``) is the id reported current in September 2026
write-ups — it has NOT been verified live here, so check the model
list in the Anthropic Console and pass ``model=`` explicitly if it
has moved on. The default is Haiku (the fast/cheap tier) because
Peter's cloud answers are short voice replies, not long documents.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import urllib.request

log = logging.getLogger(__name__)

CLAUDE_KEY_FILE = "claude_key.txt"
#: Anthropic API version header. Pins the response format; the date
#: is stable and is not tied to model releases.
ANTHROPIC_VERSION = "2023-06-01"
#: Default model — see the module docstring: reported current
#: Sep 2026, NOT live-verified; override with ``model=`` if needed.
DEFAULT_MODEL = "claude-haiku-4-5"
API_URL = "https://api.anthropic.com/v1/messages"


def load_api_key(project_root: str) -> str | None:
    """API key from the environment or the local key file. None if absent.

    The key value is never logged. ``PETER_ANTHROPIC_API_KEY`` wins;
    the standard ``ANTHROPIC_API_KEY`` is honoured as a fallback so a
    key the user already exports for other tools just works.
    """
    for var in ("PETER_ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY"):
        key = os.environ.get(var, "").strip()
        if key:
            return key
    path = os.path.join(project_root, CLAUDE_KEY_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            key = f.read().strip()
    except OSError:
        return None
    return key or None


def key_source(project_root: str) -> str | None:
    """Where the key came from ("env" / "file") — for status messages."""
    for var in ("PETER_ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY"):
        if os.environ.get(var, "").strip():
            return "env"
    path = os.path.join(project_root, CLAUDE_KEY_FILE)
    if os.path.exists(path):
        return "file"
    return None


def claude_allowed(config=None, project_root: str | None = None) -> bool:
    """True only with explicit cloud opt-in AND the user's own key.

    The opt-in is the SAME gate as Gemini: ``config.claude_enabled``
    when set, otherwise the existing ``config.gemini_enabled`` cloud
    opt-in (``--gemini`` / "gemini on"). No key is ever read, stored,
    or wired by this function — it only checks presence.
    """
    if config is None:
        return False
    opted_in = bool(
        getattr(config, "claude_enabled", False)
        or getattr(config, "gemini_enabled", False)
    )
    if not opted_in:
        return False
    root = project_root or "."
    return load_api_key(root) is not None


def claude_block_reason(config=None, project_root: str | None = None) -> str:
    """Why Claude is off, in words the user can act on."""
    if config is None or not (
        getattr(config, "claude_enabled", False)
        or getattr(config, "gemini_enabled", False)
    ):
        return (
            "Claude is off: it needs your explicit cloud opt-in "
            "('gemini on' or --gemini). Local model only."
        )
    root = project_root or "."
    if load_api_key(root) is None:
        return (
            "Claude is opted in but no API key was found. "
            "Add your own key (PETER_ANTHROPIC_API_KEY or claude_key.txt). "
            "Local model only until then."
        )
    return ""


def ask_claude(
    prompt: str,
    api_key: str,
    model: str = DEFAULT_MODEL,
    timeout: int = 15,
    opener=None,
) -> str | None:
    """Ask Claude one question. Returns the answer text or None.

    ``opener`` is an injectable ``urlopen`` (tests pass a fake, so no
    live call is ever made by the suite). The API key is sent only in
    the ``x-api-key`` header to Anthropic's API endpoint. Returns
    None (never a fake answer) when the key/prompt is missing, the
    request fails, or the response carries no text block.
    """
    if not api_key or not prompt.strip():
        return None
    payload = json.dumps(
        {
            "model": model,
            "max_tokens": 512,
            "messages": [{"role": "user", "content": prompt.strip()}],
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        API_URL,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": ANTHROPIC_VERSION,
        },
    )
    open_url = opener or urllib.request.urlopen
    try:
        with open_url(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (OSError, ValueError, AttributeError, TypeError, http.client.HTTPException):
        log.warning("Claude request failed.")
        return None
    try:
        blocks = data.get("content") or []
        text = "".join(
            block.get("text", "")
            for block in blocks
            if isinstance(block, dict) and block.get("type") == "text"
        ).strip()
        return text or None
    except (AttributeError, TypeError):
        return None
