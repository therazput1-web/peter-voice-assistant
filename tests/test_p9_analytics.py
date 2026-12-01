"""P9 analytics tests (items 186, 187).

Item 186 — voice latency aggregation: per-stage count/mean/median/
p95/max over recorded voice turns plus budget-breach counts,
served by the existing ``analytics()`` payload (GET /analytics and
``main.py analytics``) — no new endpoint.

Item 187 — cost analytics: tokens + cost per day and per
(provider, model) from the token ledger's recorded rows.

All stage timings and token counts in this file are SYNTHETIC test
inputs, labelled as such — they are fixtures for the aggregation
math, never measured data. The per-1k rates used here are TEST
rates chosen for arithmetic (0.10 / 0.40), NOT any provider's real
prices; no real price is asserted anywhere in this file.
"""

import json

from peter.analytics import analytics, format_analytics, summarize
from peter.tokens import TokenLedger


def _write_trace(tmp_path, entries):
    path = tmp_path / "traces.jsonl"
    path.write_text("".join(json.dumps(e) + "\n" for e in entries),
                    encoding="utf-8")
    return path


# --- synthetic voice turns (fixtures, NOT measured data) -------------

def _voice_entry(stages, budgets=None):
    entry = {
        "query": "synthetic voice turn (test fixture)",
        "voice": True,
        "route": {"tool": "voice-pipeline", "confidence": None},
        "stages_ms": stages,
    }
    if budgets is not None:
        entry["budgets"] = budgets
    return entry


def _synthetic_voice_entries():
    return [
        # Within both brief budgets; no stage breach.
        _voice_entry(
            {"response_start_ms": 800.0, "first_audio_ms": 200.0,
             "stt_decode": 300.0, "tts_first_chunk": 250.0},
            {"response_start": True, "first_audio": True, "stages": []}),
        # Misses both brief budgets; two stage breaches recorded.
        _voice_entry(
            {"response_start_ms": 1500.0, "first_audio_ms": 450.0,
             "stt_decode": 600.0, "tts_first_chunk": 400.0},
            {"response_start": False, "first_audio": False,
             "stages": ["stt_decode", "tts_first_chunk"]}),
        # No recorded budgets: the aggregator must judge it from the
        # stages itself (800/900 ms response, 100 ms first audio,
        # 350 ms STT — all within budget, no breach).
        _voice_entry(
            {"response_start_ms": 900.0, "first_audio_ms": 100.0,
             "stt_decode": 350.0}),
        # Voice turn with no stage timings: counts as a voice turn
        # but not as a timed turn, and never as a breach.
        {"query": "synthetic voice turn without timings",
         "voice": True, "route": {"tool": "voice-pipeline"}},
        # Plain text turn: must not enter the voice aggregation.
        {"query": "what is the time",
         "route": {"tool": "time", "confidence": 0.9},
         "latency_ms": {"total": 50.0, "route": 10.0}},
    ]


def test_voice_latency_per_stage_stats(tmp_path) -> None:
    payload = analytics(_write_trace(tmp_path, _synthetic_voice_entries()))
    voice = payload["voice_latency"]
    assert voice["voice_turns"] == 4
    assert voice["turns_with_stage_timings"] == 3
    stt = voice["stages"]["stt_decode"]
    assert stt == {"count": 3, "mean": 416.7, "median": 350.0,
                   "p50": 350.0, "p95": 600.0, "max": 600.0}
    response = voice["stages"]["response_start_ms"]
    assert response["count"] == 3
    assert response["mean"] == 1066.7
    assert response["median"] == 900.0
    assert response["p95"] == 1500.0
    assert response["max"] == 1500.0
    first_audio = voice["stages"]["first_audio_ms"]
    assert first_audio == {"count": 3, "mean": 250.0, "median": 200.0,
                           "p50": 200.0, "p95": 450.0, "max": 450.0}


def test_voice_latency_budget_breaches(tmp_path) -> None:
    payload = analytics(_write_trace(tmp_path, _synthetic_voice_entries()))
    breaches = payload["voice_latency"]["budget_breaches"]
    assert breaches["response_start_missed"] == 1
    assert breaches["first_audio_missed"] == 1
    assert breaches["by_stage"] == {"stt_decode": 1, "tts_first_chunk": 1}
    assert breaches["no_audio_turns"] == 0


def test_voice_latency_empty_log(tmp_path) -> None:
    payload = analytics(_write_trace(tmp_path, []))
    voice = payload["voice_latency"]
    assert voice["voice_turns"] == 0
    assert voice["stages"] == {}
    assert voice["budget_breaches"] == {
        "response_start_missed": 0, "first_audio_missed": 0,
        "by_stage": {}, "no_audio_turns": 0}
    assert "No voice turns recorded yet" in (voice["note"] or "")
    assert "no voice turns recorded yet" in format_analytics(payload).lower()


def test_voice_latency_in_human_summary(tmp_path) -> None:
    payload = analytics(_write_trace(tmp_path, _synthetic_voice_entries()))
    text = format_analytics(payload)
    assert "Voice latency: 4 voice turn(s)" in text
    assert "response-start budget missed 1" in text
    assert "first-audio budget missed 1" in text
    assert "Voice stage stt_decode: mean 416.7 ms" in text


def test_voice_latency_no_audio_turn_counted(tmp_path) -> None:
    # A turn whose recorded budgets say "no_audio" is counted as a
    # no-audio turn, not as a stage breach.
    entries = [_voice_entry(
        {"response_start_ms": 0.0, "first_audio_ms": 0.0},
        {"response_start": False, "first_audio": False,
         "stages": ["no_audio"]})]
    voice = analytics(_write_trace(tmp_path, entries))["voice_latency"]
    assert voice["budget_breaches"]["no_audio_turns"] == 1
    assert voice["budget_breaches"]["by_stage"] == {}


# --- cost analytics (item 187) ----------------------------------------

#: TEST rates only — chosen for arithmetic, NOT any provider's real
#: prices. No real price is asserted in this file.
TEST_RATES = {"gemini": {"prompt_per_1k": 0.10, "completion_per_1k": 0.40}}


def _ledger_with_calls(tmp_path, rates=TEST_RATES):
    ledger = TokenLedger(str(tmp_path / "tokens.db"))
    if rates is not None:
        ledger.set_rates(rates)
    # Synthetic recorded calls (fixtures, not measured usage):
    # gemini 1000 prompt + 500 completion = $0.10 + $0.20 = $0.30
    ledger.record("gemini", model="gemini-test-model",
                  prompt_tokens=1000, completion_tokens=500)
    # gemini 2000 prompt + 0 completion = $0.20
    ledger.record("gemini", model="gemini-test-model",
                  prompt_tokens=2000, completion_tokens=0)
    # local provider: no rate configured -> unpriced, never $0.
    ledger.record("local", model=None,
                  prompt_tokens=100, completion_tokens=100)
    return ledger


def test_cost_by_day_aggregates_tokens_and_cost(tmp_path) -> None:
    ledger = _ledger_with_calls(tmp_path)
    days = ledger.daily_cost_breakdown()
    assert len(days) == 1  # all three synthetic calls are today
    day = days[0]
    assert day["calls"] == 3
    assert day["prompt_tokens"] == 3100
    assert day["completion_tokens"] == 600
    assert day["total_tokens"] == 3700
    assert day["cost_usd"] == 0.50
    assert day["unpriced_tokens"] == 200
    assert day["unpriced_providers"] == ["local"]
    ledger.close()


def test_cost_by_model_aggregates_per_provider_model(tmp_path) -> None:
    ledger = _ledger_with_calls(tmp_path)
    rows = ledger.cost_by_model()
    assert len(rows) == 2
    gemini, local = rows[0], rows[1]  # sorted by total tokens, desc
    assert gemini["provider"] == "gemini"
    assert gemini["model"] == "gemini-test-model"
    assert gemini["total_tokens"] == 3500
    assert gemini["cost_usd"] == 0.50
    assert gemini["unpriced_tokens"] == 0
    assert local["provider"] == "local"
    assert local["model"] == "unknown"  # provider reported no model
    assert local["total_tokens"] == 200
    assert local["cost_usd"] is None  # unpriced: unknown, never $0
    assert local["unpriced_tokens"] == 200
    ledger.close()


def test_cost_by_day_and_model_unpriced_without_rates(tmp_path) -> None:
    ledger = _ledger_with_calls(tmp_path, rates=None)
    assert ledger.monthly_cost()["cost_usd"] is None
    day = ledger.daily_cost_breakdown()[0]
    assert day["cost_usd"] is None
    assert day["unpriced_tokens"] == 3700
    assert sorted(day["unpriced_providers"]) == ["gemini", "local"]
    assert all(row["cost_usd"] is None
               for row in ledger.cost_by_model())
    ledger.close()


def test_cost_aggregation_rides_analytics_payload(tmp_path) -> None:
    ledger = _ledger_with_calls(tmp_path)
    payload = summarize([], ledger=ledger)
    monthly = payload["monthly_tokens"]
    assert monthly["cost"]["cost_usd"] == 0.50
    assert monthly["cost"]["priced_tokens"] == 3500
    assert monthly["cost"]["unpriced_providers"] == ["local"]
    assert len(monthly["cost_by_day"]) == 1
    assert monthly["cost_by_day"][0]["total_tokens"] == 3700
    assert monthly["cost_by_model"][0]["provider"] == "gemini"
    text = format_analytics(payload)
    assert "Monthly cost: $0.5000" in text
    assert "Cost by day: 1 day(s)" in text
    assert "Cost by model: 2 provider/model row(s)" in text
    assert "gemini/gemini-test-model 3500 tokens, $0.5000" in text
    ledger.close()


def test_cost_aggregation_empty_ledger(tmp_path) -> None:
    ledger = TokenLedger(str(tmp_path / "tokens.db"))
    assert ledger.daily_cost_breakdown() == []
    assert ledger.cost_by_model() == []
    payload = summarize([], ledger=ledger)
    assert payload["monthly_tokens"]["cost_by_day"] == []
    assert payload["monthly_tokens"]["cost_by_model"] == []
    ledger.close()
