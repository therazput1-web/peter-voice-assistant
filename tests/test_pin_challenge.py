"""PIN challenge before sensitive tools (Phase 4.1, P2 item 43).

Reuses the existing Argon2id PIN session (``peter.pin.PinSession``,
5-minute unlock) — nothing about PIN hashing or verification is
rebuilt here. A sensitive tool call from the assistant/agent path
requires a configured PIN and an active PIN session: locked,
expired, or not configured at all means the step never runs
(Phase 5.0 item 6.2 — fail closed; the old "no PIN configured
means the gate is inactive" behaviour is gone).

All fixtures use fictional data (PIN "1234", contact "Alex").
"""

import time

from peter.agent import AgentLoop
from peter.pin import PinSession, hash_pin
from peter.tools.registry import Tool


class FakeCtx:
    """Minimal ctx: records what handlers say."""

    def __init__(self):
        self.said: list[str] = []
        self.config = None
        self.project_root = "/tmp"

    def say(self, text):
        self.said.append(str(text))

    def t(self, key, **kwargs):
        return key + (f" {kwargs}" if kwargs else "")


def _sensitive_tool(handler=None):
    def _default(ctx, query):
        ctx.say("calling Alex")

    return Tool(name="call", description="Call a contact by name",
                keywords=("call",), permissions=("read", "sensitive"),
                handler=handler or _default)


def _unlocked_session(pin="1234", timeout_s=300):
    session = PinSession(timeout_s=timeout_s)
    assert session.unlock(pin, hash_pin(pin))
    return session


# -- agent loop ------------------------------------------------------

def test_sensitive_tool_without_pin_session_is_refused() -> None:
    ctx = FakeCtx()
    calls = []
    session = PinSession()  # never unlocked
    loop = AgentLoop(ctx=ctx, tools=[_sensitive_tool(
        handler=lambda c, q: calls.append(q))],
        auto_confirm=True, pin_session=session)
    run = loop.run("call Alex")
    assert run.status == "awaiting_pin"
    assert "PIN" in run.clarification
    assert calls == []  # the step never ran
    assert ctx.said == []


def test_sensitive_tool_with_valid_session_proceeds() -> None:
    ctx = FakeCtx()
    session = _unlocked_session()
    loop = AgentLoop(ctx=ctx, tools=[_sensitive_tool()],
                     auto_confirm=True, pin_session=session)
    run = loop.run("call Alex")
    assert run.status == "done"
    assert run.steps[0].status == "done"
    assert ctx.said


def test_sensitive_tool_without_any_pin_configured_fails_closed() -> None:
    # Phase 5.0 item 6.2: no session supplied = no PIN configured =
    # FAIL CLOSED. The nonce confirmation alone never authorises a
    # sensitive step, and the run must say a PIN has to be set.
    ctx = FakeCtx()
    loop = AgentLoop(ctx=ctx, tools=[_sensitive_tool()],
                     auto_confirm=True)
    run = loop.run("call Alex")
    assert run.status == "awaiting_pin"
    assert "No PIN is set" in (run.clarification or "")
    assert "setup wizard" in (run.clarification or "")
    assert ctx.said == []  # the step never ran


def test_pin_challenge_comes_after_confirmation_not_instead() -> None:
    # NOTE: confirm_and_run resolves the tool from the global
    # registry by name, so this test uses the real "call" tool and
    # watches what it says instead of a fake handler.
    ctx = FakeCtx()
    session = PinSession()  # locked
    loop = AgentLoop(ctx=ctx, tools=[_sensitive_tool()],
                     pin_session=session)
    run = loop.run("call Alex")
    # First the proposal (nonce confirmation), nothing executed.
    assert run.status == "awaiting_confirmation"
    assert ctx.said == []
    # The user confirms with the nonce — but the PIN is still
    # locked, so the step still does not run.
    confirmed = loop.confirm_and_run(run)
    assert confirmed.status == "awaiting_pin"
    assert ctx.said == []
    # Unlock, then a fresh run confirms and executes (the real call
    # handler reports the empty contacts file — proof it ran).
    assert session.unlock("1234", hash_pin("1234"))
    run2 = loop.run("call Alex")
    assert run2.status == "awaiting_confirmation"
    confirmed2 = loop.confirm_and_run(run2)
    assert confirmed2.status == "done"
    assert ctx.said


def test_expired_pin_session_is_refused(monkeypatch) -> None:
    ctx = FakeCtx()
    calls = []
    session = _unlocked_session()
    loop = AgentLoop(ctx=ctx, tools=[_sensitive_tool(
        handler=lambda c, q: calls.append(q))],
        auto_confirm=True, pin_session=session)
    # 5 minutes pass: the session expires (PinSession timeout).
    now = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: now + 301)
    try:
        assert session.is_unlocked() is False
        run = loop.run("call Alex")
    finally:
        monkeypatch.undo()
    assert run.status == "awaiting_pin"
    assert calls == []


def test_write_only_tool_needs_no_pin_session() -> None:
    # PIN is for sensitive tools only; a write tool needs the nonce
    # confirmation, not a PIN.
    ctx = FakeCtx()
    session = PinSession()  # locked
    tool = Tool(name="remember", description="Remember a fact",
                keywords=("remember",), permissions=("read", "write"),
                handler=lambda c, q: c.say("remembered"))
    loop = AgentLoop(ctx=ctx, tools=[tool], auto_confirm=True,
                     pin_session=session)
    run = loop.run("remember that my favourite colour is blue")
    assert run.status == "done"


# -- assistant -------------------------------------------------------

def _assistant(monkeypatch, tmp_path):
    """Assistant in text mode, profile + store confined to tmp."""
    from peter.assistant import Assistant
    from peter.config import Config

    monkeypatch.setenv("PETER_PROFILE_DIR", str(tmp_path / "profile"))
    return Assistant(Config.load(None), project_root=str(tmp_path),
                     text_mode=True)


def test_assistant_pin_session_inactive_until_pin_set(monkeypatch, tmp_path) -> None:
    # Phase 5.0 item 6.2: the session object always exists now, but
    # the gate is fail-closed until a PIN is configured: nothing
    # sensitive runs, and unlock has nothing to verify against.
    assistant = _assistant(monkeypatch, tmp_path)
    assert assistant.pin_configured is False
    assert assistant.pin_session is not None
    assert assistant.pin_unlocked is False
    allowed, reason = assistant.pin_gate()
    assert allowed is False
    assert "No PIN is set" in reason
    assert "setup wizard" in reason
    assert assistant.unlock_pin("1234") is False


def test_assistant_set_and_unlock_pin(monkeypatch, tmp_path) -> None:
    assistant = _assistant(monkeypatch, tmp_path)
    assistant.set_pin("1234")
    assert assistant.pin_configured is True
    assert assistant.pin_session is not None
    assert assistant.pin_unlocked is False
    assert assistant.unlock_pin("0000") is False
    assert assistant.pin_unlocked is False
    assert assistant.unlock_pin("1234") is True
    assert assistant.pin_unlocked is True
    assistant.lock_pin()
    assert assistant.pin_unlocked is False


def test_assistant_refuses_sensitive_tool_while_pin_locked(
        monkeypatch, tmp_path, capsys) -> None:
    assistant = _assistant(monkeypatch, tmp_path)
    assistant.set_pin("1234")
    assistant.handle("call Alex")
    out = capsys.readouterr().out
    assert "PIN" in out
    # The handler never ran: no contact lookup, no "calling" reply.
    assert "calling Alex" not in out


def test_assistant_runs_sensitive_tool_once_pin_unlocked(
        monkeypatch, tmp_path, capsys) -> None:
    assistant = _assistant(monkeypatch, tmp_path)
    assistant.set_pin("1234")
    assert assistant.unlock_pin("1234")
    assistant.handle("call Alex")
    out = capsys.readouterr().out
    assert "PIN" not in out
    # Handler ran: no contacts file in tmp, so it reports that.
    assert "contacts file is empty" in out


def test_assistant_voice_path_reports_pin_challenge(
        monkeypatch, tmp_path) -> None:
    assistant = _assistant(monkeypatch, tmp_path)
    assistant.set_pin("1234")
    reply = assistant._answer_via_agent("call Alex")
    assert "PIN" in reply
