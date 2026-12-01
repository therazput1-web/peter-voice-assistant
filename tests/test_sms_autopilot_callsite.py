"""Bank-SMS autopilot call-site tests (Phase 5, roadmap §5.7).

``process_incoming_sms`` is the call site the autopilot never
had: parse one incoming SMS, then apply the opt-in gate. OTPs
and personal messages never reach the autopilot; credits are
skipped; debits apply only when opted in, and stay pending
otherwise.
"""

import datetime

from peter import sms_autopilot as _autopilot


def _flag(tmp_path, enabled):
    path = tmp_path / "sms_autopilot.json"
    if enabled is not None:
        _autopilot.set_autopilot_enabled(str(path), enabled)
    return str(path)


def _expenses(tmp_path):
    return str(tmp_path / "expenses.json")


_BANK_SMS = "Rs.250.00 debited from A/c XX1234 on 01-Dec-26 at ATM. Avl Bal Rs.5000.00"
_CREDIT_SMS = "Rs.1000.00 credited to A/c XX1234 on 01-Dec-26. Avl Bal Rs.6000.00"
_OTP_SMS = "Your OTP is 482910. Do not share it with anyone."


def test_callsite_disabled_keeps_debit_pending(tmp_path) -> None:
    result = _autopilot.process_incoming_sms(
        "HDFCBK", _BANK_SMS, "2026-12-01",
        expenses_path=_expenses(tmp_path),
        autopilot_path=_flag(tmp_path, False))
    assert result["status"] == "pending"
    assert result["pending"]["type"] == "debit"
    assert result["entry"] is None


def test_callsite_enabled_applies_debit(tmp_path) -> None:
    result = _autopilot.process_incoming_sms(
        "HDFCBK", _BANK_SMS, "2026-12-01",
        expenses_path=_expenses(tmp_path),
        autopilot_path=_flag(tmp_path, True),
        when=datetime.datetime(2026, 12, 1, 12, 0))
    assert result["status"] == "applied"
    assert result["entry"] is not None
    assert result["entry"]["amount"] == 250.0


def test_callsite_never_applies_credits(tmp_path) -> None:
    result = _autopilot.process_incoming_sms(
        "HDFCBK", _CREDIT_SMS, "2026-12-01",
        expenses_path=_expenses(tmp_path),
        autopilot_path=_flag(tmp_path, True))
    assert result["status"] == "credit-skipped"
    assert result["entry"] is None


def test_callsite_otp_never_reaches_autopilot(tmp_path) -> None:
    result = _autopilot.process_incoming_sms(
        "HDFCBK", _OTP_SMS, "2026-12-01",
        expenses_path=_expenses(tmp_path),
        autopilot_path=_flag(tmp_path, True))
    assert result["status"] == "not-a-bank-sms"
    assert result["pending"] is None


def test_callsite_personal_message_ignored(tmp_path) -> None:
    result = _autopilot.process_incoming_sms(
        "Mom", "Call me when you are free", "2026-12-01",
        expenses_path=_expenses(tmp_path),
        autopilot_path=_flag(tmp_path, True))
    assert result["status"] == "not-a-bank-sms"


def test_callsite_missing_flag_file_means_disabled(tmp_path) -> None:
    result = _autopilot.process_incoming_sms(
        "HDFCBK", _BANK_SMS, "2026-12-01",
        expenses_path=_expenses(tmp_path),
        autopilot_path=_flag(tmp_path, None))
    assert result["status"] == "pending"
