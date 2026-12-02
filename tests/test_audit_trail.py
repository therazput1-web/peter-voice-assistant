"""Security audit trail completeness (PETER 5.0 Section 10, item 10.25).

Before this section the hash-chained audit log existed, but the
trail was incomplete: PIN attempts were never recorded, a declined
or failed confirmation left no row, tool arguments were logged raw,
key-rotation requests/failures were silent, and the wipe left no
record at all. These tests pin the complete trail — every
security-relevant event, with secrets redacted — and the coverage
check that reports a gap instead of hiding it.
"""

import pytest

from peter.audit import (
    SECURITY_AUDIT_EVENTS,
    audit_coverage,
    audit_event,
    record_confirmation,
    record_key_rotation,
    record_key_rotation_failed,
    record_key_rotation_requested,
    record_pin_attempt,
    record_tool_execution,
    record_wipe,
    redact_tool_args,
)
from peter.store import PeterStore, verify_audit_chain


def _store(tmp_path):
    return PeterStore(str(tmp_path / "peter.db"))


def test_audit_event_scrubs_secrets(tmp_path) -> None:
    store = _store(tmp_path)
    audit_event(store, "tool_call.execute", target="test",
                detail="api key is sk-live-abcdefghijklmnopqrstuvwx")
    rows = store.audit_list()
    assert len(rows) == 1
    assert "sk-live-abcdefghijklmnopqrstuvwx" not in rows[0]["detail"]
    assert "[redacted]" in rows[0]["detail"]
    store.close()


def test_audit_event_no_store_is_silent_noop() -> None:
    assert audit_event(None, "pin.attempt", target="success") is None
    assert record_pin_attempt(None, "success") is None
    assert record_tool_execution(None, "set_timer", {"minutes": 5}) is None
    assert record_wipe(None) is None


def test_pin_attempts_recorded_without_the_pin(tmp_path) -> None:
    store = _store(tmp_path)
    record_pin_attempt(store, "failure")
    record_pin_attempt(store, "failure")
    record_pin_attempt(store, "success")
    rows = store.audit_list(limit=10)
    attempts = [r for r in rows if r["action"] == "pin.attempt"]
    assert [r["target"] for r in attempts] == [
        "success", "failure", "failure"]
    # No PIN, no hash, nothing guessable anywhere in the rows.
    assert "1234" not in str(rows)
    with pytest.raises(ValueError):
        record_pin_attempt(store, "locked")
    store.close()


def test_confirmation_decisions_all_recorded(tmp_path) -> None:
    store = _store(tmp_path)
    record_confirmation(store, "add_expense", "confirmed")
    record_confirmation(store, "add_expense", "denied")
    record_confirmation(store, "call_contact", "failed")
    rows = store.audit_list(limit=10)
    actions = [(r["action"], r["target"]) for r in rows]
    assert ("tool_call.confirmed", "add_expense") in actions
    assert ("tool_call.denied", "add_expense") in actions
    assert ("tool_call.confirm_failed", "call_contact") in actions
    with pytest.raises(ValueError):
        record_confirmation(store, "add_expense", "maybe")
    store.close()


def test_tool_execution_redacts_sensitive_args(tmp_path) -> None:
    # A phone number, a message body and a credential must never
    # reach the audit log, while the shape of the call stays visible.
    detail = redact_tool_args({
        "action": "send_sms",
        "phone": "9812345670",
        "message": "my otp is 482913",
        "api_key": "sk-live-abcdefghijklmnopqrstuvwx",
        "minutes": 5,
    })
    assert "9812345670" not in detail
    assert "482913" not in detail
    assert "sk-live-abcdefghijklmnopqrstuvwx" not in detail
    assert "phone=[redacted]" in detail
    assert "message=[redacted]" in detail
    assert "api_key=[redacted]" in detail
    assert "minutes=5" in detail
    assert "action='send_sms'" in detail

    store = _store(tmp_path)
    record_tool_execution(store, "send_sms", {
        "phone": "9812345670", "message": "hello"})
    rows = store.audit_list()
    assert rows[0]["action"] == "tool_call.execute"
    assert rows[0]["target"] == "send_sms"
    assert "9812345670" not in rows[0]["detail"]
    assert "hello" not in rows[0]["detail"]
    store.close()


def test_key_rotation_events_recorded(tmp_path) -> None:
    store = _store(tmp_path)
    record_key_rotation_requested(store, 900)
    record_key_rotation_failed(store, "rotation nonce does not match")
    record_key_rotation(store, 1, 2, "memory_encryption.key.old")
    rows = store.audit_list(limit=10)
    actions = {r["action"]: r for r in rows}
    assert "key_rotation.requested" in actions
    assert "key_rotation.failed" in actions
    assert actions["key_rotation"]["target"] == "generation 1 -> 2"
    assert "memory_encryption.key.old" in actions["key_rotation"]["detail"]
    # No key material, no nonce value anywhere in the rows: the
    # failed row carries exactly the reason passed in, nothing more.
    assert actions["key_rotation.failed"]["detail"] == (
        "rotation nonce does not match")
    import re

    assert not re.search(r"\b[0-9a-f]{32}\b", str(rows))
    store.close()


def test_wipe_recorded_before_the_wipe(tmp_path) -> None:
    # The wipe deletes peter.db, so the row must exist BEFORE it
    # runs (the pre-wipe backup preserves it). Here: the row is
    # written, the chain verifies, and the row says nothing about
    # what was in the store.
    store = _store(tmp_path)
    record_wipe(store)
    rows = store.audit_list()
    assert rows[0]["action"] == "wipe_data"
    assert "backup" in rows[0]["detail"]
    report = verify_audit_chain(store)
    assert report["ok"] is True
    store.close()


def test_audit_coverage_reports_gaps_honestly(tmp_path) -> None:
    store = _store(tmp_path)
    coverage = audit_coverage(store)
    assert coverage["missing"] == [a for a, _ in SECURITY_AUDIT_EVENTS]
    record_pin_attempt(store, "success")
    record_confirmation(store, "add_expense", "denied")
    record_tool_execution(store, "set_timer", {"minutes": 5})
    coverage = audit_coverage(store)
    assert coverage["counts"]["pin.attempt"] == 1
    assert coverage["counts"]["tool_call.denied"] == 1
    assert coverage["counts"]["tool_call.execute"] == 1
    assert "pin.attempt" not in coverage["missing"]
    assert "tool_call.denied" not in coverage["missing"]
    assert "wipe_data" in coverage["missing"]
    store.close()


def test_audit_coverage_without_store_reports_all_missing() -> None:
    coverage = audit_coverage(None)
    assert coverage["counts"] == {
        a: 0 for a, _ in SECURITY_AUDIT_EVENTS}
    assert coverage["missing"] == [a for a, _ in SECURITY_AUDIT_EVENTS]


def test_security_events_are_the_documented_set() -> None:
    """The trail covers exactly the events the boundary doc promises.

    If a new security event is added to the trail, add it here and
    in docs/permission-boundaries.md together — a trail event with
    no documented meaning (or a documented event with no trail
    row) is a gap.
    """
    actions = [a for a, _ in SECURITY_AUDIT_EVENTS]
    assert "pin.attempt" in actions
    assert "tool_call.denied" in actions
    assert "tool_call.confirm_failed" in actions
    assert "tool_call.execute" in actions
    assert "key_rotation" in actions
    assert "key_rotation.failed" in actions
    assert "key_rotation.requested" in actions
    assert "wipe_data" in actions
    assert len(actions) == len(set(actions))


# -- Assistant wiring -------------------------------------------------
# The helpers above are only useful if the assistant actually calls
# them. These tests drive the real paths (PIN unlock, nonce
# confirmation, tool execution) with the profile confined to tmp.


def _assistant(monkeypatch, tmp_path):
    from peter.assistant import Assistant
    from peter.config import Config

    monkeypatch.setenv("PETER_PROFILE_DIR", str(tmp_path / "profile"))
    return Assistant(Config.load(None), project_root=str(tmp_path),
                     text_mode=True)


def _actions(assistant):
    return [(e["action"], e["target"])
            for e in assistant.store.audit_list(limit=50)]


def test_unlock_pin_attempts_are_audited(monkeypatch, tmp_path) -> None:
    assistant = _assistant(monkeypatch, tmp_path)
    assistant.set_pin("1234")
    assert assistant.unlock_pin("0000") is False
    assert assistant.unlock_pin("1234") is True
    actions = _actions(assistant)
    assert actions.count(("pin.attempt", "failure")) == 1
    assert actions.count(("pin.attempt", "success")) == 1
    # The PIN itself is nowhere in the log.
    assert "1234" not in str(assistant.store.audit_list(limit=50))
    assert "0000" not in str(assistant.store.audit_list(limit=50))


def test_declined_and_failed_confirmations_are_audited(
        monkeypatch, tmp_path) -> None:
    assistant = _assistant(monkeypatch, tmp_path)
    said = []
    assistant.say = said.append
    # Propose, then decline.
    nonce = assistant._confirmations.propose(
        "add_expense", {"amount": 100.0, "category": "food"})
    assistant.handle("no")
    assert ("tool_call.denied", "add_expense") in _actions(assistant)
    # Propose again, then answer with a deterministically wrong code
    # (never the real nonce — "9999" could coincide with it).
    nonce = assistant._confirmations.propose(
        "add_expense", {"amount": 50.0, "category": "food"})
    wrong = "0000" if nonce != "0000" else "0001"
    assistant.handle(f"yes {wrong}")
    assert ("tool_call.confirm_failed", "add_expense") in _actions(assistant)
    # And a correct confirmation still records the confirmed row.
    nonce = assistant._confirmations.propose(
        "set_timer", {"minutes": 5})
    assistant.handle(f"yes {nonce}")
    assert ("tool_call.confirmed", "set_timer") in _actions(assistant)
    assert ("tool_call.execute", "set_timer") in _actions(assistant)


def test_tool_execution_audit_redacts_sensitive_args(
        monkeypatch, tmp_path) -> None:
    assistant = _assistant(monkeypatch, tmp_path)
    assistant._execute_tool_call("set_timer", {
        "minutes": 5, "phone": "9812345670",
        "message": "my otp is 482913"})
    rows = [e for e in assistant.store.audit_list(limit=10)
            if e["action"] == "tool_call.execute"]
    assert len(rows) == 1
    assert "9812345670" not in rows[0]["detail"]
    assert "482913" not in rows[0]["detail"]
    assert "phone=[redacted]" in rows[0]["detail"]
    assert "minutes=5" in rows[0]["detail"]
