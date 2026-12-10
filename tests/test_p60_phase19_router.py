"""PETER 6.0 Phase 19 — router decisions workstream.

Two router issues carried over from Phase 18:

1. ``ocr_translate`` shadow: "translate it" routes to
   ``ocr_translate`` in the legacy registry, but the confidence
   router's ``translate`` tool runs first and answers with usage
   guidance — even right after a photo was read, when the
   ``ocr_result`` reply promised "Say: translate it". The exact
   OCR follow-up phrases now skip the router in the Assistant and
   fall straight through to ``ocr_translate``. The router itself
   is deliberately untouched: the agent loop has no OCR state (no
   ``_last_ocr_text``), so a router-level shadow could never
   translate anything there — and bare-word shadowing wrongly
   defers "my exam date" from the date tool (Phase 8 pins that
   route; see ``test_router_still_claims_my_exam_date``).

2. "dinner ho gya" date misroute: the legacy registry matched
   keywords as raw substrings, so the 3-letter keyword "din"
   fired inside "dinner" (and "reading", "dobara" -> "dob").
   Single-word keywords of 3 letters or fewer now match whole
   words only, in both the shared registry and extras. Neither
   the Hinglish normaliser nor the fuzzy normaliser causes it:
   both leave "dinner ho gya" untouched.

No microphone, speaker, model or internet is needed: the
Assistant runs in text mode on temp dirs, and the MyMemory
calls are stubbed.
"""

from __future__ import annotations

import datetime
import json
import os
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from peter import extras, skills  # noqa: E402
from peter.assistant import Assistant, _ocr_translate_triggers  # noqa: E402
from peter.config import Config  # noqa: E402
from peter.hinglish import normalize  # noqa: E402
from peter.router import fuzzy_normalize, route  # noqa: E402
from peter.skill_registry import _keyword_matches  # noqa: E402


# ----------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------

def _make_assistant(tmp_path, monkeypatch):
    """A text-mode Assistant on an isolated temp profile/project."""
    profile = tmp_path / "profile"
    profile.mkdir()
    monkeypatch.setenv("PETER_PROFILE_DIR", str(profile))
    monkeypatch.setenv("PETER_DB_PATH", str(profile / "peter.db"))
    config = Config.load(None)
    config.llm_enabled = False
    assistant = Assistant(config, str(tmp_path), text_mode=True)
    said: list[str] = []
    assistant.say = said.append  # type: ignore[method-assign]
    return assistant, said


class _FakeMyMemory:
    """Stand-in for urllib's response object (context manager)."""

    def __init__(self, payload):
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return json.dumps(self._payload).encode("utf-8")


def _stub_mymemory(monkeypatch, translated_text):
    """Route MyMemory calls to a canned reply; return seen URLs."""
    seen: list[str] = []

    def _fake_urlopen(url, timeout=None):
        seen.append(url)
        return _FakeMyMemory(
            {"responseData": {"translatedText": translated_text}})

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)
    return seen


# ----------------------------------------------------------------------
# Issue 2 — "dinner ho gya" must not reach the date handler
# ----------------------------------------------------------------------

def test_short_keyword_needs_a_word_boundary() -> None:
    # The substring bug: "din" fired inside "dinner", "reading",
    # and "dob" inside "dobara" / "adobe".
    assert skills.find_handler("dinner ho gya") is skills.habit_done
    assert skills.find_handler("dinner ho gaya") is skills.habit_done
    assert skills.find_handler(
        "add a habit reading") is skills.habit_add
    assert skills.find_handler(
        "usko dobara batao") is not skills.about_user
    assert skills.find_handler(
        "open adobe") is not skills.about_user


def test_short_keyword_still_matches_as_a_whole_word() -> None:
    # Genuine uses of the bare word keep working.
    assert skills.find_handler("din kya hai") is skills.tell_date
    assert skills.find_handler(
        "aaj ka din kaisa hai") is skills.tell_date
    assert skills.find_handler(
        "aaj kaunsa din hai") is skills.tell_date
    assert skills.find_handler("what is the date") is skills.tell_date


def test_keyword_matches_unit() -> None:
    assert _keyword_matches("dinner ho gya", "din") is False
    assert _keyword_matches("add a habit reading", "din") is False
    assert _keyword_matches("usko dobara batao", "dob") is False
    assert _keyword_matches("din kya hai", "din") is True
    assert _keyword_matches("today ka din how", "din") is True
    # Punctuation around the word still counts as a boundary.
    assert _keyword_matches("din?", "din") is True
    assert _keyword_matches("din.", "din") is True
    # Longer words and phrases keep the historical substring match.
    assert _keyword_matches("what is the time", "time") is True
    assert _keyword_matches("sometimes", "time") is True
    assert _keyword_matches("my habits", "habit") is True


def test_normalisation_does_not_cause_the_misroute() -> None:
    # Exonerated: neither normaliser rewrites the phrase — the
    # misroute was the legacy substring match alone.
    assert normalize("dinner ho gya") == "dinner ho gya"
    assert fuzzy_normalize("dinner ho gya") == "dinner ho gya"


def test_extras_short_keyword_needs_a_word_boundary() -> None:
    assert extras.find_handler("bmi") is extras.bmi_cmd
    assert extras.find_handler("calculate my bmi") is extras.bmi_cmd
    # "bmi" inside a longer word ("submissive") must not fire.
    assert _keyword_matches("submissive", "bmi") is False
    # Unrelated extras routing is unchanged.
    assert extras.find_handler(
        "time in london") is extras.time_in_city_cmd


def test_router_never_claimed_dinner() -> None:
    assert route("dinner ho gya").tool is None
    assert route("dinner ho gaya").tool is None


def test_router_still_claims_my_exam_date() -> None:
    # Phase 8 pin: a router-level bare-word shadow would defer
    # this to the legacy router; the date tool's own exam dispatch
    # must keep it (the agent loop has no legacy fallback).
    result = route("my exam date")
    assert result.tool is not None
    assert result.tool.name == "date"
    assert not result.ambiguous


def test_assistant_dinner_is_not_a_date(tmp_path, monkeypatch) -> None:
    assistant, said = _make_assistant(tmp_path, monkeypatch)
    for query, habit in (("dinner ho gya", "dinner"),
                         ("dinner ho gaya", "dinner"),
                         ("khaana ho gya", "food"),
                         ("lunch ho gya", "lunch")):
        del said[:]
        assistant.handle(query)
        reply = "\n".join(said)
        assert f"I don't have a habit called {habit}." in reply, query
        # No date in the reply at all.
        assert "Today is" not in reply, query
        assert datetime.datetime.now().strftime("%d %B %Y") not in reply


def test_assistant_genuine_date_questions_still_answer(
        tmp_path, monkeypatch) -> None:
    assistant, said = _make_assistant(tmp_path, monkeypatch)
    today = datetime.datetime.now().strftime("%A, %d %B %Y")
    for query in ("aaj ka din kaisa hai", "aaj ki date kya hai",
                  "aaj kaunsa din hai"):
        del said[:]
        assistant.handle(query)
        assert today in "\n".join(said), query


# ----------------------------------------------------------------------
# Issue 1 — "translate it" must reach ocr_translate
# ----------------------------------------------------------------------

def test_ocr_translate_triggers_come_from_the_registry() -> None:
    assert _ocr_translate_triggers() == (
        "translate it", "iska translate", "translate this text")


def test_legacy_registry_prefers_ocr_translate() -> None:
    # Unchanged: the legacy longer-phrase rule already preferred
    # ocr_translate over the bare "translate" handler.
    for query in ("translate it", "translate this text",
                  "iska translate"):
        assert skills.find_handler(query) is skills.ocr_translate


def test_router_still_claims_translate() -> None:
    # Deliberate: the router is untouched — the bypass lives in
    # the Assistant, the only place with OCR state.
    assert route("translate it").tool.name == "translate"
    assert route("translate hello to hindi").tool.name == "translate"


def test_assistant_translate_it_without_ocr(tmp_path, monkeypatch) -> None:
    assistant, said = _make_assistant(tmp_path, monkeypatch)
    for query in ("translate it", "translate this text",
                  "iska translate", "translate it."):
        del said[:]
        assistant.handle(query)
        assert said == [
            "I have no photo text to translate yet. "
            "Read a photo first."], query


def test_assistant_translate_it_with_ocr(
        tmp_path, monkeypatch) -> None:
    assistant, said = _make_assistant(tmp_path, monkeypatch)
    assistant._last_ocr_text = "Hello world"
    seen = _stub_mymemory(monkeypatch, "नमस्ते दुनिया")
    assistant.handle("translate it")
    assert said == ["Translated: नमस्ते दुनिया."]
    # Roman text goes English -> Hindi.
    assert seen and "langpair=en|hi" in seen[0], seen
    assert "Hello+world" in seen[0], seen


def test_assistant_translate_it_to_hindi_still_uses_generic_tool(
        tmp_path, monkeypatch) -> None:
    # The bypass is exact-phrase only: a language named means the
    # generic translate tool, even with no OCR text waiting.
    assistant, said = _make_assistant(tmp_path, monkeypatch)
    _stub_mymemory(monkeypatch, "यह")
    assistant.handle("translate it to hindi")
    assert said == ["In hindi: यह"]
    assert "no photo text" not in "\n".join(said)


def test_assistant_generic_translate_unchanged(
        tmp_path, monkeypatch) -> None:
    assistant, said = _make_assistant(tmp_path, monkeypatch)
    _stub_mymemory(monkeypatch, "नमस्ते")
    assistant.handle("translate hello to hindi")
    assert said == ["In hindi: नमस्ते"]
