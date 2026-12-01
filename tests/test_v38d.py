"""Tests for v3.8.0 Worker E: 25 extra small skills (laptop + phone)
plus the robustness fixes they ride on.

Run:  python -m pytest tests/test_v38d.py -q
No microphone, speaker, model, or internet needed: every skill is
offline (zoneinfo math, local facts, pure arithmetic).

Placeholders only: no real phone numbers, PNRs, tokens or keys. The
password generator is tested with a seeded RNG and through the
say_private path — no generated password is ever written to a file
or the log in these tests.
"""

import datetime
import logging
import os
import random
import re
import sys

import pytest

from peter import extras
from peter.assistant import Assistant
from peter.config import Config
from peter.strings import get as tr
from peter.utils import safe_calculate

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "android"))

import peter_android as ja


# ------------------------------------------------------------- fakes

class FakeCtx:
    """Minimal stand-in for the laptop Assistant (say/t/lang)."""

    def __init__(self, lang="en"):
        self.lang = lang
        self.said = []
        self.asked = []
        self.answers = []
        self.project_root = "."
        self._telegram_mode = False

    def t(self, key, **kwargs):
        return tr(key, self.lang, **kwargs)

    def say(self, text):
        self.said.append(text)

    def ask(self, question):
        self.asked.append(question)
        return self.answers.pop(0) if self.answers else ""


class PrivateFakeCtx(FakeCtx):
    """FakeCtx with say_private (the real Assistant has it)."""

    def __init__(self, lang="en"):
        super().__init__(lang)
        self.private = []

    def say_private(self, text):
        self.private.append(text)


class AndroidFakeCtx:
    """Minimal stand-in for AndroidAssistant (mirrors test_android.py)."""

    def __init__(self, lang="en"):
        self.lang = lang
        self.said = []
        self.asked = []
        self.answers = []
        self._telegram_mode = False

    def _msg(self, key, **kwargs):
        return ja.msg(key, self.lang, **kwargs)

    def say(self, text):
        self.said.append(text)

    def ask(self, question):
        self.asked.append(question)
        return self.answers.pop(0) if self.answers else ""


class AndroidPrivateFakeCtx(AndroidFakeCtx):
    def __init__(self, lang="en"):
        super().__init__(lang)
        self.private = []

    def say_private(self, text):
        self.private.append(text)


def _said(ctx):
    assert ctx.said, "handler said nothing"
    return " ".join(ctx.said)


def _stub_wiki_lookup(monkeypatch, summary):
    """Make the Wikipedia lookup in ``peter.skills.wiki`` deterministic.

    Pretends the ``wikipedia`` package is importable and makes
    ``_wiki_summary`` return ``summary`` (``None`` = lookup failed).
    Without this the test depends on the environment: CI installs
    ``wikipedia`` (via requirements.txt) and has network, so a live
    lookup returns a real summary instead of the not-found reply.
    """
    import types

    monkeypatch.setitem(sys.modules, "wikipedia", types.ModuleType("wikipedia"))
    monkeypatch.setattr("peter.skills._wiki_summary", lambda *a, **k: summary)


# ------------------------------------------------------------- password

def test_generate_password_defaults() -> None:
    pwd = extras.generate_password(rng=random.Random(7))
    assert len(pwd) == 12
    assert any(c.islower() for c in pwd)
    assert any(c.isupper() for c in pwd)
    assert any(c.isdigit() for c in pwd)
    assert any(c in extras._PASSWORD_SYMBOLS for c in pwd)


def test_generate_password_length_and_clamps() -> None:
    assert len(extras.generate_password(16, rng=random.Random(1))) == 16
    assert len(extras.generate_password(100, rng=random.Random(1))) == 32
    assert len(extras.generate_password(2, rng=random.Random(1))) == 8
    assert len(extras.generate_password(20, symbols=False,
                                        rng=random.Random(2))) == 20


def test_generate_password_no_symbols_option() -> None:
    pwd = extras.generate_password(20, symbols=False, rng=random.Random(3))
    assert not any(c in extras._PASSWORD_SYMBOLS for c in pwd)
    assert all(c.isalnum() for c in pwd)


def test_generate_password_not_reproducible_by_default() -> None:
    assert extras.generate_password() != extras.generate_password()


def test_password_handler_says_it_once_via_say_private() -> None:
    ctx = PrivateFakeCtx()
    extras.password_generator(ctx, "generate password")
    assert len(ctx.said) == 1
    assert "12-character" in ctx.said[0]
    assert len(ctx.private) == 1
    assert len(ctx.private[0]) == 12
    # The password itself never goes through the logged path.
    assert ctx.private[0] not in ctx.said[0]


def test_password_handler_length_and_simple() -> None:
    ctx = PrivateFakeCtx()
    extras.password_generator(ctx, "generate password 16")
    assert len(ctx.private[0]) == 16
    ctx = PrivateFakeCtx()
    extras.password_generator(ctx, "generate simple password")
    assert len(ctx.private[0]) == 12
    assert all(c.isalnum() for c in ctx.private[0])


def test_password_handler_falls_back_to_say_without_say_private() -> None:
    ctx = FakeCtx()
    extras.password_generator(ctx, "generate password")
    assert len(ctx.said) == 2
    assert len(ctx.said[1]) == 12


# ------------------------------------------------------------- chance

def test_flip_coin_seeded() -> None:
    assert extras.flip_coin(random.Random(0)) in ("heads", "tails")
    assert extras.flip_coin(random.Random(0)) == extras.flip_coin(random.Random(0))
    seen = {extras.flip_coin(random.Random(seed)) for seed in range(20)}
    assert seen == {"heads", "tails"}


def test_coin_flip_handler() -> None:
    ctx = FakeCtx()
    extras.coin_flip(ctx, "flip a coin")
    assert _said(ctx) in ("Heads!", "Tails!")


def test_roll_dice_ranges() -> None:
    rng = random.Random(5)
    values = extras.roll_dice(3, rng=rng)
    assert len(values) == 3
    assert all(1 <= v <= 6 for v in values)
    assert extras.roll_dice(1, rng=random.Random(5)) == extras.roll_dice(
        1, rng=random.Random(5))


def test_dice_handler_single_and_many() -> None:
    ctx = FakeCtx()
    extras.dice_roll(ctx, "roll a dice")
    assert re.fullmatch(r"You rolled a [1-6]\.", _said(ctx))
    ctx = FakeCtx()
    extras.dice_roll(ctx, "roll 3 dice")
    assert re.fullmatch(r"You rolled \d, \d, \d — total \d+\.", _said(ctx))
    ctx = FakeCtx()
    extras.dice_roll(ctx, "roll 99 dice")  # clamped to 5
    assert _said(ctx).count(",") == 4


def test_random_number_bounds_and_swap() -> None:
    assert extras.random_number(5, 5) == 5
    for _ in range(20):
        assert 1 <= extras.random_number(1, 10) <= 10
        assert 1 <= extras.random_number(10, 1) <= 10


def test_random_number_handler() -> None:
    ctx = FakeCtx()
    extras.random_number_cmd(ctx, "random number between 5 and 5")
    assert _said(ctx) == "A random number between 5 and 5 is 5."
    ctx = FakeCtx()
    extras.random_number_cmd(ctx, "random number 10")
    value = int(re.search(r"is (\d+)\.", _said(ctx)).group(1))
    assert 1 <= value <= 10


def test_random_choice_and_handler() -> None:
    assert extras.random_choice([], rng=random.Random(1)) is None
    assert extras.random_choice(["a", "b"], rng=random.Random(1)) in ("a", "b")
    ctx = FakeCtx()
    extras.random_choice_cmd(ctx, "pick between tea and coffee")
    assert _said(ctx) in ("I pick tea.", "I pick coffee.")
    ctx = FakeCtx()
    extras.random_choice_cmd(ctx, "pick one pizza")
    assert "pick between tea and coffee" in _said(ctx)


def test_random_fact_from_local_list() -> None:
    assert extras.FACTS, "the fact list must not be empty"
    assert all(isinstance(f, str) and f for f in extras.FACTS)
    assert extras.random_fact(random.Random(2)) in extras.FACTS
    ctx = FakeCtx()
    extras.random_fact_cmd(ctx, "tell me a fact")
    said = _said(ctx)
    assert said.startswith("Here is a fact: ")
    assert said[len("Here is a fact: "):] in extras.FACTS


# ------------------------------------------------------------- stopwatch

def test_stopwatch_states():
    clock = [1000.0]

    def fake_clock():
        return clock[0]

    sw = extras.Stopwatch(clock=fake_clock)
    assert sw.elapsed() == 0.0
    assert sw.stop() is None  # not running
    assert sw.start() is True
    assert sw.start() is False  # already running
    clock[0] = 1005.5
    assert sw.elapsed() == pytest.approx(5.5)
    assert sw.stop() == pytest.approx(5.5)
    assert sw.elapsed() == pytest.approx(5.5)  # frozen after stop
    assert sw.start() is True
    clock[0] = 1007.5
    assert sw.elapsed() == pytest.approx(7.5)  # resumes from 5.5
    sw.reset()
    assert sw.elapsed() == 0.0
    assert not sw.running


def test_stopwatch_handler_flow() -> None:
    extras._STOPWATCH.reset()
    ctx = FakeCtx()
    extras.stopwatch_cmd(ctx, "stopwatch")
    assert "start stopwatch" in _said(ctx)
    ctx = FakeCtx()
    extras.stopwatch_cmd(ctx, "start stopwatch")
    assert _said(ctx) == "Stopwatch started."
    ctx = FakeCtx()
    extras.stopwatch_cmd(ctx, "start stopwatch")
    assert _said(ctx) == "The stopwatch is already running."
    ctx = FakeCtx()
    extras.stopwatch_cmd(ctx, "stop stopwatch")
    assert _said(ctx).startswith("Stopwatch stopped at ")
    ctx = FakeCtx()
    extras.stopwatch_cmd(ctx, "stop stopwatch")
    assert _said(ctx) == "The stopwatch is not running. Say: start stopwatch."
    ctx = FakeCtx()
    extras.stopwatch_cmd(ctx, "reset stopwatch")
    assert _said(ctx) == "Stopwatch reset."
    extras._STOPWATCH.reset()


# ------------------------------------------------------------- dates

def test_find_dates_all_forms() -> None:
    today = datetime.date(2026, 11, 30)
    dates = extras._find_dates("days between 1 jan and 1 feb", today)
    assert dates == [datetime.date(2027, 1, 1), datetime.date(2027, 2, 1)]
    assert extras._find_dates("2026-12-10 and 10/12/2026", today) == [
        datetime.date(2026, 12, 10), datetime.date(2026, 12, 10)]
    # An impossible date is skipped, not fatal.
    assert extras._find_dates("31 february 2027", today) == []
    assert extras._find_dates("no date here", today) == []


def test_days_until_arithmetic() -> None:
    today = datetime.date(2026, 11, 30)
    assert extras.days_until(datetime.date(2026, 12, 25), today) == 25
    assert extras.days_until(datetime.date(2026, 11, 30), today) == 0
    assert extras.days_until(datetime.date(2026, 11, 1), today) == -29


def test_days_until_handler() -> None:
    today = datetime.date.today()
    ctx = FakeCtx()
    extras.days_until_cmd(ctx, "how many days until 25 december")
    target = extras.parse_date("25 december", today=today)
    delta = (target - today).days
    if delta == 0:
        assert _said(ctx) == "That is today!"
    elif delta > 0:
        assert _said(ctx) == (
            f"There are {delta} days left until {target.strftime('%d %B %Y')}.")
    else:
        assert f"{-delta} days ago" in _said(ctx)
    ctx = FakeCtx()
    extras.days_until_cmd(ctx, "days between 1 jan and 1 feb")
    assert "31 days between" in _said(ctx)
    ctx = FakeCtx()
    extras.days_until_cmd(ctx, "how many days until 1 january 2020")
    assert "days ago" in _said(ctx)
    ctx = FakeCtx()
    extras.days_until_cmd(ctx, "how many days until tomorrow")
    assert "1 days left" in _said(ctx)
    ctx = FakeCtx()
    extras.days_until_cmd(ctx, "days until blah")
    assert "how many days until 25 december" in _said(ctx)


def test_find_city_longest_match() -> None:
    assert extras.find_city("time in new york") == "new york"
    assert extras.find_city("time in delhi") == "delhi"
    assert extras.find_city("time in atlantis") is None
    assert extras.find_city("time in new delhi") == "new delhi"


def test_time_in_city_zones_dst() -> None:
    now = datetime.datetime(2026, 11, 30, 12, 0, tzinfo=datetime.timezone.utc)
    london = extras.time_in_city("london", now)
    assert london.hour == 12  # GMT in November
    assert london.utcoffset() == datetime.timedelta(0)
    kolkata = extras.time_in_city("delhi", now)
    assert (kolkata.hour, kolkata.minute) == (17, 30)
    new_york = extras.time_in_city("new york", now)
    assert new_york.hour == 7  # EST (UTC-5) in November
    sydney = extras.time_in_city("sydney", now)
    assert sydney.hour == 23  # AEDT (UTC+11) in November
    assert extras.time_in_city("atlantis", now) is None


def test_time_in_city_handler() -> None:
    ctx = FakeCtx()
    extras.time_in_city_cmd(ctx, "time in london")
    assert "London" in _said(ctx) and "it is" in _said(ctx)
    ctx = FakeCtx()
    extras.time_in_city_cmd(ctx, "time in atlantis")
    assert _said(ctx) == "Sorry, I do not know the time zone for atlantis."
    ctx = FakeCtx()
    extras.time_in_city_cmd(ctx, "time in")
    assert "do not know the time zone" in _said(ctx)


# ------------------------------------------------------------- BMI

def test_bmi_values_and_categories() -> None:
    assert extras.bmi(70, 1.75) == pytest.approx(22.857, abs=0.01)
    assert extras.bmi(70, 0) is None
    assert extras.bmi(0, 1.75) is None
    assert extras.bmi_category(17.0) == "underweight"
    assert extras.bmi_category(18.5) == "normal"
    assert extras.bmi_category(24.9) == "normal"
    assert extras.bmi_category(25.0) == "overweight"
    assert extras.bmi_category(29.9) == "overweight"
    assert extras.bmi_category(30.0) == "obese"


def test_parse_bmi_forms() -> None:
    assert extras._parse_bmi("bmi 70 kg 175 cm") == (70.0, 1.75)
    assert extras._parse_bmi("bmi 70 1.75") == (70.0, 1.75)
    weight, height = extras._parse_bmi("bmi 70 kg 5 feet 6 inches")
    assert weight == 70.0 and height == pytest.approx(1.6764, abs=0.001)
    weight, height = extras._parse_bmi("bmi 150 lb 70 inches")
    assert weight == pytest.approx(68.04, abs=0.01)
    assert height == pytest.approx(1.778, abs=0.001)
    assert extras._parse_bmi("bmi 70") is None
    assert extras._parse_bmi("bmi") is None


def test_bmi_handler() -> None:
    ctx = FakeCtx()
    extras.bmi_cmd(ctx, "bmi 70 kg 175 cm")
    assert _said(ctx) == "Your BMI is 22.9 — normal."
    ctx = FakeCtx()
    extras.bmi_cmd(ctx, "bmi 50 kg 175 cm")
    assert "underweight" in _said(ctx)
    ctx = FakeCtx()
    extras.bmi_cmd(ctx, "bmi 70")
    assert "BMI 70 kg 175 cm" in _said(ctx)


# ------------------------------------------------------------- words / numbers

def test_is_palindrome() -> None:
    assert extras.is_palindrome("madam")
    assert extras.is_palindrome("Madam")
    assert extras.is_palindrome("A man, a plan, a canal: Panama")
    assert extras.is_palindrome("121")
    assert extras.is_palindrome("a")
    assert not extras.is_palindrome("hello")
    assert not extras.is_palindrome("")
    assert not extras.is_palindrome("  ")


def test_palindrome_handler_and_wiki_delegation(monkeypatch) -> None:
    ctx = FakeCtx()
    extras.palindrome_cmd(ctx, "palindrome madam")
    assert _said(ctx) == "madam is a palindrome."
    ctx = FakeCtx()
    extras.palindrome_cmd(ctx, "palindrome hello")
    assert _said(ctx) == "hello is not a palindrome."
    ctx = FakeCtx()
    extras.palindrome_cmd(ctx, "palindrome")
    assert "palindrome madam" in _said(ctx)
    # A definition question goes to Wikipedia. The lookup is stubbed
    # (see _stub_wiki_lookup) so the test is deterministic: with the
    # lookup failing, the handler says plainly it found nothing —
    # never a fake answer.
    _stub_wiki_lookup(monkeypatch, None)
    ctx = FakeCtx()
    extras.palindrome_cmd(ctx, "what is a palindrome")
    assert "a palindrome" in _said(ctx)
    assert "could not find anything" in _said(ctx)
    # And when the lookup succeeds, the summary is what is said.
    _stub_wiki_lookup(monkeypatch, "A palindrome reads the same backwards.")
    ctx = FakeCtx()
    extras.palindrome_cmd(ctx, "what is a palindrome")
    assert _said(ctx) == "A palindrome reads the same backwards."


def test_count_words() -> None:
    assert extras.count_words("hello world") == (2, 11)
    assert extras.count_words("hello") == (1, 5)
    assert extras.count_words("") == (0, 0)
    assert extras.count_words("  one   two  ") == (2, 13)


def test_word_count_handler() -> None:
    ctx = FakeCtx()
    extras.word_count_cmd(ctx, "word count hello world")
    assert _said(ctx) == '"hello world" has 2 words and 11 characters.'
    ctx = FakeCtx()
    extras.word_count_cmd(ctx, "word count hello")
    assert _said(ctx) == '"hello" has 1 word and 5 characters.'
    ctx = FakeCtx()
    extras.word_count_cmd(ctx, "word count india")
    # Regression: stripping "in" must not mangle "india" into "dia".
    assert _said(ctx) == '"india" has 1 word and 5 characters.'
    ctx = FakeCtx()
    extras.word_count_cmd(ctx, "word count")
    assert "word count hello world" in _said(ctx)


def test_is_even_and_handler() -> None:
    assert extras.is_even(42) and extras.is_even(0) and extras.is_even(-4)
    assert not extras.is_even(7) and not extras.is_even(-3)
    ctx = FakeCtx()
    extras.even_odd_cmd(ctx, "42 even or odd")
    assert _said(ctx) == "42 is even."
    ctx = FakeCtx()
    extras.even_odd_cmd(ctx, "7 even or odd")
    assert _said(ctx) == "7 is odd."
    ctx = FakeCtx()
    extras.even_odd_cmd(ctx, "even or odd")
    assert "42 even or odd" in _said(ctx)


def test_is_prime() -> None:
    for prime in (2, 3, 5, 17, 97, 999983):
        assert extras.is_prime(prime), prime
    for composite in (0, 1, -7, 4, 9, 100, 999984):
        assert not extras.is_prime(composite), composite


def test_prime_handler() -> None:
    ctx = FakeCtx()
    extras.prime_cmd(ctx, "is 17 a prime number")
    assert _said(ctx) == "17 is a prime number."
    ctx = FakeCtx()
    extras.prime_cmd(ctx, "is 18 a prime number")
    assert _said(ctx) == "18 is not a prime number."
    ctx = FakeCtx()
    extras.prime_cmd(ctx, "is 9999999999999 a prime number")
    assert "too big" in _said(ctx)
    ctx = FakeCtx()
    extras.prime_cmd(ctx, "prime number")
    assert "is 17 a prime number" in _said(ctx)


# ------------------------------------------------------------- money

def test_interest_math() -> None:
    assert extras.simple_interest(10000, 5, 2) == (1000.0, 11000.0)
    interest, total = extras.compound_interest(10000, 5, 2)
    assert interest == pytest.approx(1025.0)
    assert total == pytest.approx(11025.0)
    assert extras.simple_interest(10000, 0, 2) == (0.0, 10000.0)


def test_interest_handler() -> None:
    ctx = FakeCtx()
    extras.interest_cmd(ctx, "simple interest 10000 at 5 percent for 2 years")
    assert _said(ctx) == "Simple interest is 1,000. Total amount: 11,000."
    ctx = FakeCtx()
    extras.interest_cmd(ctx, "compound interest 10000 at 5 percent for 2 years")
    assert _said(ctx) == "Compound interest is 1,025. Total amount: 11,025."
    ctx = FakeCtx()
    extras.interest_cmd(ctx, "simple interest 10000")
    assert "simple interest 10000" in _said(ctx)


def test_emi_math() -> None:
    payment, interest, total = extras.emi(500000, 10, 60)
    assert payment == pytest.approx(10623.53, abs=0.5)
    assert total == pytest.approx(payment * 60, abs=0.01)
    assert interest == pytest.approx(total - 500000, abs=0.01)
    # Zero interest is a plain split.
    assert extras.emi(120000, 0, 12) == (10000.0, 0.0, 120000.0)
    with pytest.raises(ValueError):
        extras.emi(1000, 10, 0)


def test_emi_handler() -> None:
    ctx = FakeCtx()
    extras.emi_cmd(ctx, "emi 500000 at 10 percent for 5 years")
    assert "EMI is 10,623" in _said(ctx)
    assert "Total interest:" in _said(ctx)
    ctx = FakeCtx()
    extras.emi_cmd(ctx, "emi 120000 at 0 percent for 1 year")
    assert _said(ctx).startswith("EMI is 10,000 per month.")
    ctx = FakeCtx()
    extras.emi_cmd(ctx, "emi 500000")
    assert "EMI 500000" in _said(ctx)


def test_percentage_math() -> None:
    assert extras.percent_of(20, 500) == 100.0
    assert extras.what_percent(50, 200) == 25.0
    assert extras.what_percent(5, 0) is None
    assert extras.percent_change(100, 120) == 20.0
    assert extras.percent_change(200, 150) == -25.0
    assert extras.percent_change(0, 50) is None


def test_percentage_handler() -> None:
    ctx = FakeCtx()
    extras.percentage_cmd(ctx, "20 percent of 500")
    assert _said(ctx) == "20 percent of 500 is 100."
    ctx = FakeCtx()
    extras.percentage_cmd(ctx, "50 is what percent of 200")
    assert _said(ctx) == "50 is 25 percent of 200."
    ctx = FakeCtx()
    extras.percentage_cmd(ctx, "what percent is 50 of 200")
    assert _said(ctx) == "50 is 25 percent of 200."
    ctx = FakeCtx()
    extras.percentage_cmd(ctx, "percent increase from 100 to 120")
    assert _said(ctx) == "From 100 to 120 is a 20 percent increase."
    ctx = FakeCtx()
    extras.percentage_cmd(ctx, "percent decrease from 200 to 150")
    assert _said(ctx) == "From 200 to 150 is a 25 percent decrease."
    ctx = FakeCtx()
    extras.percentage_cmd(ctx, "what percent is 5 of 0")
    assert "20 percent of 500" in _said(ctx)
    ctx = FakeCtx()
    extras.percentage_cmd(ctx, "percent")
    assert "20 percent of 500" in _said(ctx)


# ------------------------------------------------------------- age / dates

def test_age_on() -> None:
    assert extras.age_on(
        datetime.date(2010, 8, 15), datetime.date(2026, 11, 30)) == (16, 3, 15)
    assert extras.age_on(
        datetime.date(2026, 11, 30), datetime.date(2026, 11, 30)) == (0, 0, 0)
    # Leap-day birthday.
    assert extras.age_on(
        datetime.date(2024, 2, 29), datetime.date(2026, 11, 30)) == (2, 9, 1)
    # Day borrowing: born on the 31st, today is the 30th.
    assert extras.age_on(
        datetime.date(2020, 1, 31), datetime.date(2026, 11, 30)) == (6, 9, 30)


def test_age_handler() -> None:
    today = datetime.date.today()
    born = datetime.date(2010, 8, 15)
    years, months, days = extras.age_on(born, today)
    ctx = FakeCtx()
    extras.age_cmd(ctx, "how old am i born 15 august 2010")
    assert _said(ctx) == (
        f"Age is {years} years, {months} months and {days} days.")
    ctx = FakeCtx()
    extras.age_cmd(ctx, "how old am i")
    assert "how old am I born 15 August 2010" in _said(ctx)
    ctx = FakeCtx()
    extras.age_cmd(ctx, "how old am i born 15 august 2099")
    assert _said(ctx) == "That date is in the future."


def test_temperature_math_and_handler() -> None:
    assert extras.convert_temperature(0, "celsius", "fahrenheit") == 32.0
    assert extras.convert_temperature(100, "celsius", "fahrenheit") == 212.0
    assert extras.convert_temperature(32, "f", "c") == 0.0
    assert extras.convert_temperature(0, "celsius", "kelvin") == 273.15
    assert extras.convert_temperature(-40, "celsius", "fahrenheit") == -40.0
    ctx = FakeCtx()
    extras.temperature_cmd(ctx, "30 celsius to fahrenheit")
    assert _said(ctx) == "30 celsius is 86 fahrenheit."
    ctx = FakeCtx()
    extras.temperature_cmd(ctx, "100 celsius to kelvin")
    assert _said(ctx) == "100 celsius is 373.15 kelvin."
    ctx = FakeCtx()
    extras.temperature_cmd(ctx, "temperature")
    assert "30 celsius to fahrenheit" in _said(ctx)


# ------------------------------------------------------------- ascii / calendar

def test_ascii_helpers() -> None:
    assert extras.ascii_code("A") == 65
    assert extras.ascii_code("a") == 97
    assert extras.ascii_code(" ") == 32
    assert extras.ascii_code("~") == 126
    assert extras.ascii_code("ab") is None
    assert extras.ascii_code("") is None
    assert extras.char_from_code(65) == "A"
    assert extras.char_from_code(32) == " "
    assert extras.char_from_code(31) is None
    assert extras.char_from_code(127) is None


def test_ascii_handler(monkeypatch) -> None:
    ctx = FakeCtx()
    extras.ascii_cmd(ctx, "ascii of a")
    assert _said(ctx) == "The ASCII code of a is 97."
    ctx = FakeCtx()
    extras.ascii_cmd(ctx, "ascii 65")
    assert _said(ctx) == "Character 65 is A."
    ctx = FakeCtx()
    extras.ascii_cmd(ctx, "ascii 200")
    assert "32 to 126" in _said(ctx)
    ctx = FakeCtx()
    extras.ascii_cmd(ctx, "ascii")
    assert "ASCII of A" in _said(ctx)
    # "what is ascii" is a definition question for Wikipedia — same
    # stubbed lookup as the palindrome test (see _stub_wiki_lookup).
    _stub_wiki_lookup(monkeypatch, None)
    ctx = FakeCtx()
    extras.ascii_cmd(ctx, "what is ascii")
    assert "could not find anything" in _said(ctx)
    _stub_wiki_lookup(monkeypatch, "ASCII is a character encoding.")
    ctx = FakeCtx()
    extras.ascii_cmd(ctx, "what is ascii")
    assert _said(ctx) == "ASCII is a character encoding."


def test_is_leap_year() -> None:
    assert extras.is_leap_year(2028)
    assert extras.is_leap_year(2024)
    assert extras.is_leap_year(2000)
    assert not extras.is_leap_year(1900)
    assert not extras.is_leap_year(2100)
    assert not extras.is_leap_year(2026)


def test_leap_year_handler() -> None:
    ctx = FakeCtx()
    extras.leap_year_cmd(ctx, "is 2028 a leap year")
    assert _said(ctx) == "2028 is a leap year."
    ctx = FakeCtx()
    extras.leap_year_cmd(ctx, "is 1900 a leap year")
    assert _said(ctx) == "1900 is not a leap year."
    ctx = FakeCtx()
    extras.leap_year_cmd(ctx, "leap year")
    assert "is 2028 a leap year" in _said(ctx)


def test_days_in_month() -> None:
    assert extras.days_in_month(2028, 2) == 29
    assert extras.days_in_month(2026, 2) == 28
    assert extras.days_in_month(2026, 4) == 30
    assert extras.days_in_month(2026, 1) == 31
    assert extras.days_in_month(2026, 13) is None


def test_days_in_month_handler() -> None:
    ctx = FakeCtx()
    extras.days_in_month_cmd(ctx, "how many days in february 2028")
    assert _said(ctx) == "February 2028 has 29 days."
    ctx = FakeCtx()
    extras.days_in_month_cmd(ctx, "how many days in february 2026")
    assert _said(ctx) == "February 2026 has 28 days."
    ctx = FakeCtx()
    extras.days_in_month_cmd(ctx, "how many days in april")
    assert "April" in _said(ctx) and "30 days" in _said(ctx)
    ctx = FakeCtx()
    extras.days_in_month_cmd(ctx, "how many days in blah")
    assert "how many days in February 2028" in _said(ctx)


def test_power_helpers() -> None:
    assert extras.square(12) == 144
    assert extras.cube(5) == 125
    assert extras.sqrt(144) == 12.0
    assert extras.sqrt(-9) is None
    assert extras.cbrt(27) == pytest.approx(3.0)
    assert extras.cbrt(-8) == pytest.approx(-2.0)


def test_power_handler() -> None:
    ctx = FakeCtx()
    extras.power_cmd(ctx, "square of 12")
    assert _said(ctx) == "Square of 12 is 144."
    ctx = FakeCtx()
    extras.power_cmd(ctx, "cube of 5")
    assert _said(ctx) == "Cube of 5 is 125."
    ctx = FakeCtx()
    extras.power_cmd(ctx, "square root of 144")
    assert _said(ctx) == "Square root of 144 is 12."
    ctx = FakeCtx()
    extras.power_cmd(ctx, "cube root of 27")
    assert _said(ctx) == "Cube root of 27 is 3."
    ctx = FakeCtx()
    extras.power_cmd(ctx, "square root of -9")
    assert _said(ctx) == "A negative number has no real square root."
    ctx = FakeCtx()
    extras.power_cmd(ctx, "square root")
    assert "square root of 144" in _said(ctx)


def test_tip_math_and_handler() -> None:
    assert extras.tip(500, 15) == (75.0, 575.0)
    assert extras.tip(500, 0) == (0.0, 500.0)
    ctx = FakeCtx()
    extras.tip_cmd(ctx, "tip 15 percent on 500")
    assert _said(ctx) == "Tip is 75. Total: 575."
    ctx = FakeCtx()
    extras.tip_cmd(ctx, "tip 500 15")
    assert _said(ctx) == "Tip is 75. Total: 575."
    ctx = FakeCtx()
    extras.tip_cmd(ctx, "tip")
    assert "tip 15 percent on 500" in _said(ctx)


def test_weekday_handler() -> None:
    target = datetime.date(2027, 8, 15)
    ctx = FakeCtx()
    extras.weekday_cmd(ctx, "what day is 15 august 2027")
    assert _said(ctx) == (
        f"15 August 2027 is a {target.strftime('%A')}.")
    ctx = FakeCtx()
    extras.weekday_cmd(ctx, "what day")
    assert "what day is 15 August 2027" in _said(ctx)


# ------------------------------------------------------------- parsing utils

def test_numbers_and_fmt_and_strip() -> None:
    assert extras._numbers("emi 500,000 10 percent") == [500000.0, 10.0]
    assert extras._numbers("no numbers") == []
    assert extras._first_int("square root of -9") == -9
    assert extras._first_int("nothing") is None
    assert extras._fmt(86.0) == "86"
    assert extras._fmt(1234.5) == "1,234.5"
    assert extras._fmt(1000.0) == "1,000"
    assert extras._strip_triggers(
        "word count india", "word count", "in") == "india"
    assert extras._strip_triggers(
        "pick between tea and coffee", "pick between") == "tea and coffee"


# ------------------------------------------------------------- laptop routing

def test_extras_registered_once_and_all_described() -> None:
    from peter import skills

    names = [e["handler"].__name__ for e in skills.COMMANDS]
    assert len(names) == len(set(names)), "duplicate handler in registry"
    assert len(extras.EXTRA_COMMANDS) + len(extras._PRIORITY_COMMANDS) == 25
    for entry in extras.EXTRA_COMMANDS + extras._PRIORITY_COMMANDS:
        assert entry["description"], entry["keywords"]
    # Priority handlers really are ahead of the "stop" / "time" handlers
    # they must beat (whatever else the registry holds around them).
    order = [e["handler"].__name__ for e in skills.COMMANDS]
    for name in ("random_choice_cmd", "stopwatch_cmd", "time_in_city_cmd",
                 "palindrome_cmd", "word_count_cmd", "ascii_cmd"):
        assert name in order
        assert order.index(name) < order.index("stop")
        assert order.index(name) < order.index("tell_time")


def test_laptop_routing_table() -> None:
    from peter import skills

    cases = {
        "stopwatch": "stopwatch_cmd",
        "start stopwatch": "stopwatch_cmd",
        "time in london": "time_in_city_cmd",
        "generate password": "password_generator",
        "flip a coin": "coin_flip",
        "roll 3 dice": "dice_roll",
        "random number between 1 and 100": "random_number_cmd",
        "pick between tea and coffee": "random_choice_cmd",
        "tell me a fact": "random_fact_cmd",
        "how many days until 25 december": "days_until_cmd",
        "days between 1 jan and 1 feb": "days_until_cmd",
        "bmi 70 kg 175 cm": "bmi_cmd",
        "palindrome madam": "palindrome_cmd",
        "word count hello world": "word_count_cmd",
        "42 even or odd": "even_odd_cmd",
        "is 17 a prime number": "prime_cmd",
        "simple interest 10000 at 5 percent for 2 years": "interest_cmd",
        "emi 500000 at 10 percent for 5 years": "emi_cmd",
        "20 percent of 500": "percentage_cmd",
        "how old am i born 15 august 2010": "age_cmd",
        "30 celsius to fahrenheit": "temperature_cmd",
        "ascii of a": "ascii_cmd",
        "is 2028 a leap year": "leap_year_cmd",
        "how many days in february 2028": "days_in_month_cmd",
        "square root of 144": "power_cmd",
        "tip 15 percent on 500": "tip_cmd",
        "what day is 15 august 2027": "weekday_cmd",
        # Existing skills still win where they should.
        "what is the time": "tell_time",
        "stop": "stop",
        "what day is it": "tell_date",
        "remind me every day at 7 am to study": "schedule_reminder",
        "what is a palindrome": "palindrome_cmd",  # delegates to wiki
    }
    for query, want in cases.items():
        handler = skills.find_handler(query)
        assert handler is not None, query
        assert handler.__name__ == want, (query, handler.__name__)


def test_extras_find_handler_for_calculate_routing() -> None:
    assert extras.find_handler(
        "calculate tip 15 percent on 500").__name__ == "tip_cmd"
    assert extras.find_handler(
        "calculate emi 500000 10 percent 5 years").__name__ == "emi_cmd"
    assert extras.find_handler(
        "calculate bmi 70 175").__name__ == "bmi_cmd"
    assert extras.find_handler("calculate 45 * 12") is None
    assert extras.find_handler("calculate square root of 144").__name__ == (
        "power_cmd")


# ------------------------------------------------------------- laptop robustness

def test_safe_calculate_divide_by_zero_is_value_error() -> None:
    # Found already fixed on disk (utils normalises it); this locks it in.
    with pytest.raises(ValueError):
        safe_calculate("1/0")
    with pytest.raises(ValueError):
        safe_calculate("10 % 0")
    with pytest.raises(ValueError):
        safe_calculate("9**9**9")
    with pytest.raises(ValueError):
        safe_calculate("1" * 101)
    assert safe_calculate("5/2") == 2.5


def test_assistant_handles_empty_and_unknown_gracefully(tmp_path, capsys) -> None:
    # LLM off: with the on-device model present, unknown input gets
    # a model answer instead of the recovery reply this test checks.
    config = Config.load(None)
    config.llm_enabled = False
    assistant = Assistant(config, project_root=str(tmp_path),
                          text_mode=True)
    assistant.handle("")
    assistant.handle("   ")
    assistant.handle("blablabla nothing")
    out = capsys.readouterr().out
    assert "did not understand" in out or "Did you mean" in out


def test_assistant_calculate_divide_by_zero(tmp_path, capsys) -> None:
    assistant = Assistant(Config.load(None), project_root=str(tmp_path),
                          text_mode=True)
    assistant.handle("calculate 1/0")  # must not raise / kill the loop
    out = capsys.readouterr().out
    assert "could not calculate" in out
    assistant.handle("calculate 45 * 12")
    assert "540" in capsys.readouterr().out


def test_assistant_calculate_routing_to_extras(tmp_path, capsys) -> None:
    extras._STOPWATCH.reset()  # bare "stopwatch" must hit the how-reply
    assistant = Assistant(Config.load(None), project_root=str(tmp_path),
                          text_mode=True)
    assistant.handle("calculate tip 15 percent on 500")
    assert "Tip is 75" in capsys.readouterr().out
    assistant.handle("calculate emi 500000 at 10 percent for 5 years")
    assert "EMI is 10,623" in capsys.readouterr().out
    assistant.handle("time in london")
    assert "London" in capsys.readouterr().out
    assistant.handle("stopwatch")
    assert "start stopwatch" in capsys.readouterr().out
    assistant.handle("flip a coin")
    out = capsys.readouterr().out
    assert "Heads!" in out or "Tails!" in out


def test_say_private_never_logs_or_grounds(tmp_path, caplog) -> None:
    assistant = Assistant(Config.load(None), project_root=str(tmp_path),
                          text_mode=True)
    with caplog.at_level(logging.INFO, logger="peter.assistant"):
        assistant.say_private("my-secret-xyz-123")
        assistant.say("hello there")
    assert "my-secret-xyz-123" not in caplog.text
    texts = [turn["text"] for turn in assistant.context.turns]
    assert not any("my-secret-xyz-123" in turn for turn in texts)
    assert any("hello there" in turn for turn in texts)


def test_hindi_replies_for_extras() -> None:
    ctx = FakeCtx(lang="hi")
    extras.even_odd_cmd(ctx, "42 even or odd")
    assert _said(ctx) == "42 सम है।"
    ctx = FakeCtx(lang="hi")
    extras.prime_cmd(ctx, "is 17 a prime number")
    assert _said(ctx) == "17 एक अभाज्य संख्या है।"
    ctx = FakeCtx(lang="bho")
    extras.coin_flip(ctx, "flip a coin")
    assert _said(ctx) in ("Chit!", "Pat!")
    ctx = FakeCtx(lang="bho")
    extras.leap_year_cmd(ctx, "is 2028 a leap year")
    assert _said(ctx) == "2028 leap saal ba."


# ------------------------------------------------------------- android parity

def test_android_routing_table() -> None:
    cases = {
        "stopwatch": "stopwatch_cmd",
        "time in london": "time_in_city_cmd",
        "generate password": "password_generator",
        "flip a coin": "coin_flip",
        "roll 3 dice": "dice_roll",
        "random number between 1 and 100": "random_number_cmd",
        "pick between tea and coffee": "random_choice_cmd",
        "tell me a fact": "random_fact_cmd",
        "how many days until 25 december": "days_until_cmd",
        "bmi 70 kg 175 cm": "bmi_cmd",
        "palindrome madam": "palindrome_cmd",
        "word count hello world": "word_count_cmd",
        "42 even or odd": "even_odd_cmd",
        "is 17 a prime number": "prime_cmd",
        "simple interest 10000 at 5 percent for 2 years": "interest_cmd",
        "emi 500000 at 10 percent for 5 years": "emi_cmd",
        "20 percent of 500": "percentage_cmd",
        "how old am i born 15 august 2010": "age_cmd",
        "30 celsius to fahrenheit": "temperature_cmd",
        "ascii of a": "ascii_cmd",
        "is 2028 a leap year": "leap_year_cmd",
        "how many days in february 2028": "days_in_month_cmd",
        "square root of 144": "power_cmd",
        "tip 15 percent on 500": "tip_cmd",
        "what day is 15 august 2027": "weekday_cmd",
        # Existing phone skills still win where they should.
        "what is the time": "tell_time",
        "stop": "stop",
        "what day is it": "tell_date",
        "check my password strength hunter2": "password_check",
        "remind me every day at 7 am to study": "schedule_reminder",
    }
    for query, want in cases.items():
        handler = ja.find_handler(query)
        assert handler is not None, query
        assert handler.__name__ == want, (query, handler.__name__)


def test_android_extras_registered_once() -> None:
    names = [e["handler"].__name__ for e in ja.COMMANDS]
    assert len(names) == len(set(names)), "duplicate handler in registry"
    assert len(ja.EXTRA_COMMANDS) + len(ja._PRIORITY_COMMANDS) == 25
    for entry in ja.EXTRA_COMMANDS + ja._PRIORITY_COMMANDS:
        assert entry["description"], entry["keywords"]


def test_android_safe_calculate_divide_by_zero() -> None:
    with pytest.raises(ValueError):
        ja.safe_calculate("1/0")
    with pytest.raises(ValueError):
        ja.safe_calculate("10 % 0")
    with pytest.raises(ValueError):
        ja.safe_calculate("9**9**9")
    with pytest.raises(ValueError):
        ja.safe_calculate("1" * 101)
    assert ja.safe_calculate("5/2") == 2.5


def test_android_pure_helpers_match_laptop() -> None:
    assert ja.generate_password(12, rng=random.Random(7)) == (
        extras.generate_password(12, rng=random.Random(7)))
    assert ja.is_prime(97) and not ja.is_prime(100)
    assert ja.is_palindrome("madam") and not ja.is_palindrome("hello")
    assert ja.bmi(70, 1.75) == pytest.approx(22.857, abs=0.01)
    assert ja.emi(500000, 10, 60)[0] == pytest.approx(10623.53, abs=0.5)
    assert ja.simple_interest(10000, 5, 2) == (1000.0, 11000.0)
    assert ja.convert_temperature(0, "celsius", "fahrenheit") == 32.0
    assert ja.days_in_month(2028, 2) == 29
    assert ja.is_leap_year(2028) and not ja.is_leap_year(1900)
    assert ja.sqrt(144) == 12.0 and ja.sqrt(-9) is None
    assert ja.cbrt(-8) == pytest.approx(-2.0)
    assert ja.tip(500, 15) == (75.0, 575.0)
    assert ja.age_on(
        datetime.date(2010, 8, 15),
        datetime.date(2026, 11, 30)) == (16, 3, 15)
    assert ja.count_words("hello world") == (2, 11)
    assert ja.ascii_code("A") == 65
    assert ja.char_from_code(65) == "A"


def test_android_handlers_spot_check() -> None:
    ctx = AndroidFakeCtx()
    ja.bmi_cmd(ctx, "bmi 70 kg 175 cm")
    assert _said(ctx) == "Your BMI is 22.9 — normal."
    ctx = AndroidFakeCtx()
    ja.percentage_cmd(ctx, "20 percent of 500")
    assert _said(ctx) == "20 percent of 500 is 100."
    ctx = AndroidFakeCtx()
    ja.emi_cmd(ctx, "emi 500000 at 10 percent for 5 years")
    assert "EMI is 10,623" in _said(ctx)
    ctx = AndroidFakeCtx()
    ja.temperature_cmd(ctx, "30 celsius to fahrenheit")
    assert _said(ctx) == "30 celsius is 86 fahrenheit."
    ctx = AndroidFakeCtx()
    ja.tip_cmd(ctx, "tip 15 percent on 500")
    assert _said(ctx) == "Tip is 75. Total: 575."
    ctx = AndroidFakeCtx()
    ja.power_cmd(ctx, "square root of 144")
    assert _said(ctx) == "Square root of 144 is 12."
    ctx = AndroidFakeCtx()
    ja.leap_year_cmd(ctx, "is 2028 a leap year")
    assert _said(ctx) == "2028 is a leap year."
    ctx = AndroidFakeCtx()
    ja.days_in_month_cmd(ctx, "how many days in february 2028")
    assert _said(ctx) == "February 2028 has 29 days."
    ctx = AndroidFakeCtx()
    ja.ascii_cmd(ctx, "ascii of a")
    assert _said(ctx) == "The ASCII code of a is 97."
    ctx = AndroidFakeCtx()
    ja.even_odd_cmd(ctx, "42 even or odd")
    assert _said(ctx) == "42 is even."
    ctx = AndroidFakeCtx()
    ja.prime_cmd(ctx, "is 17 a prime number")
    assert _said(ctx) == "17 is a prime number."
    ctx = AndroidFakeCtx()
    ja.palindrome_cmd(ctx, "palindrome madam")
    assert _said(ctx) == "madam is a palindrome."
    ctx = AndroidFakeCtx()
    ja.word_count_cmd(ctx, "word count hello world")
    assert _said(ctx) == '"hello world" has 2 words and 11 characters.'
    ctx = AndroidFakeCtx()
    ja.random_fact_cmd(ctx, "tell me a fact")
    said = _said(ctx)
    assert said.startswith("Here is a fact: ")
    assert said[len("Here is a fact: "):] in ja.FACTS
    ctx = AndroidFakeCtx()
    ja.time_in_city_cmd(ctx, "time in london")
    assert "London" in _said(ctx)
    ctx = AndroidFakeCtx()
    ja.time_in_city_cmd(ctx, "time in atlantis")
    assert _said(ctx) == "Sorry, I do not know the time zone for atlantis."
    target = datetime.date(2027, 8, 15)
    ctx = AndroidFakeCtx()
    ja.weekday_cmd(ctx, "what day is 15 august 2027")
    assert _said(ctx) == f"15 August 2027 is a {target.strftime('%A')}."


def test_android_password_handler_private_path() -> None:
    ctx = AndroidPrivateFakeCtx()
    ja.password_generator(ctx, "generate password")
    assert len(ctx.said) == 1
    assert "12-character" in ctx.said[0]
    assert len(ctx.private) == 1
    assert len(ctx.private[0]) == 12
    ctx = AndroidFakeCtx()
    ja.password_generator(ctx, "generate password 16")
    assert len(ctx.said) == 2 and len(ctx.said[1]) == 16


def test_android_stopwatch_handler_flow() -> None:
    ja._EXTRA_STOPWATCH.reset()
    ctx = AndroidFakeCtx()
    ja.stopwatch_cmd(ctx, "start stopwatch")
    assert _said(ctx) == "Stopwatch started."
    ctx = AndroidFakeCtx()
    ja.stopwatch_cmd(ctx, "stop stopwatch")
    assert _said(ctx).startswith("Stopwatch stopped at ")
    ctx = AndroidFakeCtx()
    ja.stopwatch_cmd(ctx, "reset stopwatch")
    assert _said(ctx) == "Stopwatch reset."
    ja._EXTRA_STOPWATCH.reset()


def test_android_assistant_calculate_routing(monkeypatch, tmp_path, capsys) -> None:
    ja._EXTRA_STOPWATCH.reset()  # bare "stopwatch" must hit the how-reply
    monkeypatch.setattr(ja, "HISTORY_PATH", str(tmp_path / "history.json"))
    assistant = ja.AndroidAssistant(text_mode=True, lang="en")
    assistant.handle("calculate 1/0")  # must not raise / kill the loop
    assert "could not calculate" in capsys.readouterr().out
    assistant.handle("calculate tip 15 percent on 500")
    assert "Tip is 75" in capsys.readouterr().out
    assistant.handle("calculate 45 * 12")
    assert "540" in capsys.readouterr().out
    assistant.handle("stopwatch")
    assert "start stopwatch" in capsys.readouterr().out
