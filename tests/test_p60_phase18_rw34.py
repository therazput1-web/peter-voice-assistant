"""PETER 6.0 Phase 18 (rw34) — regression tests for the speed-test fallback.

DRAFT — lives in ~/workspace/peter-phase60-18/rw34/ until the parent
confirms the Phase 17 push landed; copy to tests/test_p60_phase18_rw34.py
and apply rw34-speed-fallback.patch (next to this file) to run it for real.
The tests FAIL on unpatched code (no _SPEED_TEST_URLS; a Cloudflare 403
ends in the speed_fail reply) and PASS with the patch.

What they pin:
  1. Cloudflare 403 -> the OVH fallback serves bytes -> speed reported.
  2. Cloudflare OK -> the fallback is never called (urlopen called once).
  3. Both sources fail -> the graceful speed_fail reply, no crash.
  4. Source order: Cloudflare first (preserves behaviour where it
     works), OVH second.

Conventions follow tests/test_p60_phase17_rw14.py (same _Ctx shape).
No model, microphone, speaker or internet needed: urlopen and the ping
probe are both stubbed. Run:
  python -m pytest tests/test_p60_phase18_rw34.py -q
"""

import re
import urllib.error
import urllib.request

from peter import skills
from peter.config import Config
from peter.conversation import ConversationContext
from peter.strings import get


class _Ctx:
    """Minimal handler context (mirrors tests/test_p60_phase17_rw14.py::_Ctx)."""

    lang = "en"

    def __init__(self):
        self.project_root = "."
        self.config = Config.load(None)
        self.said = []
        self.context = ConversationContext()

    def t(self, key, **kwargs):
        return get(key, self.lang, **kwargs)

    def say(self, text):
        self.said.append(text)


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self._payload


def _speed_reply(ctx):
    spoken = " ".join(ctx.said)
    assert "download speed" in spoken.lower()
    assert re.search(r"about \d+\.\d\d Mbps", spoken)
    return spoken


def test_speed_falls_back_when_cloudflare_403s(monkeypatch):
    calls = []

    def _fake_urlopen(req, *args, **kwargs):
        url = getattr(req, "full_url", "")
        calls.append(url)
        if "speed.cloudflare.com" in url:
            raise urllib.error.HTTPError(url, 403, "Forbidden", hdrs=None, fp=None)
        if "proof.ovh.net" in url:
            return _FakeResponse(b"x" * 1_048_576)
        raise AssertionError(f"unexpected urlopen call: {url!r}")

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)
    monkeypatch.setattr(skills, "_measure_ping", lambda: 12.3)
    ctx = _Ctx()
    skills.speed_test(ctx, "check my internet speed")
    spoken = _speed_reply(ctx)
    assert "Ping is 12.3 milliseconds" in spoken
    assert len(calls) == 2
    assert "speed.cloudflare.com" in calls[0]
    assert "proof.ovh.net" in calls[1]


def test_speed_uses_cloudflare_when_it_answers(monkeypatch):
    calls = []

    def _fake_urlopen(req, *args, **kwargs):
        url = getattr(req, "full_url", "")
        calls.append(url)
        return _FakeResponse(b"x" * 1_000_000)

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)
    monkeypatch.setattr(skills, "_measure_ping", lambda: None)
    ctx = _Ctx()
    skills.speed_test(ctx, "check my internet speed")
    _speed_reply(ctx)
    assert len(calls) == 1
    assert "speed.cloudflare.com" in calls[0]


def test_speed_fails_gracefully_when_all_sources_fail(monkeypatch):
    def _fake_urlopen(req, *args, **kwargs):
        raise OSError("network down")

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)
    ctx = _Ctx()
    skills.speed_test(ctx, "check my internet speed")
    spoken = " ".join(ctx.said)
    assert "could not measure" in spoken.lower()


def test_speed_fallback_source_order():
    assert skills._SPEED_TEST_URLS[0] == "https://speed.cloudflare.com/__down?bytes=1000000"
    assert skills._SPEED_TEST_URLS[1] == "https://proof.ovh.net/files/1Mb.dat"
