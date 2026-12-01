"""Grounding self-checks for financial / messaging actions
(Phase 4.1, P2 item 85).

Before a proposed financial or messaging action executes, its
amount / recipient / message text is checked against what the user
actually said. A mismatch is refused, never executed.

All fixtures use fictional data (recipient "Alex", amounts in
rupees the fictional user mentions).
"""

import json
import os

from peter.selfcheck import grounding_check


# -- financial ---------------------------------------------------------

def test_expense_amount_matching_what_user_said_passes() -> None:
    ok, reason = grounding_check(
        "add_expense", {"amount": 50, "category": "food"},
        "I spent 50 on food")
    assert ok is True
    assert reason == ""


def test_expense_amount_user_never_said_is_refused() -> None:
    ok, reason = grounding_check(
        "add_expense", {"amount": 500, "category": "food"},
        "I spent 50 on food")
    assert ok is False
    assert "500" in reason
    assert "50" in reason


def test_expense_with_no_amount_in_what_user_said_is_refused() -> None:
    ok, reason = grounding_check(
        "add_expense", {"amount": 50, "category": "food"},
        "I spent some money on food")
    assert ok is False
    assert "did not say an amount" in reason


def test_expense_with_no_proposed_amount_is_refused() -> None:
    ok, reason = grounding_check(
        "add_expense", {"category": "food"}, "I spent 50 on food")
    assert ok is False
    assert "no amount was proposed" in reason


def test_expense_amount_with_rupees_and_decimals_matches() -> None:
    ok, _ = grounding_check(
        "add_expense", {"amount": 125.5, "category": "travel"},
        "I spent Rs. 125.50 on travel")
    assert ok is True


# -- messaging ---------------------------------------------------------

def test_message_to_named_recipient_with_matching_text_passes() -> None:
    ok, reason = grounding_check(
        "send_sms", {"recipient": "Alex", "message": "running late"},
        "text Alex running late")
    assert ok is True
    assert reason == ""


def test_message_to_recipient_user_never_named_is_refused() -> None:
    ok, reason = grounding_check(
        "send_sms", {"recipient": "Sam", "message": "running late"},
        "text Alex running late")
    assert ok is False
    assert "Sam" in reason


def test_message_with_words_user_never_said_is_refused() -> None:
    ok, reason = grounding_check(
        "send_sms", {"recipient": "Alex", "message": "send money now"},
        "text Alex running late")
    assert ok is False
    assert "does not match what you said" in reason


def test_call_to_named_contact_passes_wrong_contact_refused() -> None:
    ok, _ = grounding_check("call", {"recipient": "Alex"}, "call Alex")
    assert ok is True
    ok, _ = grounding_check("call", {"recipient": "Sam"}, "call Alex")
    assert ok is False


def test_message_with_no_recipient_is_refused() -> None:
    ok, _ = grounding_check(
        "send_sms", {"message": "hello"}, "text Alex hello")
    assert ok is False


# -- unrelated actions -------------------------------------------------

def test_unrelated_action_is_not_blocked() -> None:
    ok, reason = grounding_check(
        "set_timer", {"minutes": 5}, "set a timer for 5 minutes")
    assert ok is True
    assert reason == ""


# -- assistant integration ----------------------------------------------

def _assistant(monkeypatch, tmp_path):
    from peter.assistant import Assistant
    from peter.config import Config

    monkeypatch.setenv("PETER_PROFILE_DIR", str(tmp_path / "profile"))
    return Assistant(Config.load(None), project_root=str(tmp_path),
                     text_mode=True)


def _saved_expenses(tmp_path):
    path = os.path.join(str(tmp_path), "expenses.json")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, list) else []


def test_assistant_refuses_mismatched_expense(monkeypatch, tmp_path,
                                              capsys) -> None:
    assistant = _assistant(monkeypatch, tmp_path)
    assistant._execute_tool_call(
        "add_expense", {"amount": 500, "category": "food"},
        user_query="I spent 50 on food")
    out = capsys.readouterr().out
    assert "didn't run that" in out
    assert _saved_expenses(tmp_path) == []


def test_assistant_saves_matching_expense(monkeypatch, tmp_path, capsys) -> None:
    assistant = _assistant(monkeypatch, tmp_path)
    assistant._execute_tool_call(
        "add_expense", {"amount": 50, "category": "food"},
        user_query="I spent 50 on food")
    out = capsys.readouterr().out
    assert "didn't run that" not in out
    saved = _saved_expenses(tmp_path)
    assert len(saved) == 1
    assert saved[0]["amount"] == 50
