"""PETER 6.0 Phase 2 — Worker A: routing fixes.

1.  Routing quirk (roadmap §5 note): ``skills.find_handler("delete
    everything you know about me")`` returned ``about_user`` because
    its "about me" keyword is registered earlier and is a substring
    of the wipe phrase. The shared registry now prefers a strictly
    longer trigger phrase that contains the first match, and the
    confidence router defers to the legacy router when a legacy
    phrase shadows the winning tool's keyword — so the wipe phrase
    arms the wipe end to end, while genuine "about me" queries
    still reach ``about_user``.
2.  F4: Hinglish time words ("ghadi", "samay", "waqt") route to the
    time tool instead of the train tool ("ghadi" used to fuzzy-
    correct to "gaadi" -> "train").
3.  F5: Bhojpuri routing gaps — (a) expense questions report what
    was spent instead of asking for an amount, (b) "hawa" is never
    a weather city, (c) "tu kaun ba" is an identity question.
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from peter import skills  # noqa: E402
from peter.assistant import Assistant  # noqa: E402
from peter.config import Config  # noqa: E402
from peter.hinglish import normalize  # noqa: E402
from peter.router import route  # noqa: E402


# ----------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------

class _Ctx:
    """Minimal handler context (say/t/lang/project_root/store/config)."""

    lang = "en"

    def __init__(self, project_root="."):
        from types import SimpleNamespace

        from peter.strings import get

        self.project_root = project_root
        self.said = []
        self.store = None
        self._get = get
        self.config = SimpleNamespace(default_city="")
        self._pending_wipe = False
        self._pending_wipe_delete_backup = False

    def t(self, key, **kwargs):
        return self._get(key, self.lang, **kwargs)

    def say(self, text):
        self.said.append(text)


def _make_assistant(tmp_path, monkeypatch):
    """A text-mode Assistant on an isolated temp profile/project."""
    profile = tmp_path / "profile"
    profile.mkdir()
    monkeypatch.setenv("PETER_PROFILE_DIR", str(profile))
    monkeypatch.setenv("PETER_DB_PATH", str(profile / "peter.db"))
    config = Config.load(None)
    config.llm_enabled = False
    assistant = Assistant(config, str(tmp_path), text_mode=True)
    return assistant


def _routed_tool(query):
    """Tool name for ``query`` through the assistant's path
    (normalize, then the confidence router)."""
    result = route(normalize(query))
    return result.tool.name if result.tool is not None else None


# ----------------------------------------------------------------------
# 1. Wipe routing quirk (roadmap §5 note)
# ----------------------------------------------------------------------

def test_find_handler_wipe_phrase_routes_to_wipe():
    assert skills.find_handler(
        "delete everything you know about me") is skills.delete_everything
    assert skills.find_handler(
        "delete all my data") is skills.delete_everything
    assert skills.find_handler(
        "forget everything about me") is skills.delete_everything
    assert skills.find_handler(
        "delete everything including the backup"
    ) is skills.delete_everything_with_backup
    assert skills.find_handler(
        "delete everything and the backup"
    ) is skills.delete_everything_with_backup


def test_find_handler_about_me_queries_still_reach_about_user():
    assert skills.find_handler("tell me about me") is skills.about_user
    assert skills.find_handler(
        "what do you know about me") is skills.about_user
    assert skills.find_handler("who am i") is skills.about_user
    assert skills.find_handler("my name") is skills.about_user
    assert skills.find_handler("mera naam") is skills.about_user


def test_find_handler_first_match_unchanged_elsewhere():
    # The containment rule only reorders when a longer trigger
    # strictly contains the first match — everything else keeps the
    # old first-match order.
    assert skills.find_handler("what is the time") is skills.tell_time
    assert skills.find_handler(
        "wikipedia apj abdul kalam") is skills.wiki
    assert skills.find_handler("set a timer for 5 minutes") is skills.set_timer
    assert skills.find_handler("blablabla nothing") is None


def test_router_defers_wipe_phrase_to_legacy():
    # No tool may claim the wipe phrase: the router defers, and the
    # (fixed) legacy router then arms the wipe.
    assert route("delete everything you know about me").tool is None
    assert route("delete all my data").tool is None
    assert route("delete everything including the backup").tool is None
    # Genuine "about me" queries still route to the about_user tool.
    assert route("tell me about me").tool.name == "about_user"
    assert route("what do you know about me").tool.name == "about_user"
    assert route("who am i").tool.name == "about_user"


def test_assistant_arms_wipe_end_to_end(tmp_path, monkeypatch):
    assistant = _make_assistant(tmp_path, monkeypatch)
    said = []
    assistant.say = said.append
    assistant.handle("delete everything you know about me")
    assert assistant._pending_wipe is True
    assert assistant._pending_wipe_delete_backup is False
    assert said and "delete everything" in said[0].lower()
    assert "yes, delete everything" in said[0].lower()
    # And the next, unrelated command disarms it again.
    assistant.handle("what is the time")
    assert assistant._pending_wipe is False


def test_assistant_about_me_still_answers(tmp_path, monkeypatch):
    assistant = _make_assistant(tmp_path, monkeypatch)
    said = []
    assistant.say = said.append
    assistant.handle("tell me about me")
    assert said
    assert "delete everything" not in said[0].lower()


# ----------------------------------------------------------------------
# 2. F4 — Hinglish time queries must reach the time tool, not train
# ----------------------------------------------------------------------

@pytest.mark.parametrize("query", [
    "ghadi me kya time hai",
    "ghadi me ka time ba",
    "ghadi me samay kya hai",
    "samay kya hai",
    "samay ka ba",
    "waqt kya hai",
    "abhi samay ka ba",
    "ghadi kya baj raha hai",
])
def test_hinglish_time_phrasings_route_to_time(query):
    assert "train" not in normalize(query)
    assert _routed_tool(query) == "time"


def test_ghadi_never_becomes_gaadi():
    assert normalize("ghadi me kya time hai").split()[0] == "time"
    assert "train" not in normalize("meri ghadi kahan hai")


@pytest.mark.parametrize("query", [
    "meri train kahan hai",
    "my train kahan hai",
    "train status",
    "gaadi kahan hai",
    "pnr status 1234567890",
    "meri train 14006",
])
def test_train_queries_still_route_to_train(query):
    assert _routed_tool(query) == "train"


def test_assistant_time_answer_for_ghadi(tmp_path, monkeypatch):
    assistant = _make_assistant(tmp_path, monkeypatch)
    said = []
    assistant.say = said.append
    assistant.handle("ghadi me kya time hai")
    assert said
    assert re.search(r"\d{1,2}:\d{2}\s*[AP]M", said[0]), said
    assert "train" not in said[0].lower()


# ----------------------------------------------------------------------
# 3a. F5a — expense questions report; expense adds still add
# ----------------------------------------------------------------------

def test_expense_question_reports_today(tmp_path):
    ctx = _Ctx(project_root=str(tmp_path))
    skills.expenses_handler(ctx, "kharcha 100 chai")
    assert "saved" in ctx.said[-1].lower()
    skills.expenses_handler(ctx, "kharcha kitna bhail")
    assert "spent" in ctx.said[-1].lower()
    assert "100" in ctx.said[-1]


def test_expense_question_variants_report(tmp_path):
    ctx = _Ctx(project_root=str(tmp_path))
    for query in ("expense how much", "kharcha kitna bhail",
                  "kitna kharcha hua", "aaj kharcha kitna bhail",
                  "aaj ka kharcha kitna hai"):
        skills.expenses_handler(ctx, query)
        assert "spent" in ctx.said[-1].lower(), query


def test_expense_add_phrasings_still_add(tmp_path):
    ctx = _Ctx(project_root=str(tmp_path))
    skills.expenses_handler(ctx, "kharcha 100 chai")
    assert "saved" in ctx.said[-1].lower()
    skills.expenses_handler(ctx, "kharcha 60 samosa")
    assert "saved" in ctx.said[-1].lower()
    skills.expenses_handler(ctx, "expense 50 bus")
    assert "saved" in ctx.said[-1].lower()


def test_expense_hua_phrase_keeps_asking_for_amount(tmp_path):
    # The "kharcha kitna hua" phrase form normalises to "how much
    # have i spent" and the tuning set expects it to ask for the
    # amount (rw22) — the question branch keys on the expense word,
    # so this form is deliberately unchanged.
    ctx = _Ctx(project_root=str(tmp_path))
    skills.expenses_handler(ctx, "how much have i spent")
    assert "tell me the amount" in ctx.said[-1].lower()


# ----------------------------------------------------------------------
# 3b. F5b — "hawa" (wind/air) is never a weather city
# ----------------------------------------------------------------------

@pytest.mark.parametrize("city,expected", [
    ("how hawa", ""),
    ("how", ""),
    ("hawa", ""),
    ("kaisa hawa", ""),
    ("weather how hawa", ""),
    ("like", ""),
    ("what is the like today", ""),
    ("delhi ka", "delhi ka"),
    ("delhi", "delhi"),
    ("london", "london"),
])
def test_clean_weather_city(city, expected):
    assert skills._clean_weather_city(city) == expected


def test_weather_hawa_asks_which_city(tmp_path, monkeypatch):
    ctx = _Ctx(project_root=str(tmp_path))

    def _no_fetch(*args, **kwargs):
        raise AssertionError("weather must not fetch for a non-city")

    monkeypatch.setattr("requests.get", _no_fetch)
    skills.weather(ctx, "weather how hawa")
    assert ctx.said and "which city" in ctx.said[-1].lower()


def test_weather_like_today_asks_which_city(tmp_path, monkeypatch):
    # "what is the weather like today" has no city: "like" is the
    # comparative, not a place — it must never be looked up as one.
    ctx = _Ctx(project_root=str(tmp_path))

    def _no_fetch(*args, **kwargs):
        raise AssertionError("weather must not fetch for a non-city")

    monkeypatch.setattr("requests.get", _no_fetch)
    skills.weather(ctx, "what is the weather like today")
    assert ctx.said and "which city" in ctx.said[-1].lower()


def test_weather_real_city_still_fetches(tmp_path, monkeypatch):
    ctx = _Ctx(project_root=str(tmp_path))

    class _Resp:
        ok = True
        text = "Sunny +25°C"

    monkeypatch.setattr("requests.get", lambda *a, **k: _Resp())
    skills.weather(ctx, "weather in delhi")
    assert ctx.said and "delhi" in ctx.said[-1].lower()


# ----------------------------------------------------------------------
# 3c. F5c — Bhojpuri identity questions ("tu kaun ba")
# ----------------------------------------------------------------------

@pytest.mark.parametrize("query", [
    "tu kaun ba",
    "tu kaun ho",
    "tu kaun hai",
    "tum kaun ba",
    "tu ke hawa",
    "kaun hawa tu",
    "tu kaun hawa",
    "kaun ba tu",
    "tu ke ba",
])
def test_bhojpuri_identity_normalizes_to_who_are_you(query):
    assert normalize(query) == "who are you"


@pytest.mark.parametrize("query", [
    "tu kaun ba",
    "tu kaun ho",
    "tu kaun hai",
    "tum kaun ba",
    "tu ke hawa",
    "kaun hawa tu",
    "tu kaun hawa",
])
def test_bhojpuri_identity_routes_to_introduce(query):
    assert _routed_tool(query) == "introduce"


@pytest.mark.parametrize("query", ["ka haal hawa", "ka haal ba"])
def test_bhojpuri_greeting_normalizes_to_hello(query):
    assert normalize(query) == "hello"
    assert _routed_tool(query) == "hello"


def test_assistant_identity_answer_for_tu_kaun_ba(tmp_path, monkeypatch):
    assistant = _make_assistant(tmp_path, monkeypatch)
    said = []
    assistant.say = said.append
    assistant.handle("tu kaun ba")
    assert said and "i am peter" in said[0].lower()


def test_find_handler_identity_keywords():
    assert skills.find_handler("tu kaun ba") is skills.introduce
    assert skills.find_handler("who are you") is skills.introduce
