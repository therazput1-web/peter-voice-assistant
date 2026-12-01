"""Tests for v3.8.0 Worker C: bank-SMS autopilot (opt-in, off by default)
+ fall-detection safety-net prototype (simulated samples only).

Run:  python -m pytest tests/test_v38b.py -q
No microphone, speaker, model, or internet needed: the autopilot works
on parsed dicts from ``sms_expenses.parse_sms`` fixtures, and the fall
detector works on synthetic accelerometer samples.

Placeholders only: no real phone numbers, PNRs, tokens or keys.
"""

import json
import os
import stat

import pytest

from peter import fall_detect, sms_autopilot, sms_expenses
from peter.expenses import _load as load_expenses


# ------------------------------------------------------------- helpers

BANK_DEBIT = ("HDFCBK", "Rs 250 debited from A/c XX1234 to Swiggy via UPI")
BANK_CREDIT = ("SBIBNK", "Rs 1,200 credited to A/c XX5678 by NEFT from employer")
OTP_MSG = ("HDFCBK", "Your OTP is 482913 for login. Do not share it.")
PERSONAL_MSG = ("RAHUL", "Rs 500 bhej diya, check kar lo")


def _pending(sender_body):
    sender, body = sender_body
    return sms_expenses.parse_sms(sender, body)


def _samples(specs, hz=50.0):
    """Build (t, ax, ay, az) samples from (duration_s, magnitude_g) runs.

    The acceleration vector points along z (phone at rest reads ~1 g
    on one axis); only the magnitude matters to the detector.
    """
    out = []
    t = 0.0
    step = 1.0 / hz
    for duration, mag in specs:
        n = max(1, int(round(duration * hz)))
        for _ in range(n):
            out.append((round(t, 4), 0.0, 0.0, mag))
            t += step
    return out


def _fall_samples():
    """Rest -> free-fall (0.3 s) -> impact spike -> stillness (2.5 s)."""
    samples = _samples([(1.0, 1.0), (0.3, 0.05), (0.02, 4.5), (2.5, 1.0)])
    return samples


# ------------------------------------------------------------- autopilot: the flag

def test_autopilot_default_off_when_file_missing(tmp_path) -> None:
    flag = tmp_path / "sms_autopilot.json"
    assert not sms_autopilot.is_autopilot_enabled(str(flag))
    status, entry = sms_autopilot.autopilot_apply(
        str(tmp_path / "expenses.json"), str(flag), _pending(BANK_DEBIT))
    assert status == "disabled"
    assert entry is None
    assert not (tmp_path / "expenses.json").exists()


def test_autopilot_off_when_flag_false_or_broken(tmp_path) -> None:
    flag = tmp_path / "sms_autopilot.json"
    flag.write_text(json.dumps({"enabled": False}))
    assert not sms_autopilot.is_autopilot_enabled(str(flag))
    flag.write_text("not json at all")
    assert not sms_autopilot.is_autopilot_enabled(str(flag))
    flag.write_text(json.dumps({"enabled": "yes"}))
    assert not sms_autopilot.is_autopilot_enabled(str(flag))
    flag.write_text(json.dumps(["enabled"]))
    assert not sms_autopilot.is_autopilot_enabled(str(flag))


def test_autopilot_enable_and_disable_roundtrip(tmp_path) -> None:
    flag = tmp_path / "sms_autopilot.json"
    assert sms_autopilot.set_autopilot_enabled(str(flag), True) is True
    assert sms_autopilot.is_autopilot_enabled(str(flag)) is True
    assert json.loads(flag.read_text()) == {"enabled": True}
    mode = stat.S_IMODE(os.stat(flag).st_mode)
    assert mode == 0o600, f"flag file must be 0600, got {oct(mode)}"
    assert sms_autopilot.set_autopilot_enabled(str(flag), False) is True
    assert sms_autopilot.is_autopilot_enabled(str(flag)) is False


# ------------------------------------------------------------- autopilot: applying

def test_autopilot_applies_debit_when_enabled(tmp_path) -> None:
    flag = tmp_path / "sms_autopilot.json"
    expenses_path = str(tmp_path / "expenses.json")
    sms_autopilot.set_autopilot_enabled(str(flag), True)
    status, entry = sms_autopilot.autopilot_apply(
        expenses_path, str(flag), _pending(BANK_DEBIT))
    assert status == "applied"
    assert entry is not None
    assert entry["amount"] == 250.0
    assert entry["note"] == "Swiggy"
    stored = load_expenses(expenses_path)
    assert len(stored) == 1
    assert stored[0]["amount"] == 250.0


def test_autopilot_disabled_keeps_everything_pending(tmp_path) -> None:
    flag = tmp_path / "sms_autopilot.json"
    expenses_path = str(tmp_path / "expenses.json")
    # Default (no flag file at all): v3.7.0 behaviour — nothing applied.
    status, entry = sms_autopilot.autopilot_apply(
        expenses_path, str(flag), _pending(BANK_DEBIT))
    assert status == "disabled"
    assert load_expenses(expenses_path) == []


def test_autopilot_never_applies_credits(tmp_path) -> None:
    flag = tmp_path / "sms_autopilot.json"
    expenses_path = str(tmp_path / "expenses.json")
    sms_autopilot.set_autopilot_enabled(str(flag), True)
    status, entry = sms_autopilot.autopilot_apply(
        expenses_path, str(flag), _pending(BANK_CREDIT))
    assert status == "credit-skipped"
    assert entry is None
    assert load_expenses(expenses_path) == []


def test_autopilot_rejects_otp_and_personal_even_when_enabled(tmp_path) -> None:
    flag = tmp_path / "sms_autopilot.json"
    expenses_path = str(tmp_path / "expenses.json")
    sms_autopilot.set_autopilot_enabled(str(flag), True)
    # parse_sms already returns None for OTPs/personal; the autopilot
    # must refuse the None, not crash or apply anything.
    for msg in (OTP_MSG, PERSONAL_MSG):
        assert _pending(msg) is None
        status, entry = sms_autopilot.autopilot_apply(
            expenses_path, str(flag), _pending(msg))
        assert status == "rejected"
        assert entry is None
    assert load_expenses(expenses_path) == []


def test_apply_pending_expense_direct(tmp_path) -> None:
    expenses_path = str(tmp_path / "expenses.json")
    # Not pending / not a dict / zero amount / credit: all refused.
    assert sms_autopilot.apply_pending_expense(expenses_path, None) is None
    assert sms_autopilot.apply_pending_expense(
        expenses_path, {"pending": False, "type": "debit", "amount": 100}) is None
    assert sms_autopilot.apply_pending_expense(
        expenses_path, {"pending": True, "type": "debit", "amount": 0}) is None
    assert sms_autopilot.apply_pending_expense(
        expenses_path, {"pending": True, "type": "credit", "amount": 100}) is None
    # Merchant-less debit falls back to the category as the note.
    entry = sms_autopilot.apply_pending_expense(
        expenses_path,
        {"pending": True, "type": "debit", "amount": 60.0,
         "merchant": None, "category": "Recharge", "date": "2026-11-30"})
    assert entry is not None
    assert entry["note"] == "Recharge"
    assert entry["date"] == "2026-11-30"
    assert load_expenses(expenses_path) == [entry]


# ------------------------------------------------------------- fall detection

def test_fall_detected_on_simulated_fall() -> None:
    result = fall_detect.detect_fall(_fall_samples())
    assert result is not None
    assert result["fall"] is True
    assert result["confidence"] == "prototype"
    assert result["impact_time"] > result["freefall_time"]
    assert result["stillness_seconds"] >= 2.0


def test_no_fall_when_walking() -> None:
    # Normal walking: magnitude wobbles around 1 g, never free-falls.
    samples = _samples([(3.0, 1.0), (0.5, 1.15), (0.5, 0.9), (2.0, 1.0)])
    assert fall_detect.detect_fall(samples) is None


def test_no_fall_without_impact() -> None:
    # Free-fall then caught gently (no spike): phone dropped onto a bed.
    samples = _samples([(1.0, 1.0), (0.3, 0.05), (2.5, 1.0)])
    assert fall_detect.detect_fall(samples) is None


def test_no_fall_without_freefall() -> None:
    # A hard bump with no free-fall first (e.g. phone knocked on a table).
    samples = _samples([(1.0, 1.0), (0.02, 4.5), (2.5, 1.0)])
    assert fall_detect.detect_fall(samples) is None


def test_no_fall_without_stillness() -> None:
    # Fall + impact, but the person keeps moving afterwards.
    samples = _samples([(1.0, 1.0), (0.3, 0.05), (0.02, 4.5),
                        (0.5, 1.0), (0.5, 1.6), (0.5, 0.7), (1.0, 1.4)])
    assert fall_detect.detect_fall(samples) is None


def test_fall_detector_empty_and_short_input() -> None:
    assert fall_detect.detect_fall([]) is None
    assert fall_detect.detect_fall([(0.0, 0.0, 0.0, 1.0)]) is None
    assert fall_detect.magnitude((0.0, 0.0, 0.0, 1.0)) == pytest.approx(1.0)
    assert fall_detect.magnitude((0.0, 3.0, 4.0, 0.0)) == pytest.approx(5.0)


# ------------------------------------------------------------- SOS cancel-countdown

def test_countdown_states_and_cancel() -> None:
    cd = fall_detect.SosCountdown(duration_s=30.0)
    assert cd.state() == "idle"
    assert cd.remaining() == 0.0
    assert cd.should_send_sos() is False
    cd.start(now=1000.0)
    assert cd.state(now=1000.0) == "counting"
    assert cd.remaining(now=1010.0) == pytest.approx(20.0)
    assert cd.should_send_sos(now=1010.0) is False
    cd.cancel()
    assert cd.state(now=1015.0) == "cancelled"
    assert cd.should_send_sos(now=1040.0) is False


def test_countdown_expires_only_when_uncancelled() -> None:
    cd = fall_detect.SosCountdown(duration_s=30.0)
    cd.start(now=2000.0)
    assert cd.state(now=2029.9) == "counting"
    assert cd.state(now=2030.0) == "expired"
    assert cd.remaining(now=2035.0) == 0.0
    # Expired and never cancelled: this is the ONLY moment SOS may go.
    assert cd.should_send_sos(now=2035.0) is True
    # Restarting the countdown resets it.
    cd.start(now=3000.0)
    assert cd.state(now=3010.0) == "counting"
    assert cd.should_send_sos(now=3010.0) is False
