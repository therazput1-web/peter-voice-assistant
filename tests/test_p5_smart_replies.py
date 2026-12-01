"""Smart replies (P4.1 P5 item 112): suggestions + approval flow.

Suggestions are proposed only — nothing is ever sent without the
user's explicit ``yes <nonce>`` confirmation. The LLM path is
mocked throughout: no live network or model call happens here.
"""

import time

from peter.confirm import CONFIRM_VALIDITY_S, ConfirmationManager
from peter.smart_replies import (
    GENERIC_REPLIES,
    SmartReplySession,
    generate_suggestions,
)


class _FakeBrain:
    """A brain that answers with a fixed script (mocked LLM)."""

    def __init__(self, answer=None, fail=False):
        self._answer = answer
        self.fail = fail
        self.asked = []
        self.last_provider = "local"

    def ask(self, prompt):
        self.asked.append(prompt)
        if self.fail:
            raise RuntimeError("brain down")
        return self._answer


# --- suggestion generation ------------------------------------------------

def test_template_greeting() -> None:
    result = generate_suggestions("Hello!")
    assert result["ok"] is True
    assert result["source"] == "template"
    assert result["suggestions"]
    assert all(len(s) <= 120 for s in result["suggestions"])


def test_template_thanks() -> None:
    result = generate_suggestions("Thank you so much")
    assert result["source"] == "template"
    assert any("welcome" in s.lower() for s in result["suggestions"])


def test_template_hindi_greeting() -> None:
    result = generate_suggestions("Namaste, kaise ho?")
    assert result["source"] == "template"


def test_template_how_are_you() -> None:
    result = generate_suggestions("How are you?")
    assert result["source"] == "template"
    assert result["suggestions"]


def test_llm_used_when_no_template_matches() -> None:
    brain = _FakeBrain("Sure, I will check.\nSounds good.\nOkay, done.")
    result = generate_suggestions(
        "Can you send me the quarterly report by Friday?", brain=brain)
    assert result["source"] == "llm"
    assert result["provider"] == "local"
    assert result["suggestions"] == [
        "Sure, I will check.", "Sounds good.", "Okay, done."]
    assert len(brain.asked) == 1
    assert "quarterly report" in brain.asked[0]


def test_llm_numbered_lines_parsed() -> None:
    brain = _FakeBrain("1. Yes, of course.\n2) Let me check.\n- Will do.")
    result = generate_suggestions("Will you attend the meeting?", brain=brain)
    assert result["suggestions"] == [
        "Yes, of course.", "Let me check.", "Will do."]


def test_generic_fallback_when_no_brain() -> None:
    result = generate_suggestions(
        "Can you send me the quarterly report by Friday?")
    assert result["source"] == "generic"
    assert result["suggestions"] == list(GENERIC_REPLIES)


def test_generic_fallback_when_brain_fails() -> None:
    brain = _FakeBrain(fail=True)
    result = generate_suggestions(
        "Can you send me the quarterly report by Friday?", brain=brain)
    assert result["source"] == "generic"
    assert result["suggestions"]


def test_generic_fallback_when_brain_returns_nothing() -> None:
    brain = _FakeBrain(answer="")
    result = generate_suggestions(
        "Can you send me the quarterly report by Friday?", brain=brain)
    assert result["source"] == "generic"


def test_empty_message_is_an_error() -> None:
    result = generate_suggestions("   ")
    assert result["ok"] is False
    assert result["suggestions"] == []


def test_at_most_three_suggestions() -> None:
    brain = _FakeBrain("One.\nTwo.\nThree.\nFour.\nFive.")
    result = generate_suggestions("Something unusual here, please?", brain=brain)
    assert len(result["suggestions"]) == 3


# --- approval flow: nothing sent without confirmation ----------------------

class _Sender:
    def __init__(self):
        self.sent = []

    def __call__(self, text):
        self.sent.append(text)


def test_confirm_with_right_nonce_sends() -> None:
    session = SmartReplySession()
    sender = _Sender()
    proposed = session.propose("Hello!", "Hi! Kaise ho?")
    assert proposed["ok"] is True
    nonce = proposed["nonce"]
    assert len(nonce) == 4 and nonce.isdigit()
    result = session.confirm(f"yes {nonce}", sender)
    assert result == {"ok": True, "sent": "Hi! Kaise ho?"}
    assert sender.sent == ["Hi! Kaise ho?"]


def test_wrong_nonce_sends_nothing() -> None:
    session = SmartReplySession()
    sender = _Sender()
    proposed = session.propose("Hello!", "Hi! Kaise ho?")
    wrong = "0000" if proposed["nonce"] != "0000" else "9999"
    result = session.confirm(f"yes {wrong}", sender)
    assert result["ok"] is False
    assert result["sent"] is None
    assert sender.sent == []


def test_bare_yes_sends_nothing() -> None:
    session = SmartReplySession()
    sender = _Sender()
    session.propose("Hello!", "Hi! Kaise ho?")
    result = session.confirm("yes", sender)
    assert result["ok"] is False
    assert sender.sent == []


def test_nonce_is_single_use() -> None:
    session = SmartReplySession()
    sender = _Sender()
    proposed = session.propose("Hello!", "Hi! Kaise ho?")
    assert session.confirm(f"yes {proposed['nonce']}", sender)["ok"] is True
    # The same nonce again: the proposal is gone.
    result = session.confirm(f"yes {proposed['nonce']}", sender)
    assert result["ok"] is False
    assert sender.sent == ["Hi! Kaise ho?"]


def test_expired_nonce_sends_nothing() -> None:
    session = SmartReplySession()
    sender = _Sender()
    proposed = session.propose("Hello!", "Hi! Kaise ho?")
    session.manager.pending.issued_at = (
        time.time() - CONFIRM_VALIDITY_S - 10)
    result = session.confirm(f"yes {proposed['nonce']}", sender)
    assert result["ok"] is False
    assert sender.sent == []


def test_cancel_drops_proposal() -> None:
    session = SmartReplySession()
    sender = _Sender()
    proposed = session.propose("Hello!", "Hi! Kaise ho?")
    assert session.cancel("no") is True
    result = session.confirm(f"yes {proposed['nonce']}", sender)
    assert result["ok"] is False
    assert sender.sent == []


def test_empty_reply_is_not_proposed() -> None:
    session = SmartReplySession()
    assert session.propose("Hello!", "   ")["ok"] is False
    assert session.pending_reply is None


def test_overlong_reply_is_not_proposed() -> None:
    session = SmartReplySession()
    assert session.propose("Hello!", "x" * 121)["ok"] is False


def test_send_failure_is_reported_not_crash() -> None:
    session = SmartReplySession()

    def _failing_send(_text):
        raise RuntimeError("channel down")

    proposed = session.propose("Hello!", "Hi! Kaise ho?")
    result = session.confirm(f"yes {proposed['nonce']}", _failing_send)
    assert result["ok"] is False
    assert "send failed" in result["reason"]


def test_session_uses_supplied_manager() -> None:
    manager = ConfirmationManager()
    session = SmartReplySession(manager)
    assert session.manager is manager
