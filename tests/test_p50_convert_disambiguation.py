"""Unit-vs-currency disambiguation in convert (PETER 5.0, Phase 3, task 3.3).

"convirt 5 kilometers to miles" was misread as currency: "myles" was
parsed as the code MYL and "kilometrs" as MIL. When either side of a
conversion is a near-miss of a unit name, the handler must say it
cannot convert — never fall through to a currency fetch for a bogus
code. Exact units and real currency codes keep their old behaviour.
"""

import json

import pytest

from peter import skills
from peter.strings import get


class _Ctx:
    lang = "en"

    def t(self, key, **kwargs):
        return get(key, "en", **kwargs)

    def say(self, text):
        self.said.append(text)


@pytest.fixture
def ctx():
    c = _Ctx()
    c.said = []
    return c


class _FakeRatesResponse:
    """Minimal urlopen response carrying a rates payload."""

    def __init__(self, rates):
        self._data = json.dumps({"rates": rates}).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self._data


def _install_rates(monkeypatch, rates):
    calls = []

    def fake_urlopen(url, timeout=10):
        calls.append(url)
        return _FakeRatesResponse(rates)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    return calls


def test_misspelled_target_unit_never_hits_currency(ctx, monkeypatch) -> None:
    calls = _install_rates(monkeypatch, {"INR": 83.5})
    skills.convert(ctx, "convert 5 kilometers to myles")
    assert calls == []
    assert ctx.said == ["Sorry, I cannot convert kilometers to myles."]


def test_misspelled_source_unit_never_hits_currency(ctx, monkeypatch) -> None:
    calls = _install_rates(monkeypatch, {"INR": 83.5})
    skills.convert(ctx, "convert 5 kilometrs to miles")
    assert calls == []
    assert ctx.said == ["Sorry, I cannot convert kilometrs to miles."]


def test_both_units_misspelled(ctx, monkeypatch) -> None:
    calls = _install_rates(monkeypatch, {"INR": 83.5})
    skills.convert(ctx, "convert 5 kilomters to myles")
    assert calls == []
    assert "cannot convert" in ctx.said[0]


def test_exact_units_still_convert_offline(ctx, monkeypatch) -> None:
    calls = _install_rates(monkeypatch, {})
    skills.convert(ctx, "convert 5 km to miles")
    assert calls == []  # no network for exact units
    assert ctx.said == ["5 km is 3.11 miles."]


def test_real_currency_still_converts(ctx, monkeypatch) -> None:
    calls = _install_rates(monkeypatch, {"INR": 83.5})
    skills.convert(ctx, "convert 100 usd to inr")
    assert len(calls) == 1
    assert "USD" in calls[0]
    assert ctx.said == ["100 USD is 8,350.00 INR."]


def test_exact_unit_name_that_is_also_currency(ctx, monkeypatch) -> None:
    # "pounds" is an exact unit, so the guard must not fire — it is
    # a currency conversion (GBP), not a misspelling.
    calls = _install_rates(monkeypatch, {"USD": 1.27})
    skills.convert(ctx, "convert 100 pounds to dollars")
    assert len(calls) == 1
    assert "GBP" in calls[0]
    assert ctx.said == ["100 GBP is 127.00 USD."]


def test_misspelled_unit_short_tokens_fall_through(ctx, monkeypatch) -> None:
    # Tokens under 4 letters are never "misspelled units" — "usd" /
    # "inr" still reach the currency path exactly as before.
    calls = _install_rates(monkeypatch, {"INR": 83.5})
    skills.convert(ctx, "convert 100 usd to inr")
    assert len(calls) == 1
