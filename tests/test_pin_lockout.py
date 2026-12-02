"""PIN brute-force protection (PETER 6.0, G3).

Policy under test (see ``peter/pin.py``): 5 consecutive failed
unlocks lock the PIN out — 60 s, then 5 minutes, then 15 minutes
(the cap) — and while locked out even the correct PIN is refused.
The counter and the lockout persist to ``pin_attempts.json`` in the
profile dir (0600, counts/timestamps only), so a restart does not
clear them. A successful unlock resets the counter and the
escalation; a lockout expiry resets the counter for a fresh window
but keeps the escalation level, so the legitimate user is never
locked out permanently.

Every test would FAIL without the fix: before G3 there was no
attempt counting at all, so 5 failures locked nothing out and no
state file existed.

All fixtures use fictional data (PIN "1234"). No test ever writes
a plaintext PIN to a file: the assertions check the persisted
state file for the ABSENCE of the PIN value.
"""

from __future__ import annotations

import json
import os
import stat
import sys
import time

from peter.agent import AgentLoop
from peter.config import Config
from peter.pin import (
    MAX_PIN_FAILURES,
    PIN_ATTEMPTS_FILENAME,
    PinSession,
    hash_pin,
)
from peter.tools.registry import Tool

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "android"))

import peter_android as ja  # noqa: E402

PIN = "1234"
WRONG_PIN = "0000"


class FakeClock:
    """A wall clock the test can move past a lockout."""

    def __init__(self, now: float = 1_000_000.0):
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _stored(pin: str = PIN) -> str:
    return hash_pin(pin)


def _fail_n(session: PinSession, stored: str, n: int,
            pin: str = WRONG_PIN) -> None:
    for _ in range(n):
        assert session.unlock(pin, stored) is False


# ---------------------------------------------------------------------------
# session level: lockout, expiry, escalation, reset
# ---------------------------------------------------------------------------

def test_five_failures_trigger_lockout_and_correct_pin_refused() -> None:
    session = PinSession()
    stored = _stored()
    _fail_n(session, stored, MAX_PIN_FAILURES - 1)
    assert session.is_locked_out() is False
    _fail_n(session, stored, 1)
    assert session.is_locked_out() is True
    assert session.lockout_remaining_s() > 0
    # Fail closed: the CORRECT pin is refused while locked out.
    assert session.unlock(PIN, stored) is False
    assert session.is_unlocked() is False


def test_lockout_expires_then_correct_pin_unlocks() -> None:
    clock = FakeClock()
    session = PinSession(clock=clock)
    stored = _stored()
    _fail_n(session, stored, MAX_PIN_FAILURES)
    assert session.is_locked_out() is True
    clock.advance(61.0)  # past the first (60 s) lockout
    assert session.is_locked_out() is False
    assert session.unlock(PIN, stored) is True
    assert session.is_unlocked() is True


def test_lockout_escalates_and_caps() -> None:
    clock = FakeClock()
    session = PinSession(clock=clock)
    stored = _stored()
    _fail_n(session, stored, MAX_PIN_FAILURES)
    assert session.lockout_remaining_s() == 60.0
    clock.advance(61.0)
    _fail_n(session, stored, MAX_PIN_FAILURES)
    assert session.lockout_remaining_s() == 300.0
    clock.advance(301.0)
    _fail_n(session, stored, MAX_PIN_FAILURES)
    assert session.lockout_remaining_s() == 900.0
    clock.advance(901.0)
    _fail_n(session, stored, MAX_PIN_FAILURES)
    # Capped at 15 minutes — it never grows past the ladder's end.
    assert session.lockout_remaining_s() == 900.0


def test_successful_unlock_resets_counter_and_escalation() -> None:
    clock = FakeClock()
    session = PinSession(clock=clock)
    stored = _stored()
    _fail_n(session, stored, MAX_PIN_FAILURES - 1)
    assert session.unlock(PIN, stored) is True
    assert session.failure_count() == 0
    # Four more failures after a success do NOT lock out: the
    # counter really reset instead of accumulating across unlocks.
    _fail_n(session, stored, MAX_PIN_FAILURES - 1)
    assert session.is_locked_out() is False
    assert session.unlock(PIN, stored) is True
    # ... and the escalation reset too: the next lockout is the
    # first (60 s) one again, not a longer one.
    _fail_n(session, stored, MAX_PIN_FAILURES)
    assert session.lockout_remaining_s() == 60.0


def test_attempts_while_locked_do_not_extend_lockout() -> None:
    clock = FakeClock()
    session = PinSession(clock=clock)
    stored = _stored()
    _fail_n(session, stored, MAX_PIN_FAILURES)
    locked_until = clock.now + 60.0
    clock.advance(30.0)
    assert session.unlock(PIN, stored) is False
    assert session.unlock(WRONG_PIN, stored) is False
    clock.now = locked_until + 1.0
    assert session.is_locked_out() is False
    assert session.unlock(PIN, stored) is True


def test_lockout_expiry_keeps_escalation_level() -> None:
    # After the first lockout expires the user gets a fresh window
    # of 5 attempts — but the NEXT lockout is longer (300 s), so
    # repeated guessing keeps getting slower.
    clock = FakeClock()
    session = PinSession(clock=clock)
    stored = _stored()
    _fail_n(session, stored, MAX_PIN_FAILURES)
    clock.advance(61.0)
    assert session.is_locked_out() is False
    assert session.failure_count() == 0
    _fail_n(session, stored, MAX_PIN_FAILURES)
    assert session.lockout_remaining_s() == 300.0


# ---------------------------------------------------------------------------
# persistence: restart, file mode, corrupt file
# ---------------------------------------------------------------------------

def test_state_survives_restart(tmp_path) -> None:
    state_path = str(tmp_path / PIN_ATTEMPTS_FILENAME)
    stored = _stored()
    first = PinSession(state_path=state_path)
    _fail_n(first, stored, MAX_PIN_FAILURES)
    assert first.is_locked_out() is True
    # A fresh session pointing at the same file — the "restart" —
    # is still locked out, and the correct PIN is still refused.
    second = PinSession(state_path=state_path)
    assert second.is_locked_out() is True
    assert second.unlock(PIN, stored) is False
    assert second.is_unlocked() is False


def test_state_file_is_0600_and_holds_no_pin_or_hash(tmp_path) -> None:
    state_path = tmp_path / PIN_ATTEMPTS_FILENAME
    session = PinSession(state_path=str(state_path))
    stored = _stored()
    _fail_n(session, stored, MAX_PIN_FAILURES)
    assert state_path.exists()
    assert stat.S_IMODE(state_path.stat().st_mode) == 0o600
    text = state_path.read_text()
    assert PIN not in text
    assert WRONG_PIN not in text
    assert stored not in text
    assert "pin_hash" not in text
    data = json.loads(text)
    assert set(data) == {"failures", "locked_until", "lockout_count"}
    assert data["lockout_count"] == 1
    assert data["locked_until"] is not None


def test_corrupt_state_file_is_treated_as_fresh(tmp_path) -> None:
    state_path = tmp_path / PIN_ATTEMPTS_FILENAME
    state_path.write_text("{not json at all")
    session = PinSession(state_path=str(state_path))
    stored = _stored()
    # The corrupt counter degrades — it never unlocks anything.
    assert session.is_locked_out() is False
    assert session.unlock(WRONG_PIN, stored) is False
    assert session.unlock(PIN, stored) is True
    assert session.is_unlocked() is True


# ---------------------------------------------------------------------------
# assistant level: the real wiring (profile dir, restart)
# ---------------------------------------------------------------------------

def _assistant(monkeypatch, tmp_path):
    """Assistant in text mode, profile + store confined to tmp."""
    from peter.assistant import Assistant

    monkeypatch.setenv("PETER_PROFILE_DIR", str(tmp_path / "profile"))
    return Assistant(Config.load(None), project_root=str(tmp_path),
                     text_mode=True)


def test_assistant_lockout_persists_across_restart(
        monkeypatch, tmp_path) -> None:
    assistant = _assistant(monkeypatch, tmp_path)
    assistant.set_pin(PIN)
    for _ in range(MAX_PIN_FAILURES):
        assert assistant.unlock_pin(WRONG_PIN) is False
    assert assistant.pin_session.is_locked_out() is True
    assert assistant.unlock_pin(PIN) is False  # correct PIN refused
    allowed, reason = assistant.pin_gate()
    assert allowed is False
    assert "locked" in reason.lower()
    # A fresh Assistant loading the same profile is still locked
    # out: the lockout survived the restart, not just the object.
    fresh = _assistant(monkeypatch, tmp_path)
    assert fresh.pin_configured is True
    assert fresh.pin_session.is_locked_out() is True
    assert fresh.unlock_pin(PIN) is False
    allowed, reason = fresh.pin_gate()
    assert allowed is False
    assert "locked" in reason.lower()


def test_assistant_unlock_works_after_lockout_expiry(
        monkeypatch, tmp_path) -> None:
    assistant = _assistant(monkeypatch, tmp_path)
    assistant.set_pin(PIN)
    for _ in range(MAX_PIN_FAILURES):
        assert assistant.unlock_pin(WRONG_PIN) is False
    assert assistant.pin_session.is_locked_out() is True
    # Simulate the lockout expiring (wall-clock state, edited as a
    # test would move time): the persisted lockout is in the past.
    state_path = tmp_path / "profile" / PIN_ATTEMPTS_FILENAME
    data = json.loads(state_path.read_text())
    data["locked_until"] = time.time() - 1.0
    state_path.write_text(json.dumps(data))
    fresh = _assistant(monkeypatch, tmp_path)
    assert fresh.unlock_pin(PIN) is True
    assert fresh.pin_unlocked is True


def test_assistant_set_pin_clears_lockout(monkeypatch, tmp_path) -> None:
    assistant = _assistant(monkeypatch, tmp_path)
    assistant.set_pin(PIN)
    for _ in range(MAX_PIN_FAILURES):
        assert assistant.unlock_pin(WRONG_PIN) is False
    assert assistant.pin_session.is_locked_out() is True
    # A PIN (re)set is an owner action: the new PIN starts clean.
    assistant.set_pin(PIN)
    assert assistant.pin_session.is_locked_out() is False
    assert assistant.unlock_pin(PIN) is True


# ---------------------------------------------------------------------------
# agent loop: a locked-out session refuses the sensitive step
# ---------------------------------------------------------------------------

class _FakeCtx:
    """Minimal ctx: records what handlers say."""

    def __init__(self):
        self.said: list[str] = []
        self.config = None
        self.project_root = "/tmp"

    def say(self, text):
        self.said.append(str(text))

    def t(self, key, **kwargs):
        return key + (f" {kwargs}" if kwargs else "")


def test_agent_loop_refuses_sensitive_step_while_locked_out() -> None:
    session = PinSession()
    stored = _stored()
    _fail_n(session, stored, MAX_PIN_FAILURES)
    assert session.is_locked_out() is True
    tool = Tool(name="call", description="Call a contact by name",
                keywords=("call",), permissions=("read", "sensitive"),
                handler=lambda c, q: c.say("calling Alex"))
    loop = AgentLoop(ctx=_FakeCtx(), tools=[tool], auto_confirm=True,
                     pin_session=session)
    run = loop.run("call Alex")
    assert run.status == "awaiting_pin"
    assert "locked" in (run.clarification or "").lower()


# ---------------------------------------------------------------------------
# phone: AndroidAssistant.check_pin counts attempts across restarts
# ---------------------------------------------------------------------------

def _android_ctx(answers=None, pin_config=None, monkeypatch=None,
                 tmp_path=None):
    """A real ``AndroidAssistant.check_pin`` on a bare instance.

    Built with ``object.__new__`` so no microphone/TTS/threads are
    started; only the attributes ``check_pin`` touches are set.
    ``PIN_CONFIG_PATH`` is pointed at tmp so the brute-force state
    file lands in tmp too (it lives next to the PIN config).
    """
    if monkeypatch is not None and tmp_path is not None:
        cfg = tmp_path / "peter_config.json"
        if pin_config is None:
            if cfg.exists():
                cfg.unlink()
        else:
            cfg.write_text(json.dumps(pin_config))
        monkeypatch.setattr(ja, "PIN_CONFIG_PATH", str(cfg))
    inst = object.__new__(ja.AndroidAssistant)
    inst.lang = "en"
    inst._pin_session = None
    inst._telegram_mode = False
    said: list[str] = []
    asked: list[str] = []
    inst.said = said
    inst.asked = asked
    inst.say = said.append
    inst._msg = lambda key, **kw: ja.msg(key, "en", **kw)
    _answers = list(answers or [])

    def _ask(question):
        asked.append(question)
        return _answers.pop(0) if _answers else ""

    inst.ask = _ask
    return inst


def test_android_check_pin_locks_out_after_five_wrong_answers(
        monkeypatch, tmp_path) -> None:
    # One check_pin call asks up to 3 times: two calls with wrong
    # answers reach the 5-failure threshold mid-way through the
    # second call, and the correct PIN is refused after that.
    ctx = _android_ctx(answers=[WRONG_PIN] * 3, monkeypatch=monkeypatch,
                       tmp_path=tmp_path,
                       pin_config={"pin_hash": hash_pin(PIN)})
    assert ctx.check_pin() is False
    ctx2 = _android_ctx(answers=[WRONG_PIN] * 3, monkeypatch=monkeypatch,
                        tmp_path=tmp_path,
                        pin_config={"pin_hash": hash_pin(PIN)})
    assert ctx2.check_pin() is False
    # A fresh instance — the "restart" — still refuses the correct
    # PIN without even asking for it, and says why.
    ctx3 = _android_ctx(answers=[PIN], monkeypatch=monkeypatch,
                        tmp_path=tmp_path,
                        pin_config={"pin_hash": hash_pin(PIN)})
    assert ctx3.check_pin() is False
    assert ctx3.asked == []  # never asked: locked out before asking
    assert any("Too many wrong" in line for line in ctx3.said)
    assert not any(PIN in line for line in ctx3.said)
    state_path = tmp_path / PIN_ATTEMPTS_FILENAME
    assert state_path.exists()
    assert stat.S_IMODE(state_path.stat().st_mode) == 0o600
    assert PIN not in state_path.read_text()


def test_android_check_pin_unlocks_after_lockout_expiry(
        monkeypatch, tmp_path) -> None:
    ctx = _android_ctx(answers=[WRONG_PIN] * 3, monkeypatch=monkeypatch,
                       tmp_path=tmp_path,
                       pin_config={"pin_hash": hash_pin(PIN)})
    assert ctx.check_pin() is False
    ctx2 = _android_ctx(answers=[WRONG_PIN] * 3, monkeypatch=monkeypatch,
                        tmp_path=tmp_path,
                        pin_config={"pin_hash": hash_pin(PIN)})
    assert ctx2.check_pin() is False
    # Simulate the lockout expiring, then the correct PIN works.
    state_path = tmp_path / PIN_ATTEMPTS_FILENAME
    data = json.loads(state_path.read_text())
    data["locked_until"] = time.time() - 1.0
    state_path.write_text(json.dumps(data))
    ctx3 = _android_ctx(answers=[PIN], monkeypatch=monkeypatch,
                        tmp_path=tmp_path,
                        pin_config={"pin_hash": hash_pin(PIN)})
    assert ctx3.check_pin() is True
