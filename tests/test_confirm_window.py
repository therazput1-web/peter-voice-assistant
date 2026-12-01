"""Confirmation wall-clock validity window (Phase 4.1, P2 item 44).

A proposal is timestamped on issue and is only confirmable for
``CONFIRM_VALIDITY_S`` (5 minutes). A stale "yes <nonce>" — even
with the right code — is refused and the proposal is dropped.
Single-use still holds: a consumed nonce never confirms twice.
"""

import time

from peter.confirm import CONFIRM_VALIDITY_S, ConfirmationManager


def test_validity_window_is_five_minutes() -> None:
    assert CONFIRM_VALIDITY_S == 300


def test_propose_timestamps_the_proposal() -> None:
    manager = ConfirmationManager()
    before = time.time()
    manager.propose("add_expense", {"amount": 50})
    after = time.time()
    assert manager.pending is not None
    assert before <= manager.pending.issued_at <= after
    assert manager.pending.expired is False


def test_fresh_confirmation_confirms() -> None:
    manager = ConfirmationManager()
    nonce = manager.propose("add_expense", {"amount": 50})
    confirmed = manager.confirm(f"yes {nonce}")
    assert confirmed is not None
    assert confirmed.action == "add_expense"
    assert confirmed.args == {"amount": 50}
    assert manager.pending is None  # consumed


def test_expired_confirmation_is_refused_even_with_right_nonce() -> None:
    manager = ConfirmationManager()
    nonce = manager.propose("add_expense", {"amount": 50})
    # Age the proposal past the window (real clock, no patching).
    assert manager.pending is not None
    manager.pending.issued_at = time.time() - CONFIRM_VALIDITY_S - 1
    assert manager.pending.expired is True
    assert manager.confirm(f"yes {nonce}") is None
    assert manager.pending is None  # expired proposal is dropped


def test_confirmation_just_inside_the_window_still_works() -> None:
    manager = ConfirmationManager()
    nonce = manager.propose("add_expense", {"amount": 50})
    assert manager.pending is not None
    manager.pending.issued_at = time.time() - CONFIRM_VALIDITY_S + 5
    assert manager.pending.expired is False
    assert manager.confirm(f"yes {nonce}") is not None


def test_replay_is_rejected() -> None:
    manager = ConfirmationManager()
    nonce = manager.propose("add_expense", {"amount": 50})
    assert manager.confirm(f"yes {nonce}") is not None
    # Second use of the same nonce: nothing pending, nothing runs.
    assert manager.confirm(f"yes {nonce}") is None


def test_expired_proposal_can_never_be_confirmed_again() -> None:
    manager = ConfirmationManager()
    nonce = manager.propose("add_expense", {"amount": 50})
    assert manager.pending is not None
    manager.pending.issued_at = time.time() - CONFIRM_VALIDITY_S - 60
    assert manager.confirm(f"yes {nonce}") is None
    # Proposing again issues a FRESH nonce; the old one stays dead
    # (a wrong code drops the fresh proposal, by design).
    manager.propose("add_expense", {"amount": 50})
    assert manager.confirm(f"yes {nonce}") is None
    fresh_nonce = manager.propose("add_expense", {"amount": 50})
    assert fresh_nonce != nonce
    assert manager.confirm(f"yes {fresh_nonce}") is not None
