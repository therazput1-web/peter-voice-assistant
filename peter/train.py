"""Train / PNR status by voice (v3.4.0).

"meri train kahan hai" / "pnr status" / "train 14006 kahan hai" reads
the live status of the user's train.

Honest position on the data source: I tested the free no-key sources
from this machine on 30 Nov 2026 — etrain.info (404 on both URL
patterns), confirmtkt's public API (404), railwayapi without a key
(unreachable), ixigo (403). None of them works reliably without a key.
So Peter uses a key-based provider by default (RailwayAPI v2 shape,
the common free-tier provider): the key lives in a local-only
``train_key.txt`` (or the ``PETER_TRAIN_API_KEY`` environment
variable), never in the repo, never logged. Without a key Peter says
so plainly and tells the user how to add one — it never invents a status.

"meri train" reads a saved PNR / train number from a local-only
``my_train.json`` (gitignored); ``my_train.example.json`` ships with
an obvious placeholder PNR (1234567890) — never the user's real PNR.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import re
import urllib.request

log = logging.getLogger(__name__)

TRAIN_KEY_FILE = "train_key.txt"
MY_TRAIN_FILE = "my_train.json"

PNR_RE = re.compile(r"\b(\d{10})\b")
TRAIN_NO_RE = re.compile(r"\b(\d{5})\b")

# RailwayAPI v2 (free tier) endpoints. The key is appended by the caller.
PNR_URL = "https://api.railwayapi.com/v2/pnr-status/pnr/{pnr}/apikey/{key}/"
LIVE_URL = "https://api.railwayapi.com/v2/live/train/{train}/date/{date}/apikey/{key}/"


def load_train_key(project_root: str) -> str | None:
    """Train API key from the environment or the local key file.

    The key value is never logged.
    """
    key = os.environ.get("PETER_TRAIN_API_KEY", "").strip()
    if key:
        return key
    path = os.path.join(project_root, TRAIN_KEY_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            key = f.read().strip()
    except OSError:
        return None
    return key or None


def load_my_train(project_root: str) -> dict:
    """Saved train ({"pnr": ..., "train_no": ...}) or {} when unset."""
    path = os.path.join(project_root, MY_TRAIN_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    out = {}
    pnr = str(data.get("pnr") or "").strip()
    if PNR_RE.fullmatch(pnr):
        out["pnr"] = pnr
    train_no = str(data.get("train_no") or "").strip()
    if TRAIN_NO_RE.fullmatch(train_no):
        out["train_no"] = train_no
    return out


def save_my_train(project_root: str, pnr: str | None = None,
                  train_no: str | None = None) -> dict:
    """Save the PNR / train number. Returns the saved dict."""
    current = load_my_train(project_root)
    if pnr and PNR_RE.fullmatch(pnr):
        current["pnr"] = pnr
    if train_no and TRAIN_NO_RE.fullmatch(train_no):
        current["train_no"] = train_no
    path = os.path.join(project_root, MY_TRAIN_FILE)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(current, f, indent=2)
    return current


def _as_dict(value) -> dict:
    """``value`` when it is a dict, else {} — API payloads sometimes
    carry a string where an object is expected, and ``.get`` on that
    string used to raise AttributeError out of the skill."""
    return value if isinstance(value, dict) else {}


def parse_pnr_status(data: dict) -> dict | None:
    """Normalise a RailwayAPI v2 PNR response.

    Returns {"pnr", "train_name", "train_no", "from", "to", "doj",
    "chart_prepared", "passengers": [{"booking", "current"}]} or None
    when the payload is not a usable PNR answer.
    """
    if not isinstance(data, dict):
        return None
    if data.get("response_code") not in (200, "200", None):
        # RailwayAPI uses response_code 200 for success; some payloads
        # omit it entirely. Anything else (404, 210, 220...) is an
        # error, not a status.
        if data.get("response_code") is not None:
            return None
    pnr = str(data.get("pnr") or "")
    if not PNR_RE.fullmatch(pnr):
        return None
    train = _as_dict(data.get("train"))
    from_station = _as_dict(data.get("from_station"))
    to_station = _as_dict(data.get("to_station"))
    passengers = []
    for entry in data.get("passengers") or []:
        if not isinstance(entry, dict):
            continue
        passengers.append(
            {
                "booking": str(entry.get("booking_status") or ""),
                "current": str(entry.get("current_status") or ""),
            }
        )
    return {
        "pnr": pnr,
        "train_name": str(train.get("name") or ""),
        "train_no": str(train.get("number") or ""),
        "from": str(from_station.get("name") or from_station.get("code") or ""),
        "to": str(to_station.get("name") or to_station.get("code") or ""),
        "doj": str(data.get("doj") or ""),
        "chart_prepared": bool(data.get("chart_prepared", False)),
        "passengers": passengers,
    }


def parse_live_status(data: dict) -> dict | None:
    """Normalise a RailwayAPI v2 live-running-status response.

    Returns {"train_name", "train_no", "position", "current_station"}
    or None when the payload is not usable.
    """
    if not isinstance(data, dict):
        return None
    if data.get("response_code") not in (200, "200", None):
        if data.get("response_code") is not None:
            return None
    train = _as_dict(data.get("train"))
    train_no = str(train.get("number") or data.get("train_number") or "")
    if not train_no:
        return None
    position = str(data.get("position") or "")
    current = _as_dict(data.get("current_station"))
    return {
        "train_name": str(train.get("name") or ""),
        "train_no": train_no,
        "position": position,
        "current_station": str(current.get("name") or current.get("code") or ""),
    }


def _fetch_json(url: str, opener=None) -> dict | None:
    open_url = opener or urllib.request.urlopen
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Peter/3.4"})
        with open_url(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (OSError, ValueError, AttributeError, TypeError, http.client.HTTPException):
        log.warning("Train API request failed.")
        return None


def fetch_pnr_status(pnr: str, api_key: str, opener=None) -> dict | None:
    """PNR status from the provider. None on any failure."""
    if not pnr or not api_key:
        return None
    url = PNR_URL.format(pnr=pnr, key=api_key)
    return parse_pnr_status(_fetch_json(url, opener) or {})


def fetch_live_status(train_no: str, date_str: str, api_key: str,
                      opener=None) -> dict | None:
    """Live running status for a train number on a date (DD-MM-YYYY)."""
    if not train_no or not api_key:
        return None
    url = LIVE_URL.format(train=train_no, date=date_str, key=api_key)
    return parse_live_status(_fetch_json(url, opener) or {})


def pnr_reply_lines(status: dict) -> list[str]:
    """Short spoken lines for a parsed PNR status."""
    lines = []
    if status.get("train_name") or status.get("train_no"):
        lines.append(
            f"{status.get('train_name', '')} {status.get('train_no', '')}".strip()
        )
    route = " to ".join(p for p in (status.get("from"), status.get("to")) if p)
    if route:
        lines.append(route)
    if status.get("doj"):
        lines.append(f"date {status['doj']}")
    for i, passenger in enumerate(status.get("passengers") or [], start=1):
        current = passenger.get("current") or passenger.get("booking") or "unknown"
        lines.append(f"passenger {i}: {current}")
    if status.get("chart_prepared"):
        lines.append("chart is prepared")
    return lines
