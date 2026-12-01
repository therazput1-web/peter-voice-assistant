"""Pairing flow tests (stream H): codes, confirmation, expiry, revocation.

Run: ``python -m pytest tests/test_pairing_flow.py -q``

No network, no second device: the store lives in a temp dir and time
is moved by passing explicit ``now`` datetimes. The sample device is
the fictional "Alex's Phone" -- no real user data anywhere.
"""

from datetime import datetime, timedelta, timezone

import pytest

from peter.pairing.pairing import (
    AWAITING_CONFIRM,
    CODE_ISSUED,
    DENIED,
    EXPIRED,
    PAIRED,
    REQUESTED,
    REVOKED,
    MAX_CODE_ATTEMPTS,
    PairingError,
    PairingStore,
)

T0 = datetime(2026, 11, 30, 12, 0, 0, tzinfo=timezone.utc)


def _store(tmp_path, **kwargs):
    return PairingStore(str(tmp_path / "pairing.json"), **kwargs)


def _paired(store, now=T0):
    """Drive one session all the way to PAIRED. Returns (session, key)."""
    session = store.request_pairing("Alex's Phone", "phone", now=now)
    session, code = store.issue_code(session.session_id, now=now)
    session = store.verify_code(session.session_id, code, now=now)
    session = store.confirm(session.session_id, "laptop", now=now)
    session = store.confirm(session.session_id, "phone", now=now)
    assert session.state == PAIRED
    return session, store.session_key(session.session_id)


# --- happy path ----------------------------------------------------------------

def test_full_flow_to_paired(tmp_path) -> None:
    store = _store(tmp_path)
    session = store.request_pairing("Alex's Phone", "phone", now=T0)
    assert session.state == REQUESTED

    session, code = store.issue_code(session.session_id, now=T0)
    assert session.state == CODE_ISSUED
    assert len(code) == 6 and code.isdigit()

    # The code itself is never persisted -- only its salted hash.
    raw = (tmp_path / "pairing.json").read_text(encoding="utf-8")
    assert code not in raw
    assert session.code_hash in raw

    session = store.verify_code(session.session_id, code, now=T0)
    assert session.state == AWAITING_CONFIRM

    # One side confirming is not enough: still not paired.
    session = store.confirm(session.session_id, "laptop", now=T0)
    assert session.state == AWAITING_CONFIRM
    assert store.authenticate(session.session_id, now=T0) is False

    session = store.confirm(session.session_id, "phone", now=T0)
    assert session.state == PAIRED
    assert store.authenticate(session.session_id, now=T0) is True
    key = store.session_key(session.session_id)
    assert key and len(key) == 64  # hex SHA-256
    assert session.code_hash == ""  # code traces wiped after pairing


def test_store_survives_reload(tmp_path) -> None:
    store = _store(tmp_path)
    session, key = _paired(store)
    reloaded = _store(tmp_path)
    assert reloaded.authenticate(session.session_id, now=T0) is True
    assert reloaded.session_key(session.session_id) == key


def test_store_file_is_private(tmp_path) -> None:
    import os

    store = _store(tmp_path)
    _paired(store)
    mode = oct(os.stat(tmp_path / "pairing.json").st_mode & 0o777)
    assert mode == "0o600"


# --- code rules ----------------------------------------------------------------

def test_code_is_single_use(tmp_path) -> None:
    store = _store(tmp_path)
    session = store.request_pairing("Alex's Phone", "phone", now=T0)
    session, code = store.issue_code(session.session_id, now=T0)
    store.verify_code(session.session_id, code, now=T0)
    with pytest.raises(PairingError, match="cannot verify"):
        store.verify_code(session.session_id, code, now=T0)


def test_wrong_code_attempts_then_denied(tmp_path) -> None:
    store = _store(tmp_path)
    session = store.request_pairing("Alex's Phone", "phone", now=T0)
    session, code = store.issue_code(session.session_id, now=T0)
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(MAX_CODE_ATTEMPTS - 1):
        with pytest.raises(PairingError, match="wrong pairing code"):
            store.verify_code(session.session_id, wrong, now=T0)
    with pytest.raises(PairingError, match="wrong pairing code"):
        store.verify_code(session.session_id, wrong, now=T0)
    assert store.get(session.session_id).state == DENIED
    # A denied session can never verify again, even with the right code.
    with pytest.raises(PairingError):
        store.verify_code(session.session_id, code, now=T0)
    assert store.authenticate(session.session_id, now=T0) is False


def test_code_expiry(tmp_path) -> None:
    store = _store(tmp_path, code_ttl_seconds=300)
    session = store.request_pairing("Alex's Phone", "phone", now=T0)
    session, code = store.issue_code(session.session_id, now=T0)
    late = T0 + timedelta(seconds=301)
    with pytest.raises(PairingError, match="expired"):
        store.verify_code(session.session_id, code, now=late)
    assert store.get(session.session_id).state == EXPIRED


def test_expired_code_swept(tmp_path) -> None:
    store = _store(tmp_path, code_ttl_seconds=60)
    session = store.request_pairing("Alex's Phone", "phone", now=T0)
    store.issue_code(session.session_id, now=T0)
    swept = store.sweep_expired(now=T0 + timedelta(seconds=61))
    assert swept == [session.session_id]
    assert store.get(session.session_id).state == EXPIRED


def test_confirm_after_code_expiry_fails(tmp_path) -> None:
    store = _store(tmp_path, code_ttl_seconds=60)
    session = store.request_pairing("Alex's Phone", "phone", now=T0)
    _, code = store.issue_code(session.session_id, now=T0)
    store.verify_code(session.session_id, code, now=T0)
    with pytest.raises(PairingError, match="expired"):
        store.confirm(session.session_id, "laptop", now=T0 + timedelta(seconds=61))


def test_wrong_state_transitions_rejected(tmp_path) -> None:
    store = _store(tmp_path)
    session = store.request_pairing("Alex's Phone", "phone", now=T0)
    with pytest.raises(PairingError):
        store.verify_code(session.session_id, "123456", now=T0)  # no code yet
    with pytest.raises(PairingError):
        store.confirm(session.session_id, "laptop", now=T0)  # no code yet
    with pytest.raises(PairingError):
        store.issue_code("no-such-session", now=T0)
    with pytest.raises(PairingError):
        store.confirm(session.session_id, "watch", now=T0)  # bad side


def test_double_confirm_same_side_rejected(tmp_path) -> None:
    store = _store(tmp_path)
    session = store.request_pairing("Alex's Phone", "phone", now=T0)
    _, code = store.issue_code(session.session_id, now=T0)
    store.verify_code(session.session_id, code, now=T0)
    store.confirm(session.session_id, "laptop", now=T0)
    with pytest.raises(PairingError, match="already confirmed"):
        store.confirm(session.session_id, "laptop", now=T0)


# --- revocation ----------------------------------------------------------------

def test_revoke_paired_session_kills_auth(tmp_path) -> None:
    store = _store(tmp_path)
    session, _key = _paired(store)
    assert store.authenticate(session.session_id, now=T0) is True
    revoked = store.revoke(session.session_id, now=T0)
    assert revoked.state == REVOKED
    assert revoked.session_key == ""  # the key dies with the session
    assert store.authenticate(session.session_id, now=T0) is False
    assert store.session_key(session.session_id) is None


def test_revoked_session_can_never_authenticate_again(tmp_path) -> None:
    store = _store(tmp_path)
    session, _key = _paired(store)
    store.revoke(session.session_id, now=T0)
    # No transition out of REVOKED exists: confirm/issue/verify all fail.
    with pytest.raises(PairingError):
        store.issue_code(session.session_id, now=T0)
    with pytest.raises(PairingError):
        store.confirm(session.session_id, "laptop", now=T0)
    # Revoking again is a harmless no-op, still revoked.
    assert store.revoke(session.session_id, now=T0).state == REVOKED
    assert store.authenticate(session.session_id, now=T0) is False


def test_revoke_before_pairing(tmp_path) -> None:
    store = _store(tmp_path)
    session = store.request_pairing("Alex's Phone", "phone", now=T0)
    store.issue_code(session.session_id, now=T0)
    assert store.revoke(session.session_id, now=T0).state == REVOKED
    assert store.authenticate(session.session_id, now=T0) is False


def test_deny_is_terminal(tmp_path) -> None:
    store = _store(tmp_path)
    session = store.request_pairing("Alex's Phone", "phone", now=T0)
    assert store.deny(session.session_id).state == DENIED
    assert store.authenticate(session.session_id, now=T0) is False


def test_paired_session_expires_after_ttl(tmp_path) -> None:
    store = _store(tmp_path, session_ttl_seconds=3600)
    session, _key = _paired(store)
    assert store.authenticate(session.session_id, now=T0) is True
    later = T0 + timedelta(seconds=3601)
    assert store.authenticate(session.session_id, now=later) is False
    assert store.get(session.session_id).state == EXPIRED


def test_corrupt_store_file_starts_empty(tmp_path) -> None:
    bad = tmp_path / "pairing.json"
    bad.write_text("{not json", encoding="utf-8")
    store = PairingStore(str(bad))
    assert store.list_sessions() == []
    session = store.request_pairing("Alex's Phone", "phone", now=T0)
    assert session.state == REQUESTED
