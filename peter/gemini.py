"""Optional Gemini AI fallback — off by default, key stays on the device.

Peter answers from its own skills first, then the free DuckDuckGo web
search. Only when both fail — and only when the user explicitly turned
Gemini on (``--gemini`` flag or "gemini on") — does it ask Google's
Gemini model. The API key comes from the ``PETER_GEMINI_API_KEY``
environment variable or a local ``gemini_key.txt`` file next to the
project root. That file is gitignored and never pushed, never logged,
and never sent anywhere except to Google's API over HTTPS.

No screen-vision, no key in code, no key in any repo file.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import urllib.request

log = logging.getLogger(__name__)

GEMINI_KEY_FILE = "gemini_key.txt"
DEFAULT_MODEL = "gemini-2.0-flash"
API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def load_api_key(project_root: str) -> str | None:
    """API key from the environment or the local key file. None if absent.

    The key value is never logged.
    """
    key = os.environ.get("PETER_GEMINI_API_KEY", "").strip()
    if key:
        return key
    path = os.path.join(project_root, GEMINI_KEY_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            key = f.read().strip()
    except OSError:
        return None
    return key or None


def key_source(project_root: str) -> str | None:
    """Where the key came from ("env" / "file") — for status messages."""
    if os.environ.get("PETER_GEMINI_API_KEY", "").strip():
        return "env"
    path = os.path.join(project_root, GEMINI_KEY_FILE)
    if os.path.exists(path):
        return "file"
    return None


def ask_gemini(
    prompt: str,
    api_key: str,
    model: str = DEFAULT_MODEL,
    timeout: int = 15,
    opener=None,
) -> str | None:
    """Ask Gemini one question. Returns the answer text or None.

    ``opener`` is an injectable ``urlopen`` (tests pass a fake). The API
    key is sent only as a query parameter to Google's API endpoint.
    """
    if not api_key or not prompt.strip():
        return None
    url = API_URL.format(model=model) + "?key=" + api_key
    payload = json.dumps(
        {"contents": [{"parts": [{"text": prompt.strip()}]}]}
    ).encode("utf-8")
    req = urllib.request.Request(
        url, data=payload, headers={"Content-Type": "application/json"}
    )
    open_url = opener or urllib.request.urlopen
    try:
        with open_url(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (OSError, ValueError, AttributeError, TypeError, http.client.HTTPException):
        log.warning("Gemini request failed.")
        return None
    try:
        candidates = data.get("candidates") or []
        parts = candidates[0]["content"]["parts"]
        text = "".join(
            part.get("text", "")
            for part in parts
            if isinstance(part, dict)
        ).strip()
        return text or None
    except (AttributeError, IndexError, KeyError, TypeError):
        return None
