"""UPI / SMS security gate (Phase 5.0, item 6.2).

The PIN gate is FAIL CLOSED on the real production paths:

* laptop: ``Assistant`` + ``AgentLoop`` refuse ``sensitive`` tools
  when no PIN is configured (or the session is locked) — the old
  "gate inactive until a PIN exists" behaviour is gone. The PIN
  hash persists in the local profile config (hash only, mode 0600)
  and the setup wizard can set it.
* phone: ``AndroidAssistant.check_pin`` refuses when no PIN hash is
  configured, which gates UPI payments, SMS send/reply and calls.
  SOS stays NOT PIN-gated by design.
* UPI: a zero / negative / over-cap amount never builds a link or
  reaches confirmation; the confirmation still shows the exact
  amount + payee + UPI ID.
* voiceprint alone never authorises a payment: ``voice_authorises``
  is always False, and the loop refuses a sensitive step with no
  PIN even when confirmation (auto_confirm) has been given.

All fixtures use fictional data (PIN "1234", contacts "Alex"/"Mom").
No test ever writes a plaintext PIN to a file or a log: the
assertions check the persisted files and the spoken replies for
the absence of the PIN value.
"""

from __future__ import annotations

import json
import math
import os
import stat
import sys

import pytest

from peter.agent import AgentLoop
from peter.config import Config, persist_pin_hash
from peter.pin import PinSession, hash_pin, verify_pin
from peter.tools.registry import Tool
from peter.voice.profiles import voice_authorises
from peter.wizard import run_setup_wizard

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "android"))

import peter_android as ja  # noqa: E402
from pa_core.upi import (  # noqa: E402
    MAX_UPI_AMOUNT,
    build_upi_link,
    parse_payment_command,
)

PIN = "1234"
WRONG_PIN = "0000"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

class FakeCtx:
    """Minimal ctx: records what handlers say."""

    def __init__(self, project_root="/tmp"):
        self.said: list[str] = []
        self.config = None
        self.project_root = project_root
        self.store = None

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


def _unlocked_session(pin=PIN, timeout_s=300):
    session = PinSession(timeout_s=timeout_s)
    assert session.unlock(pin, hash_pin(pin))
    return session


def _assistant(monkeypatch, tmp_path):
    """Assistant in text mode, profile + store confined to tmp."""
    from peter.assistant import Assistant

    monkeypatch.setenv("PETER_PROFILE_DIR", str(tmp_path / "profile"))
    return Assistant(Config.load(None), project_root=str(tmp_path),
                     text_mode=True)


def _android_ctx(answers=None, pin_config=None, monkeypatch=None,
                 tmp_path=None):
    """A real ``AndroidAssistant.check_pin`` on a bare instance.

    Built with ``object.__new__`` so no microphone/TTS/threads are
    started; only the attributes ``check_pin`` touches are set.
    ``pin_config`` is the content of the (temporary)
    ``peter_config.json`` the hash is loaded from.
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


class _AndroidFakeCtx:
    """Minimal stand-in for AndroidAssistant handlers (say/ask/pin)."""

    def __init__(self, answers=None, pin_ok=True):
        self.answers = list(answers or [])
        self.asked: list[str] = []
        self.said: list[str] = []
        self._pin_ok = pin_ok
        self.lang = "en"

    def _msg(self, key, **kwargs):
        return ja.msg(key, self.lang, **kwargs)

    def say(self, text):
        self.said.append(text)

    def ask(self, question):
        self.asked.append(question)
        return self.answers.pop(0) if self.answers else ""

    def check_pin(self):
        return self._pin_ok


# ---------------------------------------------------------------------------
# laptop: persistent PIN storage
# ---------------------------------------------------------------------------

def test_config_load_preserves_pin_hash(tmp_path) -> None:
    cfg_path = tmp_path / "config.json"
    stored = hash_pin(PIN)
    cfg_path.write_text(json.dumps({"user_name": "Alex",
                                    "pin_hash": stored}))
    cfg = Config.load(str(cfg_path))
    assert cfg.pin_hash == stored
    assert cfg.user_name == "Alex"
    assert verify_pin(PIN, cfg.pin_hash)
    assert not verify_pin(WRONG_PIN, cfg.pin_hash)


def test_config_pin_hash_is_not_settable_from_environment(
        tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_PIN_HASH", hash_pin(PIN))
    cfg = Config.load(str(tmp_path / "missing.json"))
    assert cfg.pin_hash == ""


def test_persist_pin_hash_preserves_other_keys_and_is_0600(tmp_path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"user_name": "Alex",
                                    "language": "en-IN"}))
    stored = hash_pin(PIN)
    written = persist_pin_hash(stored, path=str(cfg_path))
    assert written == str(cfg_path)
    data = json.loads(cfg_path.read_text())
    assert data["pin_hash"] == stored
    assert data["user_name"] == "Alex"
    assert data["language"] == "en-IN"
    assert PIN not in cfg_path.read_text()
    assert stat.S_IMODE(cfg_path.stat().st_mode) == 0o600
    # Clearing the hash removes the key instead of writing an empty one.
    assert persist_pin_hash("", path=str(cfg_path)) == str(cfg_path)
    assert "pin_hash" not in json.loads(cfg_path.read_text())


def test_assistant_set_pin_persists_and_survives_restart(
        monkeypatch, tmp_path) -> None:
    assistant = _assistant(monkeypatch, tmp_path)
    assert assistant.pin_configured is False
    assistant.set_pin(PIN)
    assert assistant.pin_configured is True
    assert assistant.pin_unlocked is False  # setting locks the session
    profile_cfg = tmp_path / "profile" / "config.json"
    assert profile_cfg.exists()
    data = json.loads(profile_cfg.read_text())
    assert verify_pin(PIN, data["pin_hash"])
    assert PIN not in profile_cfg.read_text()
    # A fresh Assistant loading the same profile is configured but
    # locked: the hash survived the restart, the unlock did not.
    fresh = _assistant(monkeypatch, tmp_path)
    assert fresh.pin_configured is True
    assert fresh.pin_unlocked is False
    assert fresh.unlock_pin(WRONG_PIN) is False
    assert fresh.pin_unlocked is False
    assert fresh.unlock_pin(PIN) is True
    assert fresh.pin_unlocked is True


# ---------------------------------------------------------------------------
# laptop: fail closed with no PIN / locked PIN
# ---------------------------------------------------------------------------

def test_assistant_refuses_sensitive_tool_when_no_pin_set(
        monkeypatch, tmp_path, capsys) -> None:
    assistant = _assistant(monkeypatch, tmp_path)
    assert assistant.pin_configured is False
    assistant.handle("call Alex")
    out = capsys.readouterr().out
    assert "No PIN is set" in out
    assert "setup wizard" in out
    assert "calling Alex" not in out
    assert PIN not in out


def test_assistant_refuses_sensitive_tool_when_pin_locked(
        monkeypatch, tmp_path, capsys) -> None:
    assistant = _assistant(monkeypatch, tmp_path)
    assistant.set_pin(PIN)
    assistant.handle("call Alex")
    out = capsys.readouterr().out
    assert "needs your PIN first" in out
    assert "calling Alex" not in out


def test_agent_loop_no_pin_configured_fails_closed() -> None:
    calls: list[str] = []
    loop = AgentLoop(ctx=FakeCtx(), tools=[_sensitive_tool(
        handler=lambda c, q: calls.append(q))], auto_confirm=True)
    run = loop.run("call Alex")
    assert run.status == "awaiting_pin"
    assert "No PIN is set" in (run.clarification or "")
    assert calls == []


def test_agent_loop_locked_pin_refused_even_after_confirmation() -> None:
    session = PinSession()  # configured PIN, never unlocked
    loop = AgentLoop(ctx=FakeCtx(), tools=[_sensitive_tool()],
                     pin_session=session, pin_configured=True)
    run = loop.run("call Alex")
    assert run.status == "awaiting_confirmation"
    confirmed = loop.confirm_and_run(run)
    assert confirmed.status == "awaiting_pin"
    assert "needs your PIN first" in (confirmed.clarification or "")


def test_agent_loop_no_pin_configured_refused_after_confirmation() -> None:
    loop = AgentLoop(ctx=FakeCtx(), tools=[_sensitive_tool()])
    run = loop.run("call Alex")
    assert run.status == "awaiting_confirmation"
    confirmed = loop.confirm_and_run(run)
    assert confirmed.status == "awaiting_pin"
    assert "No PIN is set" in (confirmed.clarification or "")


def test_agent_loop_unlocked_pin_runs_sensitive_tool() -> None:
    loop = AgentLoop(ctx=FakeCtx(), tools=[_sensitive_tool()],
                     auto_confirm=True,
                     pin_session=_unlocked_session(),
                     pin_configured=True)
    run = loop.run("call Alex")
    assert run.status == "done"


def test_voiceprint_alone_cannot_authorise_a_payment() -> None:
    # Voice is a hint only, never a credential — and the loop does
    # not even consult it: with no PIN configured a sensitive step
    # is refused even though confirmation was given (auto_confirm)
    # and a voice match would have passed.
    for action in ("pay", "send_sms", "call", "upi_pay"):
        assert voice_authorises(action) is False
    calls: list[str] = []
    loop = AgentLoop(ctx=FakeCtx(), tools=[_sensitive_tool(
        handler=lambda c, q: calls.append(q))], auto_confirm=True)
    run = loop.run("call Alex")
    assert run.status == "awaiting_pin"
    assert calls == []


def test_confirmed_llm_tool_call_needs_pin(monkeypatch, tmp_path,
                                           capsys) -> None:
    assistant = _assistant(monkeypatch, tmp_path)
    # No PIN: the confirmed function-call path refuses call_contact.
    assistant._execute_tool_call("call_contact", {"name": "Alex"})
    out = capsys.readouterr().out
    assert "No PIN is set" in out
    # PIN set + unlocked: the same call reaches the handler (no
    # contacts file in tmp, so it reports that — proof it ran).
    assistant.set_pin(PIN)
    assert assistant.unlock_pin(PIN)
    assistant._execute_tool_call("call_contact", {"name": "Alex"})
    out = capsys.readouterr().out
    assert "contacts file is empty" in out


def test_legacy_skill_call_path_is_pin_gated(tmp_path) -> None:
    from peter.skills import call_contact

    (tmp_path / "contacts.json").write_text(json.dumps(
        [{"name": "Alex", "number": "9876543210"}]))

    class PinCtx(FakeCtx):
        def __init__(self, configured, unlocked):
            super().__init__(project_root=str(tmp_path))
            self.pin_configured = configured
            self.pin_unlocked = unlocked

    ctx = PinCtx(configured=False, unlocked=False)
    call_contact(ctx, "call Alex")
    assert any("No PIN is set" in line for line in ctx.said)
    assert not any("9876543210" in line for line in ctx.said)

    ctx = PinCtx(configured=True, unlocked=False)
    call_contact(ctx, "call Alex")
    assert any("needs your PIN first" in line for line in ctx.said)
    assert not any("9876543210" in line for line in ctx.said)

    ctx = PinCtx(configured=True, unlocked=True)
    call_contact(ctx, "call Alex")
    assert any("9876543210" in line for line in ctx.said)

    # A context without PIN state (old fakes) keeps working.
    ctx = FakeCtx(project_root=str(tmp_path))
    call_contact(ctx, "call Alex")
    assert any("9876543210" in line for line in ctx.said)


# ---------------------------------------------------------------------------
# setup wizard: PIN step
# ---------------------------------------------------------------------------

def _wizard_answers(*values):
    it = iter(values)

    def ask(_prompt):
        return next(it)

    return ask


def test_wizard_sets_pin_hash_not_plaintext(tmp_path) -> None:
    result = run_setup_wizard(
        input_fn=_wizard_answers("Alex", "en", "", "", PIN, PIN),
        print_fn=lambda _msg: None,
        base_dir=str(tmp_path / "profile"),
    )
    stored = result["config"].get("pin_hash", "")
    assert stored
    assert verify_pin(PIN, stored)
    cfg_path = tmp_path / "profile" / "config.json"
    assert PIN not in cfg_path.read_text()
    assert stat.S_IMODE(cfg_path.stat().st_mode) == 0o600
    # The written config loads back with the PIN configured.
    assert Config.load(str(cfg_path)).pin_hash == stored


def test_wizard_mismatched_or_blank_pin_sets_no_pin(tmp_path) -> None:
    result = run_setup_wizard(
        input_fn=_wizard_answers("Alex", "en", "", "", PIN, WRONG_PIN),
        print_fn=lambda _msg: None,
        base_dir=str(tmp_path / "profile"),
    )
    assert "pin_hash" not in result["config"]
    result = run_setup_wizard(
        input_fn=_wizard_answers("Alex", "en", "", "", ""),
        print_fn=lambda _msg: None,
        base_dir=str(tmp_path / "profile2"),
    )
    assert "pin_hash" not in result["config"]


def test_wizard_rerun_keeps_existing_pin(tmp_path) -> None:
    base = str(tmp_path / "profile")
    first = run_setup_wizard(
        input_fn=_wizard_answers("Alex", "en", "", "", PIN, PIN),
        print_fn=lambda _msg: None, base_dir=base)
    stored = first["config"]["pin_hash"]
    # Re-running setup and skipping the PIN prompt must not unset it.
    second = run_setup_wizard(
        input_fn=_wizard_answers("Alex", "en", "", "", ""),
        print_fn=lambda _msg: None, base_dir=base)
    assert second["config"].get("pin_hash") == stored
    assert verify_pin(PIN, second["config"]["pin_hash"])


# ---------------------------------------------------------------------------
# phone: check_pin fails closed
# ---------------------------------------------------------------------------

def test_android_check_pin_refuses_when_no_pin_configured(
        monkeypatch, tmp_path) -> None:
    ctx = _android_ctx(monkeypatch=monkeypatch, tmp_path=tmp_path,
                       pin_config=None)
    assert ctx.check_pin() is False
    assert any("No PIN is set" in line for line in ctx.said)
    assert ctx.asked == []  # never even asks for a PIN that is not set


def test_android_check_pin_wrong_pin_refused_and_never_logged(
        monkeypatch, tmp_path) -> None:
    ctx = _android_ctx(answers=[PIN, PIN, PIN], monkeypatch=monkeypatch,
                       tmp_path=tmp_path,
                       pin_config={"pin_hash": hash_pin("5678")})
    assert ctx.check_pin() is False
    assert any("three times" in line.lower() or "Wrong PIN" in line
               for line in ctx.said)
    # The entered (wrong) PIN never appears in what was said.
    assert not any(PIN in line for line in ctx.said)


def test_android_check_pin_correct_pin_unlocks_for_five_minutes(
        monkeypatch, tmp_path) -> None:
    ctx = _android_ctx(answers=[PIN], monkeypatch=monkeypatch,
                       tmp_path=tmp_path,
                       pin_config={"pin_hash": hash_pin(PIN)})
    assert ctx.check_pin() is True
    assert len(ctx.asked) == 1
    # Second call inside the session asks nothing.
    assert ctx.check_pin() is True
    assert len(ctx.asked) == 1


def test_android_check_pin_legacy_hash_rehashed_on_unlock(
        monkeypatch, tmp_path) -> None:
    import hashlib

    legacy = hashlib.sha256(PIN.encode()).hexdigest()
    ctx = _android_ctx(answers=[PIN], monkeypatch=monkeypatch,
                       tmp_path=tmp_path,
                       pin_config={"pin_sha256": legacy})
    assert ctx.check_pin() is True
    data = json.loads((tmp_path / "peter_config.json").read_text())
    assert "pin_sha256" not in data
    assert verify_pin(PIN, data["pin_hash"])


def test_android_send_sms_blocked_without_pin_and_sent_with_pin(
        monkeypatch, tmp_path) -> None:
    seen: list = []
    monkeypatch.setattr(
        ja, "run_cmd",
        lambda args, timeout=10: (seen.append(args), (True, ""))[1])
    # No PIN configured: nothing is asked, nothing is sent.
    ctx = _android_ctx(monkeypatch=monkeypatch, tmp_path=tmp_path,
                       pin_config=None)
    ctx.check_speaker = lambda: True
    ja.send_sms(ctx, "send sms 9876543210 hello there")
    assert seen == []
    assert any("No PIN is set" in line for line in ctx.said)
    # PIN set + unlocked: the SMS intent is opened (user presses Send).
    ctx = _android_ctx(answers=[PIN], monkeypatch=monkeypatch,
                       tmp_path=tmp_path,
                       pin_config={"pin_hash": hash_pin(PIN)})
    ctx.check_speaker = lambda: True
    ja.send_sms(ctx, "send sms 9876543210 hello there")
    assert any(a[0] == "am" and "sms:9876543210" in " ".join(a)
               for a in seen)


def test_android_sos_still_not_pin_gated(monkeypatch, tmp_path) -> None:
    seen: list = []

    def fake_run_cmd(args, timeout=15):
        seen.append(args)
        if args[0] == "termux-location":
            return True, json.dumps({"latitude": 26.1,
                                     "longitude": 85.4})
        if args[0] == "termux-sms-send":
            return True, ""
        return False, "nope"

    monkeypatch.setattr(ja, "run_cmd", fake_run_cmd)
    sos_path = str(tmp_path / "emergency_contact.json")
    monkeypatch.setattr(ja, "SOS_PATH", sos_path)
    ja.save_emergency_contact(sos_path, "mom", "9876543210")
    # Deliberately no PIN configured: SOS must still go out.
    ctx = _android_ctx(answers=["yes"], monkeypatch=monkeypatch,
                       tmp_path=tmp_path, pin_config=None)
    ja.sos_emergency(ctx, "emergency")
    assert any(a[0] == "termux-sms-send" for a in seen)
    assert not any("No PIN is set" in line for line in ctx.said)


# ---------------------------------------------------------------------------
# phone: UPI amount / link validation
# ---------------------------------------------------------------------------

def test_build_upi_link_rejects_bad_payee_or_amount() -> None:
    with pytest.raises(ValueError):
        build_upi_link("not-a-upi-id", "rahul", 500)
    with pytest.raises(ValueError):
        build_upi_link("rahul@okhdfcbank", "rahul", 0)
    with pytest.raises(ValueError):
        build_upi_link("rahul@okhdfcbank", "rahul", -5)
    with pytest.raises(ValueError):
        build_upi_link("rahul@okhdfcbank", "rahul", math.inf)
    with pytest.raises(ValueError):
        build_upi_link("rahul@okhdfcbank", "rahul", math.nan)
    link = build_upi_link("rahul@okhdfcbank", "rahul", 500)
    assert link.startswith("upi://pay?")
    assert "am=500" in link


def test_upi_pay_refuses_zero_and_over_cap_amounts(
        monkeypatch, tmp_path) -> None:
    payees = tmp_path / "payees.json"
    payees.write_text(json.dumps({"mom": "mom@okhdfcbank"}))
    monkeypatch.setattr(ja, "PAYEES_PATH", str(payees))
    monkeypatch.setattr(ja, "run_cmd", lambda args, timeout=10: (True, ""))
    # The parser passes 0 through; the handler must refuse it.
    assert parse_payment_command("pay 0 to mom") == (0.0, "mom")
    for query in ("pay 0 to mom", "pay 150000 to mom"):
        ctx = _AndroidFakeCtx(answers=["yes"])
        ja.upi_pay(ctx, query)
        assert any("between" in line for line in ctx.said), query
        assert not any("upi://pay?" in line for line in ctx.said), query
    assert MAX_UPI_AMOUNT == 100000.0


def test_upi_pay_confirmation_shows_exact_amount_payee_and_id(
        monkeypatch, tmp_path) -> None:
    payees = tmp_path / "payees.json"
    payees.write_text(json.dumps({"mom": "mom@okhdfcbank"}))
    monkeypatch.setattr(ja, "PAYEES_PATH", str(payees))
    seen: list = []
    monkeypatch.setattr(
        ja, "run_cmd",
        lambda args, timeout=10: (seen.append(args), (True, ""))[1])
    ctx = _AndroidFakeCtx(answers=["yes"])
    ja.upi_pay(ctx, "pay 500 to mom")
    asked = " ".join(ctx.asked)
    assert "500" in asked
    assert "mom" in asked
    assert "mom@okhdfcbank" in asked
    assert any(a[0] == "termux-open" for a in seen)


def test_upi_pay_pin_gate_blocks(monkeypatch, tmp_path) -> None:
    payees = tmp_path / "payees.json"
    payees.write_text(json.dumps({"mom": "mom@okhdfcbank"}))
    monkeypatch.setattr(ja, "PAYEES_PATH", str(payees))
    ctx = _AndroidFakeCtx(pin_ok=False)
    ja.upi_pay(ctx, "pay 500 to mom")
    assert ctx.said == []
    assert ctx.asked == []
