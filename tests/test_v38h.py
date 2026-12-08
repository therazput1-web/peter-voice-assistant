"""v3.8.0 durability audit (worker J): every external call fails gracefully.

Run: ``python -m pytest tests/test_v38h.py -q``

No microphone, speaker or internet is needed: every HTTP/network
failure here is mocked. Each test names the failure path it pins down.
"""

import json
import sys
import threading
import time
import types
import urllib.error
import urllib.request

import pytest

from peter import skills
from peter.assistant import Assistant
from peter.config import Config
from peter.features import (
    format_currency,
    parse_currency_command,
    parse_duckduckgo_response,
)
from peter.gemini import ask_gemini
from peter.gmail import GmailClient
from peter.strings import get as tr
from peter.telegram_bot import TelegramBridge
from peter.train import parse_live_status, parse_pnr_status
from peter.utils import safe_calculate
from peter.youtube_stats import parse_channel_stats


# --------------------------------------------------------------------------
# fakes
# --------------------------------------------------------------------------

class _Ctx:
    """Minimal handler context (say/ask/t/lang/project_root/config)."""

    lang = "en"

    def __init__(self, project_root=".", answers=None, web_answer=False):
        self.project_root = project_root
        self.config = Config.load(None)
        self.said = []
        self.asked = []
        self.answers = list(answers or [])
        self.web_answer = web_answer
        self.nudges_enabled = True
        self.battery_saver = False
        self.wake_word = False
        self._last_fired = None
        self._last_ocr_text = None
        self._quiz = None

    def t(self, key, **kwargs):
        return tr(key, self.lang, **kwargs)

    def say(self, text):
        self.said.append(text)

    def ask(self, question):
        self.asked.append(question)
        return self.answers.pop(0) if self.answers else ""

    def _ask_web(self, query):
        return self.web_answer


class _FakeResponse:
    """A urllib response stand-in returning fixed bytes."""

    def __init__(self, payload: bytes):
        self._payload = payload

    def read(self):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _urlopen_json(payload, monkeypatch):
    """Replace urllib.request.urlopen with a fake serving ``payload``."""

    def _fake(request, timeout=None):
        if isinstance(payload, Exception):
            raise payload
        return _FakeResponse(json.dumps(payload).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", _fake)


class _FakeIMAP:
    """IMAP stand-in: 3 unread, message 2 fails to fetch."""

    def __init__(self, *args, **kwargs):
        self.logged_in = False

    def login(self, address, password):
        self.logged_in = True

    def select(self, box):
        return "OK", [b"3"]

    def search(self, charset, criterion):
        return "OK", [b"1 2 3"]

    def fetch(self, message_id, parts):
        if message_id == b"2":
            raise ConnectionError("fetch blew up")
        raw = (
            b"From: Prof <prof@example.com>\r\n"
            b"Subject: Assignment due\r\n"
            b"Date: Mon, 30 Nov 2026 09:00:00 +0530\r\n\r\n"
        )
        return "OK", [(b"1 (BODY[HEADER] {120}", raw)]

    def close(self):
        pass

    def logout(self):
        pass


# --------------------------------------------------------------------------
# A. calculator: a bad sum must never kill the main loop
# --------------------------------------------------------------------------

def test_safe_calculate_division_by_zero_is_value_error() -> None:
    with pytest.raises(ValueError):
        safe_calculate("1/0")


def test_safe_calculate_modulo_by_zero_is_value_error() -> None:
    with pytest.raises(ValueError):
        safe_calculate("5 % 0")


def test_safe_calculate_rejects_power_operator() -> None:
    # "9**9**9" would try to build a ~370M-digit number and hang.
    with pytest.raises(ValueError):
        safe_calculate("9**9**9")


def test_safe_calculate_rejects_overlong_expression() -> None:
    with pytest.raises(ValueError):
        safe_calculate("1+" * 60 + "1")


def test_safe_calculate_overflow_is_value_error(monkeypatch) -> None:
    # The length cap makes a real float overflow unreachable in
    # practice; pin the normalisation branch directly instead.
    # (PETER 6.0 Phase 4: safe_calculate no longer uses eval — the
    # AST evaluator is patched here instead of builtins.eval.)
    def _boom(*args, **kwargs):
        raise OverflowError("int too large to convert to float")

    monkeypatch.setattr("peter.core._eval_arithmetic", _boom)
    with pytest.raises(ValueError):
        safe_calculate("10 / 3")


def test_safe_calculate_still_works() -> None:
    assert safe_calculate("45 * 12") == 540
    assert safe_calculate("(10 + 5) / 3") == 5.0
    assert safe_calculate("100 - 37") == 63


def test_assistant_survives_calculate_division_by_zero(tmp_path) -> None:
    assistant = Assistant(Config.load(None), project_root=str(tmp_path), text_mode=True)
    said = []
    assistant.say = said.append
    assistant.handle("calculate 1/0")  # used to raise ZeroDivisionError out of run()
    assert said and "could not calculate" in said[-1].lower()


def test_assistant_survives_calculate_power_bomb(tmp_path) -> None:
    assistant = Assistant(Config.load(None), project_root=str(tmp_path), text_mode=True)
    said = []
    assistant.say = said.append
    started = time.monotonic()
    assistant.handle("calculate 9**9**9")
    assert time.monotonic() - started < 5  # must not hang building the number
    assert said and "could not calculate" in said[-1].lower()


# --------------------------------------------------------------------------
# B/C. currency: bad amounts and bad payloads say so plainly
# --------------------------------------------------------------------------

def test_parse_currency_command_rejects_bad_amount() -> None:
    # "1.2.3" matches [\d.]+ but float() used to raise out of convert().
    assert parse_currency_command("convert 1.2.3 usd to inr") is None
    assert parse_currency_command("convert 100 usd to inr") == (100.0, "USD", "INR")


def test_format_currency_rejects_non_dict_rates() -> None:
    assert format_currency(100, "USD", "INR", "not-a-dict") is None
    assert format_currency(100, "USD", "INR", ["INR"]) is None
    assert format_currency(100, "USD", "INR", {"result": "error"}) is None


def test_format_currency_accepts_string_rate() -> None:
    assert format_currency(100, "USD", "INR", {"INR": "83.5"}) is not None


def test_convert_error_payload_says_no_rate(tmp_path, monkeypatch) -> None:
    ctx = _Ctx(project_root=str(tmp_path))
    _urlopen_json({"result": "error", "error-type": "invalid-key"}, monkeypatch)
    skills.convert(ctx, "convert 100 usd to inr")
    assert ctx.said == [tr("convert_no_rate", "en", dst="INR")]


def test_convert_list_payload_says_no_rate(tmp_path, monkeypatch) -> None:
    ctx = _Ctx(project_root=str(tmp_path))
    _urlopen_json([1, 2, 3], monkeypatch)
    skills.convert(ctx, "convert 100 usd to inr")
    assert ctx.said == [tr("convert_no_rate", "en", dst="INR")]


def test_convert_network_failure_says_unreachable(tmp_path, monkeypatch) -> None:
    ctx = _Ctx(project_root=str(tmp_path))
    _urlopen_json(urllib.error.URLError("no network"), monkeypatch)
    skills.convert(ctx, "convert 100 usd to inr")
    assert ctx.said == [tr("convert_unreachable", "en")]


def test_convert_happy_path_still_works(tmp_path, monkeypatch) -> None:
    ctx = _Ctx(project_root=str(tmp_path))
    _urlopen_json({"rates": {"INR": 83.5}}, monkeypatch)
    skills.convert(ctx, "convert 100 usd to inr")
    assert "8,350.00" in ctx.said[0]


def test_convert_unknown_units_keep_cannot_message(tmp_path, monkeypatch) -> None:
    # "km to parsecs" is not a currency pair either: the old
    # "cannot convert" reply must survive the fall-through.
    ctx = _Ctx(project_root=str(tmp_path))
    skills.convert(ctx, "convert 5 km to parsecs")
    assert ctx.said == [tr("convert_cannot", "en", src="km", dst="parsecs")]


def test_convert_units_still_work(tmp_path, monkeypatch) -> None:
    ctx = _Ctx(project_root=str(tmp_path))
    skills.convert(ctx, "convert 5 km to miles")
    assert "3.11" in ctx.said[0] and "miles" in ctx.said[0]


# --------------------------------------------------------------------------
# D. Gemini: malformed replies return None instead of raising
# --------------------------------------------------------------------------

def _gemini_opener(payload):
    def _open(request, timeout=None):
        return _FakeResponse(json.dumps(payload).encode("utf-8"))

    return _open


def test_ask_gemini_malformed_parts_returns_none() -> None:
    payload = {"candidates": [{"content": {"parts": ["not-a-dict"]}}]}
    assert ask_gemini("hi", "key", opener=_gemini_opener(payload)) is None


def test_ask_gemini_list_payload_returns_none() -> None:
    assert ask_gemini("hi", "key", opener=_gemini_opener([1, 2])) is None


def test_ask_gemini_missing_candidates_returns_none() -> None:
    assert ask_gemini("hi", "key", opener=_gemini_opener({"error": "bad key"})) is None


def test_ask_gemini_good_payload_still_works() -> None:
    payload = {"candidates": [{"content": {"parts": [{"text": "hello"}]}}]}
    assert ask_gemini("hi", "key", opener=_gemini_opener(payload)) == "hello"


# --------------------------------------------------------------------------
# E/F. train + YouTube parsers: string-where-object must not raise
# --------------------------------------------------------------------------

def test_parse_pnr_status_string_subobjects() -> None:
    status = parse_pnr_status({"pnr": "1234567890", "train": "Rajdhani"})
    assert status is not None and status["pnr"] == "1234567890"


def test_parse_live_status_string_train() -> None:
    status = parse_live_status({"train": "X", "train_number": "14006"})
    assert status is not None and status["train_no"] == "14006"


def test_parse_channel_stats_string_statistics() -> None:
    stats = parse_channel_stats(
        {"items": [{"statistics": "oops", "snippet": {"title": "alex-plays"}}]}
    )
    assert stats is not None and stats["title"] == "alex-plays"
    assert stats["subscribers"] is None


def test_parse_channel_stats_non_list_items() -> None:
    assert parse_channel_stats({"items": "oops"}) is None
    assert parse_channel_stats(["not-a-dict"]) is None


# --------------------------------------------------------------------------
# J. DuckDuckGo parser: malformed nested topics must not raise
# --------------------------------------------------------------------------

def test_parse_duckduckgo_malformed_nested_topics() -> None:
    assert parse_duckduckgo_response(
        {"RelatedTopics": [{"Topics": "abc"}]}
    ) is None
    assert parse_duckduckgo_response(
        {"RelatedTopics": [{"Topics": [{"Text": 123}]}]}
    ) is None
    assert parse_duckduckgo_response({"Results": "abc"}) is None


def test_parse_duckduckgo_good_nested_topics_still_work() -> None:
    data = {"RelatedTopics": [{"Topics": [{"Text": "Paris is the capital."}]}]}
    assert parse_duckduckgo_response(data) == "Paris is the capital."


# --------------------------------------------------------------------------
# G. Gmail: IMAP gets a timeout; one bad message does not lose the list
# --------------------------------------------------------------------------

def test_gmail_connect_passes_timeout_to_real_imap(monkeypatch):
    import imaplib

    seen = {}

    class _RecordingIMAP:
        def __init__(self, host, port, timeout=None):
            seen.update(host=host, port=port, timeout=timeout)

        def login(self, address, password):
            pass

        def select(self, box):
            return "OK", [b""]

    monkeypatch.setattr(imaplib, "IMAP4_SSL", _RecordingIMAP)
    client = GmailClient("g@example.com", "secret")  # default factory
    assert client.connect() is True
    assert seen["timeout"] == 15


def test_gmail_latest_unread_skips_failed_message() -> None:
    client = GmailClient("g@example.com", "secret", imap_factory=_FakeIMAP)
    latest = client.latest_unread(3)
    assert latest is not None and len(latest) == 2  # message 2 failed, rest kept
    assert all(m["subject"] == "Assignment due" for m in latest)
    client.close()


# --------------------------------------------------------------------------
# H. Telegram bridge: malformed updates never kill the polling thread
# --------------------------------------------------------------------------

def _telegram_opener(payload):
    def _open(request, timeout=None):
        return _FakeResponse(json.dumps(payload).encode("utf-8"))

    return _open


def test_telegram_poll_once_skips_malformed_updates() -> None:
    sent = []
    payload = {
        "ok": True,
        "result": [
            {"update_id": "abc", "message": {"chat": {"id": 1}, "text": "hi"}},
            {"update_id": 42, "message": {"chat": {"id": 111}, "text": "hello"}},
            "junk-update",
            {"update_id": 43, "message": "not-a-dict"},
        ],
    }
    bridge = TelegramBridge(
        "tok", lambda text: f"echo: {text}",
        opener=_telegram_opener(payload),
        send=lambda chat_id, text: sent.append((chat_id, text)) or True,
    )
    assert bridge.poll_once() == 1  # only the good update is answered
    assert bridge.offset == 44  # offset still advanced past every dict update
    assert sent == [(111, "echo: hello")]


def test_telegram_poll_once_non_dict_result() -> None:
    bridge = TelegramBridge("tok", lambda text: "x", opener=_telegram_opener([1, 2]))
    assert bridge.poll_once() == 0


def test_telegram_run_survives_repeated_poll_failures() -> None:
    def _boom(request, timeout=None):
        raise ConnectionError("network is down")

    bridge = TelegramBridge("tok", lambda text: "x", opener=_boom)
    thread = threading.Thread(target=bridge.run, daemon=True)
    thread.start()
    time.sleep(0.5)
    assert thread.is_alive()  # still polling, not dead from the exception
    bridge.stop()
    thread.join(timeout=5)
    assert not thread.is_alive()


# --------------------------------------------------------------------------
# I. Wikipedia: a stalled lookup times out instead of hanging Peter
# --------------------------------------------------------------------------

def _install_fake_wikipedia(monkeypatch, summary):
    module = types.ModuleType("wikipedia")
    module.summary = summary
    monkeypatch.setitem(sys.modules, "wikipedia", module)


def test_wiki_summary_timeout_returns_none(monkeypatch) -> None:
    _install_fake_wikipedia(monkeypatch, lambda topic, sentences=2: time.sleep(30))
    started = time.monotonic()
    assert skills._wiki_summary("python", timeout=0.2) is None
    assert time.monotonic() - started < 5


def test_wiki_summary_error_returns_none(monkeypatch) -> None:
    def _boom(topic, sentences=2):
        raise RuntimeError("page disambiguation")

    _install_fake_wikipedia(monkeypatch, _boom)
    assert skills._wiki_summary("python", timeout=5) is None


def test_wiki_summary_good_result_still_works(monkeypatch) -> None:
    _install_fake_wikipedia(
        monkeypatch, lambda topic, sentences=2: "Python is a language."
    )
    assert skills._wiki_summary("python", timeout=5) == "Python is a language."


def test_wiki_skill_falls_back_to_web_on_timeout(monkeypatch) -> None:
    ctx = _Ctx(web_answer=True)
    # _wiki_summary returning None is the timeout/error path (the
    # thread timing itself is covered by test_wiki_summary_timeout).
    monkeypatch.setattr(skills, "_wiki_summary", lambda topic, sentences=2: None)
    skills.wiki(ctx, "wikipedia python")
    assert ctx.said == []  # _ask_web answered (True) so nothing more is said


def test_wiki_skill_says_not_found_when_web_has_nothing(monkeypatch) -> None:
    ctx = _Ctx(web_answer=False)
    _install_fake_wikipedia(monkeypatch, lambda topic, sentences=2: "Python is x.")
    monkeypatch.setattr(skills, "_wiki_summary", lambda topic, sentences=2: None)
    skills.wiki(ctx, "wikipedia zzzqqq")
    assert ctx.said == [tr("wiki_not_found", "en", topic="zzzqqq")]


# --------------------------------------------------------------------------
# L. small quirks: empty IP, malformed history
# --------------------------------------------------------------------------

def test_public_ip_empty_reply_says_fail(monkeypatch) -> None:
    import requests

    class _Resp:
        text = "   "

    monkeypatch.setattr(requests, "get", lambda url, timeout=None: _Resp())
    ctx = _Ctx()
    skills.public_ip(ctx, "my ip")
    assert ctx.said == [tr("ip_fail", "en")]


def test_show_history_skips_malformed_entries(tmp_path) -> None:
    from peter.features import HISTORY_FILE, save_json_file

    ctx = _Ctx(project_root=str(tmp_path))
    save_json_file(
        str(tmp_path / HISTORY_FILE),
        [{"time": "2026-11-30 10:00", "command": "what is the time"},
         "junk-entry",
         {"command": "weather in delhi"},
         {"time": "2026-11-30 10:01"}],
    )
    skills.show_history(ctx, "show my history")
    assert len(ctx.said) == 1
    assert "what is the time" in ctx.said[0]
    assert "weather in delhi" in ctx.said[0]


def test_show_history_all_malformed_says_empty(tmp_path) -> None:
    from peter.features import HISTORY_FILE, save_json_file

    ctx = _Ctx(project_root=str(tmp_path))
    save_json_file(str(tmp_path / HISTORY_FILE), ["junk", 42])
    skills.show_history(ctx, "show my history")
    assert ctx.said == [tr("history_empty", "en")]


# --------------------------------------------------------------------------
# K. assistant: a raising LLM never crashes the loop
# --------------------------------------------------------------------------

class _RaisingLLM:
    def ask(self, *args, **kwargs):
        raise RuntimeError("model blew up")

    def ask_tool_call(self, *args, **kwargs):
        raise RuntimeError("tool probe blew up")


def test_ask_llm_raising_ask_returns_false(tmp_path) -> None:
    assistant = Assistant(Config.load(None), project_root=str(tmp_path), text_mode=True)
    # A plain question: no tool-call probe, only ask() — which raises.
    assistant.llm = lambda: type("L", (), {"ask": _RaisingLLM().ask})()
    assert assistant._ask_llm("what is the capital of france") is False


def test_ask_llm_raising_tool_probe_falls_back(tmp_path) -> None:
    assistant = Assistant(Config.load(None), project_root=str(tmp_path), text_mode=True)
    assistant.llm = lambda: _RaisingLLM()
    assert assistant._ask_llm("set a timer for 5 minutes") is False


# --------------------------------------------------------------------------
# audit spot-checks: already-guarded paths still speak plainly on failure
# --------------------------------------------------------------------------

def test_news_network_failure_says_fail(tmp_path, monkeypatch) -> None:
    ctx = _Ctx(project_root=str(tmp_path))
    _urlopen_json(urllib.error.URLError("no network"), monkeypatch)
    skills.news(ctx, "news")
    assert ctx.said == [tr("news_fail", "en")]


def test_weather_network_failure_says_unreachable(tmp_path, monkeypatch) -> None:
    import requests

    def _boom(url, timeout=None):
        raise requests.ConnectionError("no network")

    monkeypatch.setattr(requests, "get", _boom)
    ctx = _Ctx(project_root=str(tmp_path))
    skills.weather(ctx, "weather in delhi")
    assert ctx.said == [tr("weather_unreachable", "en")]
