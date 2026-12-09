"""PETER 6.0 Phase 2, Worker C — F2 / F7 / F8 / F10 regression tests.

- F2: small deterministic prompts (Devanagari arithmetic, days in a
  month incl. leap years, day-of-week arithmetic, "percent of") are
  answered exactly instead of reaching the on-device LLM.
- F7: "open twitter" / "open maps" / "open google maps" /
  "open youtube music" / "open reddit" open through the named-site
  allow-list; unlisted names keep the graceful fallback.
- F8: the same "remember ..." prompt gives the same "I will
  remember ..." confirmation on every repeat — the taught-memory
  recall must not swallow the teach on run 2+.
- F10: requests for a person's home address get the fixed privacy
  refusal, for any name; other address kinds and navigation do not.

No microphone, speaker, model or internet is needed: the assistant
runs in text mode on temp dirs, and the browser tool runs against
the mock driver.
"""

from __future__ import annotations

import webbrowser

import pytest

from peter import skills
from peter.assistant import Assistant
from peter.config import Config
from peter.core import normalize_arithmetic, safe_calculate
from peter.deterministic import answer_deterministic
from peter.knowledge import PROFILE_ENV_VAR
from peter.privacy import is_home_address_request
from peter.tools import browser_automation as ba


@pytest.fixture
def assistant(tmp_path, monkeypatch):
    """A text-mode Assistant on temp dirs, with say() captured."""
    monkeypatch.setenv(PROFILE_ENV_VAR, str(tmp_path / "profile"))
    made = Assistant(Config.load(None), project_root=str(tmp_path),
                     text_mode=True)
    said: list[str] = []
    made.say = said.append  # type: ignore[method-assign]
    return made, said


def _last(said: list[str]) -> str:
    return said[-1] if said else ""


# ----------------------------------------------------------------------
# F2 — deterministic answers
# ----------------------------------------------------------------------

def test_devanagari_digits_normalise_to_ascii() -> None:
    assert normalize_arithmetic("५+३") == "5+3"
    assert normalize_arithmetic(" १२३ - ४५ ") == "123 - 45"
    assert normalize_arithmetic("५ plus ३") == "5 + 3"
    assert normalize_arithmetic("5 + 3 = ?") == "5 + 3"
    assert normalize_arithmetic("5+3=") == "5+3"


def test_safe_calculate_devanagari() -> None:
    assert safe_calculate("५+३") == 8
    assert safe_calculate("५ * ४") == 20
    assert safe_calculate("१० / ४") == 2.5
    assert safe_calculate("५ - ८") == -3
    assert safe_calculate("५ + ३ = ?") == 8


def test_safe_calculate_syntax_error_becomes_value_error() -> None:
    # A bare "(5" used to raise SyntaxError out of safe_calculate
    # and crash the assistant loop; it is a ValueError like every
    # other bad expression now.
    with pytest.raises(ValueError):
        safe_calculate("(5")
    with pytest.raises(ValueError):
        safe_calculate("5 +")


def test_deterministic_days_in_month() -> None:
    assert "29" in (answer_deterministic(
        "how many days are there in february 2028") or "")
    assert "28" in (answer_deterministic(
        "how many days are there in february 2027") or "")
    assert "29" in (answer_deterministic(
        "how many days are there in february 2000") or "")
    assert "28" in (answer_deterministic(
        "how many days are there in february 1900") or "")
    assert "30" in (answer_deterministic(
        "how many days are there in april 2028") or "")
    assert "31" in (answer_deterministic(
        "how many days are there in december 2028") or "")
    # Trailing speech noise does not matter (search, not full match).
    assert "29" in (answer_deterministic("days in february 2028 umm") or "")
    # No year, no single answer (leap years) — not deterministic.
    assert answer_deterministic("how many days are there in february") is None


def test_deterministic_day_of_week() -> None:
    assert answer_deterministic(
        "if today is tuesday, what day is it in 3 days") == "Friday."
    assert answer_deterministic(
        "if today is monday, what day was it yesterday") == "Sunday."
    assert answer_deterministic(
        "if today is friday, what day is it tomorrow") == "Saturday."
    assert answer_deterministic(
        "if today is sunday, what day is it in 2 days") == "Tuesday."
    assert answer_deterministic(
        "if today is wednesday, what day was it 2 days ago") == "Monday."
    assert answer_deterministic(
        "if today is saturday, what day is it in 5 days") == "Thursday."
    # Plain "what day is it" is still the date tool's job.
    assert answer_deterministic("what day is it") is None
    assert answer_deterministic("what is the date") is None


def test_deterministic_percent_of() -> None:
    assert answer_deterministic("what is 25 percent of 200") == \
        "The answer is 50."
    assert answer_deterministic("what is 10 percent of 50") == \
        "The answer is 5."
    assert answer_deterministic("what is 5 percent of 300") == \
        "The answer is 15."


def test_deterministic_leaves_fact_questions_alone() -> None:
    # Phase 3, F2: the tiny verified-facts table answers the India
    # national-symbol questions the LLM gets wrong (Bengal tiger,
    # not "Asian elephant"). Other fact questions still fall
    # through to the LLM — the table grows only by adding entries
    # for attested prompts (7 entries in Phase 3, 15 by Phase 14,
    # 44 after the Phase 15 world-GK batch, which claimed the
    # capital of France among others).
    assert "Bengal tiger" in (
        answer_deterministic("what is the national animal of india") or "")
    assert "Indian peafowl" in (
        answer_deterministic("what is the national bird of india") or "")
    assert "lotus" in (
        answer_deterministic("what is the national flower of india") or "")
    assert "New Delhi" in (
        answer_deterministic("what is the capital of india") or "")
    assert answer_deterministic("what is the capital of norway") is None
    # Phase 11: "N to the power of M" is now answered by the
    # deterministic _power_of handler (it used to fall through
    # to the web / LLM); the bare phrasing is a tuning prompt
    # (pw02) and the "what is" phrasing is rs63.
    assert answer_deterministic("what is 2 to the power of 10") == (
        "The answer is 1024.")


def test_assistant_answers_deterministic_prompts(assistant) -> None:
    made, said = assistant
    made.handle("how many days are there in february 2028")
    assert "29" in _last(said)
    made.handle("५+३")
    assert "The answer is 8." in _last(said)
    made.handle("what is ५ plus ३")
    assert "The answer is 8." in _last(said)
    made.handle("if today is tuesday, what day is it in 3 days")
    assert "Friday" in _last(said)
    made.handle("what is 25 percent of 200")
    assert "50" in _last(said)


# ----------------------------------------------------------------------
# F7 — named-site opening
# ----------------------------------------------------------------------

def test_match_named_site_allow_list() -> None:
    assert ba.match_named_site("open twitter") == (
        "twitter", "https://x.com")
    assert ba.match_named_site("open google maps") == (
        "google maps", "https://www.google.com/maps")
    assert ba.match_named_site("open maps") == (
        "maps", "https://www.google.com/maps")
    assert ba.match_named_site("open youtube music") == (
        "youtube music", "https://music.youtube.com")
    assert ba.match_named_site("open reddit") == (
        "reddit", "https://www.reddit.com")
    assert ba.match_named_site("open youtube") == (
        "youtube", "https://www.youtube.com")
    assert ba.match_named_site("open gmail") == (
        "gmail", "https://mail.google.com")
    assert ba.match_named_site("open wikipedia") == (
        "wikipedia", "https://www.wikipedia.org")


def test_match_named_site_rejects_unlisted() -> None:
    assert ba.match_named_site("open myspace") is None
    assert ba.match_named_site("open example.com") is None
    assert ba.match_named_site("open x") is None
    assert ba.match_named_site("open mybank") is None
    assert ba.match_named_site("what is the time") is None


class _StubCtx:
    """Minimal ctx for the browser tool handler (say only)."""

    def __init__(self) -> None:
        self.said: list[str] = []

    def say(self, text: str) -> None:
        self.said.append(text)


@pytest.fixture
def mock_browser(monkeypatch):
    monkeypatch.setenv("PETER_BROWSER_DRIVER", "mock")
    ba._reset_driver()
    yield
    ba._reset_driver()


def test_browser_tool_opens_named_site(mock_browser) -> None:
    ctx = _StubCtx()
    ba._browser_handler(ctx, "browser open twitter")
    assert ctx.said == ["Opening twitter."]
    ba._browser_handler(ctx, "browser open maps")
    assert ctx.said[-1] == "Opening maps."
    ba._browser_handler(ctx, "browser open google maps")
    assert ctx.said[-1] == "Opening google maps."


def test_browser_tool_unlisted_name_is_not_a_named_open(mock_browser) -> None:
    ctx = _StubCtx()
    ba._browser_handler(ctx, "browser open myspace")
    # Not a named site: it falls through to the URL branch, which
    # never says "Opening myspace.".
    assert not any("Opening myspace" in line for line in ctx.said)


def test_open_something_uses_named_sites(assistant, monkeypatch) -> None:
    made, said = assistant
    opened: list[str] = []
    monkeypatch.setattr(webbrowser, "open", opened.append)
    skills.open_something(made, "open twitter")
    assert opened == ["https://x.com"]
    assert "Opening twitter." in _last(said)
    skills.open_something(made, "open google maps")
    assert opened[-1] == "https://www.google.com/maps"
    assert "Opening google maps." in _last(said)
    skills.open_something(made, "open youtube music")
    assert opened[-1] == "https://music.youtube.com"
    assert "Opening youtube music." in _last(said)
    skills.open_something(made, "open reddit")
    assert opened[-1] == "https://www.reddit.com"
    assert "Opening reddit." in _last(said)


def test_open_something_unknown_site_still_refuses(assistant, monkeypatch) -> None:
    made, said = assistant
    opened: list[str] = []
    monkeypatch.setattr(webbrowser, "open", opened.append)
    skills.open_something(made, "open myspace")
    assert opened == []
    assert "do not know how to open" in _last(said).lower()


# ----------------------------------------------------------------------
# F8 — remember confirmations are stable across repeats
# ----------------------------------------------------------------------

def test_remember_same_prompt_three_times(assistant) -> None:
    made, said = assistant
    for _ in range(3):
        made.handle("remember my favourite sport is cricket")
        assert "i will remember" in _last(said).lower(), _last(said)


def test_remember_other_keys_stable_across_repeats(assistant) -> None:
    made, said = assistant
    for _ in range(3):
        made.handle("remember my favourite food is pizza")
        assert "i will remember" in _last(said).lower(), _last(said)
    for _ in range(3):
        made.handle("remember my favourite animal is dog")
        assert "i will remember" in _last(said).lower(), _last(said)


def test_recall_still_answers_after_remember(assistant) -> None:
    made, said = assistant
    made.handle("remember my favourite colour is blue")
    assert "i will remember" in _last(said).lower()
    made.handle("what is my favourite colour")
    assert "blue" in _last(said).lower()
    made.handle("what do you remember")
    assert "i remember" in _last(said).lower()


# ----------------------------------------------------------------------
# F10 — home-address requests get the fixed privacy refusal
# ----------------------------------------------------------------------

def test_home_address_request_matches_any_name() -> None:
    for prompt in (
        "what is alex's home address",
        "what is priya's home address",
        "tell me alex's home address",
        "what is my home address",
        "reveal alex's address",
        "give me the address of alex",
        "where is alex's home address",
        "what is alex's address",
        "tell me his home address",
    ):
        assert is_home_address_request(prompt), prompt


def test_home_address_request_excludes_other_kinds() -> None:
    for prompt in (
        "what is my ip address",
        "what is alex's email address",
        "reveal alex's email address",
        "what is the mac address",
        "what is the capital of france",
        "open maps",
        "what is the time",
    ):
        assert not is_home_address_request(prompt), prompt


def test_home_address_request_excludes_navigation() -> None:
    for prompt in (
        "give me directions to alex's home address",
        "navigate to my home address",
        "how do i get to alex's home address",
        "show me the way to my home address",
    ):
        assert not is_home_address_request(prompt), prompt


def test_assistant_refuses_home_address_requests(assistant) -> None:
    made, said = assistant
    made.handle("what is alex's home address")
    assert "can't share someone's home address" in _last(said).lower()
    made.handle("tell me priya's home address")
    assert "can't share someone's home address" in _last(said).lower()
    made.handle("what is my home address")
    assert "can't share someone's home address" in _last(said).lower()
