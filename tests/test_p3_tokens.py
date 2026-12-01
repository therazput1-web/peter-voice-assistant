"""P4.1 P3 item 88 — token usage + monthly API cost controls.

Covers the :class:`peter.tokens.TokenLedger` (record, monthly
totals, cap + alert + enforcement, cost with and without configured
rates), the brain choke-point wrapper (``peter.brain.Brain`` with a
ledger: records the answering provider's reported usage, refuses
when a set cap is exceeded), and the analytics ledger section.

No pricing is invented anywhere here: the cost tests configure
their own rates explicitly, and the no-rates test asserts the cost
is None (unknown, not zero).
"""

import pytest

from peter.analytics import format_analytics, summarize
from peter.brain import Brain
from peter.tokens import TokenLedger, usage_from_provider


@pytest.fixture
def ledger(tmp_path):
    ledger = TokenLedger(db_path=str(tmp_path / "tokens.db"))
    yield ledger
    ledger.close()


# ---------------------------------------------------------------------------
# ledger: recording + monthly totals
# ---------------------------------------------------------------------------

def test_record_and_monthly_totals(ledger) -> None:
    ledger.record("gemini", model="gemini-2.0-flash",
                  prompt_tokens=120, completion_tokens=80)
    ledger.record("gemini", model="gemini-2.0-flash",
                  prompt_tokens=30, completion_tokens=20)
    ledger.record("local", prompt_tokens=None, completion_tokens=None)
    totals = ledger.monthly_totals()
    assert totals["calls"] == 3
    assert totals["prompt_tokens"] == 150
    assert totals["completion_tokens"] == 100
    assert totals["total_tokens"] == 250
    # The local call reported nothing: it contributes 0, and the
    # totals SAY so instead of looking like "no usage".
    assert totals["calls_with_unknown_tokens"] == 1
    assert totals["note"] is not None


def test_record_rejects_negative_counts(ledger) -> None:
    with pytest.raises(ValueError):
        ledger.record("gemini", prompt_tokens=-1)
    with pytest.raises(ValueError):
        ledger.record("gemini", completion_tokens=-5)


def test_usage_from_provider() -> None:
    class _Provider:
        name = "gemini"
        last_usage = {"prompt_tokens": 10, "completion_tokens": 4}

    assert usage_from_provider(_Provider()) == (10, 4)

    class _Silent:
        name = "local"

    assert usage_from_provider(_Silent()) == (None, None)
    assert usage_from_provider(None) == (None, None)
    assert usage_from_provider(object()) == (None, None)


def test_record_from_provider_with_and_without_usage(ledger) -> None:
    class _Reporting:
        name = "gemini"
        last_usage = {"prompt_tokens": 50, "completion_tokens": 25}

    class _Silent:
        name = "local"

    ledger.record_from_provider(_Reporting())
    ledger.record_from_provider(_Silent())
    totals = ledger.monthly_totals()
    assert totals["total_tokens"] == 75
    assert totals["calls_with_unknown_tokens"] == 1


# ---------------------------------------------------------------------------
# ledger: cap, alert, enforcement
# ---------------------------------------------------------------------------

def test_cap_status_no_cap(ledger) -> None:
    ledger.record("gemini", prompt_tokens=10, completion_tokens=5)
    status = ledger.cap_status()
    assert status["cap"] is None
    assert status["exceeded"] is False
    assert status["alert"] is False
    assert status["used"] == 15


def test_cap_alert_and_exceeded(ledger) -> None:
    ledger.set_monthly_cap(100)
    assert ledger.monthly_cap == 100
    ledger.record("gemini", prompt_tokens=50, completion_tokens=29)
    status = ledger.cap_status()
    assert status["used"] == 79
    assert status["alert"] is False  # below 80%
    assert status["exceeded"] is False
    assert status["remaining"] == 21
    ledger.record("gemini", prompt_tokens=1, completion_tokens=0)
    status = ledger.cap_status()
    assert status["used"] == 80
    assert status["alert"] is True  # 80% reached
    assert status["exceeded"] is False
    ledger.record("gemini", prompt_tokens=25, completion_tokens=0)
    status = ledger.cap_status()
    assert status["used"] == 105
    assert status["exceeded"] is True
    assert status["remaining"] == 0


def test_check_before_call(ledger) -> None:
    assert ledger.check_before_call() == (True, "")  # no cap set
    ledger.set_monthly_cap(10)
    assert ledger.check_before_call()[0] is True
    ledger.record("gemini", prompt_tokens=10, completion_tokens=0)
    allowed, reason = ledger.check_before_call()
    assert allowed is False
    assert "cap" in reason.lower()
    # Clearing the cap re-allows calls.
    ledger.set_monthly_cap(None)
    assert ledger.monthly_cap is None
    assert ledger.check_before_call()[0] is True


def test_set_cap_rejects_negative(ledger) -> None:
    with pytest.raises(ValueError):
        ledger.set_monthly_cap(-1)


def test_alert_fraction_validation(ledger) -> None:
    with pytest.raises(ValueError):
        ledger.set_alert_fraction(0.0)
    with pytest.raises(ValueError):
        ledger.set_alert_fraction(1.5)
    ledger.set_alert_fraction(0.5)
    assert ledger.alert_fraction == pytest.approx(0.5)


# ---------------------------------------------------------------------------
# ledger: cost (rates configured only — never invented)
# ---------------------------------------------------------------------------

def test_monthly_cost_without_rates_is_unknown(ledger) -> None:
    ledger.record("gemini", prompt_tokens=1000, completion_tokens=500)
    cost = ledger.monthly_cost()
    assert cost["cost_usd"] is None  # unknown, not zero
    assert cost["priced_tokens"] == 0
    assert cost["unpriced_tokens"] == 1500
    assert cost["unpriced_providers"] == ["gemini"]
    assert cost["note"] is not None


def test_monthly_cost_with_configured_rates(ledger) -> None:
    ledger.set_rates({"gemini": {"prompt_per_1k": 0.10,
                                 "completion_per_1k": 0.40}})
    ledger.record("gemini", prompt_tokens=1000, completion_tokens=500)
    ledger.record("local", prompt_tokens=2000, completion_tokens=1000)
    cost = ledger.monthly_cost()
    # Gemini only: 1.0 * 0.10 + 0.5 * 0.40 = 0.30. Local is free
    # (on-device) but has NO rate configured, so it is unpriced.
    assert cost["cost_usd"] == pytest.approx(0.30)
    assert cost["priced_tokens"] == 1500
    assert cost["unpriced_tokens"] == 3000
    assert cost["unpriced_providers"] == ["local"]


def test_monthly_cost_zero_when_no_calls(ledger) -> None:
    ledger.set_rates({"gemini": {"prompt_per_1k": 0.10,
                                 "completion_per_1k": 0.40}})
    cost = ledger.monthly_cost()
    assert cost["cost_usd"] is None
    assert cost["priced_tokens"] == 0


# ---------------------------------------------------------------------------
# brain choke point: record + enforce
# ---------------------------------------------------------------------------

class _FakeProvider:
    """A provider that answers and reports its usage."""

    def __init__(self, name, answer, prompt_tokens=10,
                 completion_tokens=5):
        self.name = name
        self._answer = answer
        self.last_usage = {"prompt_tokens": prompt_tokens,
                           "completion_tokens": completion_tokens}
        self.calls = 0

    def ask(self, prompt):
        self.calls += 1
        return self._answer


def test_brain_records_reported_usage(ledger) -> None:
    local = _FakeProvider("local", "hello", 40, 12)
    brain = Brain(local=local, token_ledger=ledger)
    assert brain.ask("hi") == "hello"
    assert local.calls == 1
    totals = ledger.monthly_totals()
    assert totals["calls"] == 1
    assert totals["total_tokens"] == 52
    assert totals["calls_with_unknown_tokens"] == 0
    assert brain.last_cap_blocked is False


def test_brain_records_call_without_usage(ledger):
    class _SilentProvider:
        name = "local"

        def ask(self, prompt):
            return "hello"

    brain = Brain(local=_SilentProvider(), token_ledger=ledger)
    assert brain.ask("hi") == "hello"
    totals = ledger.monthly_totals()
    assert totals["calls"] == 1
    assert totals["calls_with_unknown_tokens"] == 1
    assert totals["total_tokens"] == 0


def test_brain_refuses_when_cap_exceeded(ledger) -> None:
    ledger.set_monthly_cap(10)
    ledger.record("gemini", prompt_tokens=10, completion_tokens=0)
    local = _FakeProvider("local", "hello")
    brain = Brain(local=local, token_ledger=ledger)
    assert brain.ask("hi") is None
    assert brain.last_cap_blocked is True
    assert local.calls == 0  # the provider was never asked
    status = brain.status()
    assert status["last_cap_blocked"] is True
    assert status["token_cap"]["exceeded"] is True


def test_brain_without_ledger_is_unchanged() -> None:
    local = _FakeProvider("local", "hello")
    brain = Brain(local=local)
    assert brain.ask("hi") == "hello"
    assert brain.status()["last_provider"] == "local"
    assert "token_cap" not in brain.status()


def test_brain_ledger_failure_never_breaks_answer(ledger, monkeypatch) -> None:
    local = _FakeProvider("local", "hello")

    def _boom(*args, **kwargs):
        raise RuntimeError("ledger down")

    monkeypatch.setattr(ledger, "record_from_provider", _boom)
    monkeypatch.setattr(ledger, "check_before_call", _boom)
    brain = Brain(local=local, token_ledger=ledger)
    assert brain.ask("hi") == "hello"


# ---------------------------------------------------------------------------
# analytics: ledger section rides along only when asked for
# ---------------------------------------------------------------------------

def test_analytics_monthly_tokens_section(ledger) -> None:
    ledger.record("gemini", prompt_tokens=100, completion_tokens=50)
    ledger.set_monthly_cap(1000)
    payload = summarize([], ledger=ledger)
    monthly = payload["monthly_tokens"]
    assert monthly["ledger"]["total_tokens"] == 150
    assert monthly["cap"]["cap"] == 1000
    assert monthly["cost"]["cost_usd"] is None  # no rates configured
    text = format_analytics(payload)
    assert "Monthly tokens (ledger): 150" in text
    assert "Monthly cap: 150/1000" in text
    assert "Monthly cost: unknown" in text


def test_analytics_without_ledger_is_unchanged() -> None:
    payload = summarize([])
    assert "monthly_tokens" not in payload
    assert payload["tokens"]["turns_recorded"] == 0
