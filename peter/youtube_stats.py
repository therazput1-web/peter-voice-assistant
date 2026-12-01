"""YouTube channel stats by voice (v3.4.0).

"mere kitne subscriber hain" / "channel stats" — subscriber, view
and video counts for the user's alex-plays channel via the YouTube Data API v3.
The API key is opt-in from the ``PETER_YOUTUBE_API_KEY`` environment
variable or a local-only ``youtube_key.txt`` (gitignored, never in
the repo, never logged). Without a key Peter explains how to add one
— it never guesses the numbers.

The channel ID is the user's public alex-plays channel (UC0000000000000000000000)
— a public identifier, not a secret.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import urllib.request

log = logging.getLogger(__name__)

YOUTUBE_KEY_FILE = "youtube_key.txt"
CHANNEL_ID = "UC0000000000000000000000"  # alex-plays (@alex-plays), public
CHANNELS_URL = (
    "https://www.googleapis.com/youtube/v3/channels"
    "?part=snippet,statistics&id={channel_id}&key={key}"
)


def load_api_key(project_root: str) -> str | None:
    """YouTube Data API key from the environment or the local key file.

    The key value is never logged.
    """
    key = os.environ.get("PETER_YOUTUBE_API_KEY", "").strip()
    if key:
        return key
    path = os.path.join(project_root, YOUTUBE_KEY_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            key = f.read().strip()
    except OSError:
        return None
    return key or None


def _parse_int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_channel_stats(data: dict) -> dict | None:
    """Normalise a YouTube channels.list response.

    Returns {"title", "subscribers", "views", "videos"} (counts are
    None when YouTube hides them) or None when the payload is unusable.
    """
    if not isinstance(data, dict):
        return None
    items = data.get("items") or []
    if not isinstance(items, list) or not items or not isinstance(items[0], dict):
        return None
    item = items[0]
    # The API sometimes returns a string where an object is expected;
    # ``.get`` on that used to raise AttributeError out of the skill.
    statistics = item.get("statistics")
    statistics = statistics if isinstance(statistics, dict) else {}
    snippet = item.get("snippet")
    snippet = snippet if isinstance(snippet, dict) else {}
    return {
        "title": str(snippet.get("title") or ""),
        "subscribers": _parse_int(statistics.get("subscriberCount")),
        "views": _parse_int(statistics.get("viewCount")),
        "videos": _parse_int(statistics.get("videoCount")),
    }


def fetch_channel_stats(channel_id: str, api_key: str, opener=None) -> dict | None:
    """Channel statistics from the YouTube Data API. None on failure."""
    if not channel_id or not api_key:
        return None
    url = CHANNELS_URL.format(channel_id=channel_id, key=api_key)
    open_url = opener or urllib.request.urlopen
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Peter/3.4"})
        with open_url(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (OSError, ValueError, AttributeError, TypeError, http.client.HTTPException):
        log.warning("YouTube API request failed.")
        return None
    return parse_channel_stats(data)
