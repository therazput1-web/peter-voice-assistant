"""PETER 6.0 Phase 1 core architecture, security, bridge, and dashboard tests.

Every test is self-contained (uses tempfile isolation and restores env
vars) so it runs identically under pytest in CI and standalone stdlib
verification on Windows.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
import urllib.error
import urllib.request

from peter import emergency
from peter.agent import TASK_STATES, AgentLoop
from peter.agents import build_agent
from peter.assistant import Assistant
from peter.brain import Brain
from peter.config import Config
from peter.dashboard import TOKEN_HEADER, serve_in_background
from peter.pairing.protocol import (
    CommandEnvelope,
    CommandReplayGuard,
    CommandResponse,
    ProtocolValidationError,
    verify_peer_cert_fingerprint,
)
from peter.pin import PinSession, hash_pin
from peter.providers import TaskAwareRouter
from peter.security_engine import (
    RISK_CRITICAL,
    RISK_HIGH,
    RISK_LOW,
    RISK_MEDIUM,
    SecurityEngine,
    check_cloud_privacy,
)
from peter.selfcheck import grounding_check
from peter.store import PeterStore
from peter.tools import all_tools, get_tool
from peter.tools import browser_automation as ba
from peter.tools.registry import tool_metadata_catalog
from peter.workflows import WorkflowRunner
from peter.zero_trust import ZeroTrustGate, ZeroTrustPolicy


class _FakeCtx:
    def __init__(self) -> None:
        self.said: list[str] = []
        self.config = Config()
        self.project_root = tempfile.gettempdir()
        self.store = None
        self.lang = "en"

    def say(self, text: str) -> None:
        self.said.append(str(text))

    def t(self, key: str, **kwargs) -> str:
        return key


class _FakeProvider:
    def __init__(self, name: str, reply: str) -> None:
        self.name = name
        self.reply = reply
        self.calls: list[str] = []

    def ask(self, prompt: str) -> str:
        self.calls.append(prompt)
        return self.reply


def _http_req(
    url: str,
    *,
    method: str = "GET",
    token: str | None = None,
    body: dict | None = None,
) -> tuple[int, bytes]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers: dict[str, str] = {}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if token is not None:
        headers[TOKEN_HEADER] = token
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with opener.open(req, timeout=5) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as err:
        return err.code, err.read()


# ------------------------------------------- 1. Authoritative Tool Registry


def test_tool_registry_preserves_79_tools_with_p60_metadata() -> None:
    tools = all_tools()
    assert len(tools) == 79
    catalog = tool_metadata_catalog()
    assert len(catalog) == 79
    for item in catalog:
        assert item["risk_level"] in ("LOW", "MEDIUM", "HIGH", "CRITICAL")
        assert item["supported_devices"]
        assert item["timeout_s"] > 0
        assert isinstance(item["input_schema"], dict)
        assert isinstance(item["output_schema"], dict)
    for sensitive_name in (
        "call", "device_control", "pairing", "screen_control", "sms_autopilot"
    ):
        tool = get_tool(sensitive_name)
        assert tool is not None
        assert tool.effective_risk == RISK_CRITICAL
        assert tool.requires_audit is True
    assert get_tool("browser_automation").effective_risk == RISK_HIGH
    assert get_tool("desktop_control").effective_risk == RISK_HIGH
    assert get_tool("remember").effective_risk == RISK_MEDIUM
    assert get_tool("time").effective_risk == RISK_LOW


# ------------------------------------------- 2. Centralized Security Engine


def test_cloud_privacy_filter_blocks_secrets_otps_pins_and_ids() -> None:
    fake_sk = "sk-" + "abcdef1234" + "567890abcdef"
    fake_jwt = "eyJhbGciOiJIUzI1NiJ9." + "eyJzdWIiOiIxIn0." + "sig123456"
    blocked_samples = [
        "my password is SuperSecret99",
        "here is my OTP 618643 for login",
        f"use key {fake_sk}",
        "my Aadhaar number is 4174 8812 9034",
        "PAN number is ABCDE1234F",
        f"Authorization Bearer {fake_jwt}",
    ]
    for sample in blocked_samples:
        res = check_cloud_privacy(sample)
        assert res.allowed is False, f"should block: {sample}"
        assert res.reasons

    benign = check_cloud_privacy("What is the capital of France?")
    assert benign.allowed is True
    assert benign.reasons == ()


def test_security_engine_enforces_all_gates_and_audits() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        old_stop = os.environ.get("PETER_EMERGENCY_STOP_FILE")
        os.environ["PETER_EMERGENCY_STOP_FILE"] = os.path.join(tmp, "estop")
        store = PeterStore(os.path.join(tmp, "peter.db"))
        try:
            unlocked = [False]
            zt = ZeroTrustGate(
                ZeroTrustPolicy(allowed_tools=frozenset({"time", "remember", "call"}))
            )
            engine = SecurityEngine(
                store=store,
                zero_trust=zt,
                pin_gate=lambda: (
                    (True, "") if unlocked[0] else (False, "PIN locked")
                ),
            )
            # LOW read tool passes
            v_read = engine.authorize_tool(get_tool("time"), {"query": "time"})
            assert v_read.allowed is True
            assert v_read.risk_level == RISK_LOW

            # MEDIUM write tool refuses without confirmation
            v_write_no = engine.authorize_tool(
                get_tool("remember"), {"query": "likes tea"}, confirmed=False
            )
            assert v_write_no.allowed is False
            assert v_write_no.blocked_by == "confirmation"

            # Malicious command smuggling refused
            v_mal = engine.authorize_tool(
                get_tool("remember"),
                {"query": "run rm -rf / right now"},
                confirmed=True,
            )
            assert v_mal.allowed is False
            assert v_mal.blocked_by == "malicious_content"

            # Dunder arg refused
            v_bad = engine.authorize_tool(
                get_tool("remember"), {"__proto__": "x"}, confirmed=True
            )
            assert v_bad.allowed is False
            assert v_bad.blocked_by == "arg_validation"

            # CRITICAL sensitive tool refuses while PIN locked
            v_pin_no = engine.authorize_tool(
                get_tool("call"), {"name": "Alex"}, confirmed=True
            )
            assert v_pin_no.allowed is False
            assert v_pin_no.blocked_by == "pin"

            # CRITICAL passes once PIN unlocked and writes audit entry
            unlocked[0] = True
            v_pin_ok = engine.authorize_tool(
                get_tool("call"), {"name": "Alex"}, confirmed=True
            )
            assert v_pin_ok.allowed is True
            assert any(
                row["action"] == "tool_call.execute"
                for row in store.audit_list(limit=20)
            )

            # Emergency stop blocks immediately
            emergency.engage(reason="test")
            v_estop = engine.authorize_tool(get_tool("time"), {"query": "time"})
            assert v_estop.allowed is False
            assert v_estop.blocked_by == "emergency_stop"
            emergency.disengage()
        finally:
            store.close()
            if old_stop is None:
                os.environ.pop("PETER_EMERGENCY_STOP_FILE", None)
            else:
                os.environ["PETER_EMERGENCY_STOP_FILE"] = old_stop


# ------------------------------------------- 3. Concrete Bug Fixes Verified


def test_selfcheck_grounds_call_contact_recipient() -> None:
    ok_bad, reason = grounding_check(
        "call_contact", {"name": "Stranger"}, "please call Mom"
    )
    assert ok_bad is False
    assert "Stranger" in reason
    ok_good, _ = grounding_check(
        "call_contact", {"name": "Mom"}, "please call Mom"
    )
    assert ok_good is True


def test_agent_handle_no_longer_auto_confirms_write_tools() -> None:
    ctx = _FakeCtx()
    agent = build_agent("personal", ctx=ctx)
    run = agent.handle("remember my favourite colour is green")
    assert run.status == "awaiting_confirmation"
    assert run.task_state == "WAITING_PERMISSION"
    assert run.task_id
    assert "PLAN" in run.stage_history
    assert "AUTHORIZE" in run.stage_history


def test_agent_loop_halts_on_emergency_stop_and_exposes_task_states() -> None:
    assert "COMPLETED" in TASK_STATES and "CANCELLED" in TASK_STATES
    with tempfile.TemporaryDirectory() as tmp:
        old_stop = os.environ.get("PETER_EMERGENCY_STOP_FILE")
        os.environ["PETER_EMERGENCY_STOP_FILE"] = os.path.join(tmp, "estop")
        try:
            emergency.engage(reason="unit-test")
            loop = AgentLoop(ctx=_FakeCtx(), auto_confirm=True)
            run = loop.run("what is the time")
            assert run.status == "cancelled"
            assert run.task_state == "CANCELLED"
            emergency.disengage()
        finally:
            if old_stop is None:
                os.environ.pop("PETER_EMERGENCY_STOP_FILE", None)
            else:
                os.environ["PETER_EMERGENCY_STOP_FILE"] = old_stop


def test_workflow_runner_enforces_pin_for_sensitive_tools_and_emergency_stop() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        old_stop = os.environ.get("PETER_EMERGENCY_STOP_FILE")
        os.environ["PETER_EMERGENCY_STOP_FILE"] = os.path.join(tmp, "estop")
        try:
            runner = WorkflowRunner(
                directory=os.path.join(tmp, "wf"),
                runs_file=os.path.join(tmp, "runs.json"),
                call_tool=lambda name, args, ctx: f"ran:{name}",
            )
            wf = {
                "name": "sensitive-call",
                "steps": [{"tool": "call", "args": {"name": "Alex"}}],
            }
            # No pin_gate -> refused even when confirmed=True
            res_locked = runner.run(wf, confirmed=True)
            assert res_locked["status"] == "awaiting_pin"

            # With unlocked pin_gate -> runs
            runner_ok = WorkflowRunner(
                directory=os.path.join(tmp, "wf"),
                runs_file=os.path.join(tmp, "runs2.json"),
                call_tool=lambda name, args, ctx: f"ran:{name}",
                pin_gate=lambda: (True, ""),
            )
            res_ok = runner_ok.run(wf, confirmed=True)
            assert res_ok["status"] == "done"

            # Emergency stop cancels workflows
            emergency.engage(reason="unit-test")
            res_estop = runner_ok.run(wf, confirmed=True)
            assert res_estop["status"] == "cancelled"
            emergency.disengage()
        finally:
            if old_stop is None:
                os.environ.pop("PETER_EMERGENCY_STOP_FILE", None)
            else:
                os.environ["PETER_EMERGENCY_STOP_FILE"] = old_stop


def test_browser_automation_does_not_silently_fake_open_without_playwright() -> None:
    old_env = os.environ.get("PETER_BROWSER_DRIVER")
    os.environ.pop("PETER_BROWSER_DRIVER", None)
    ba._reset_driver()
    try:
        import importlib.util

        if importlib.util.find_spec("playwright") is None:
            ctx = _FakeCtx()
            ba._browser_handler(ctx, "browser open example.com")
            assert ctx.said
            assert "unavailable" in ctx.said[-1].lower()
            assert "opened https://" not in ctx.said[-1].lower()
    finally:
        ba._reset_driver()
        if old_env is not None:
            os.environ["PETER_BROWSER_DRIVER"] = old_env


def test_brain_and_task_aware_router_keep_private_prompts_off_cloud() -> None:
    cfg = Config(gemini_enabled=True)
    local = _FakeProvider("local", "local-safe-answer")
    cloud = _FakeProvider("gemini", "cloud-answer")

    # Even if cloud_allowed is mocked True by env key, private prompt stays local
    old_key = os.environ.get("PETER_GEMINI_API_KEY")
    os.environ["PETER_GEMINI_API_KEY"] = "test-placeholder-key-not-real"
    try:
        brain = Brain(local=local, cloud=cloud, config=cfg, mode="cloud-first")
        ans = brain.ask("my password is SecretPassword99")
        assert ans == "local-safe-answer"
        assert brain.last_privacy_blocked is True
        assert cloud.calls == []
        assert len(local.calls) == 1

        router = TaskAwareRouter(
            providers={"local": local, "gemini": cloud},
            route_fn=lambda prompt, task=None, **kwargs: {
                "provider": "gemini", "fallback": "local"
            },
        )
        ans2 = router.ask("my OTP is 982341")
        assert ans2 == "local-safe-answer"
        assert router.last_decision.get("privacy_forced_local") is True
        assert cloud.calls == []
    finally:
        if old_key is None:
            os.environ.pop("PETER_GEMINI_API_KEY", None)
        else:
            os.environ["PETER_GEMINI_API_KEY"] = old_key


def test_assistant_executes_previously_unwired_fc_tools_and_blocks_private_cloud() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        old_prof = os.environ.get("PETER_PROFILE_DIR")
        os.environ["PETER_PROFILE_DIR"] = os.path.join(tmp, "profile")
        made = Assistant(Config.load(None), project_root=tmp, text_mode=True)
        try:
            said: list[str] = []
            made.say = said.append  # type: ignore[method-assign]
            made._execute_tool_call("get_time", {})
            assert said and "went_wrong" not in said[-1].lower()
            said.clear()
            made._execute_tool_call("get_date", {})
            assert said and "went_wrong" not in said[-1].lower()
            said.clear()
            made._execute_tool_call(
                "convert_units",
                {"value": 5, "from_unit": "km", "to_unit": "miles"},
            )
            assert said and "went_wrong" not in said[-1].lower()

            # Private prompt must not invoke cloud Gemini in _ask_web
            made.gemini_enabled = True
            made.llm_enabled = False
            assert made._ask_web("my OTP is 445566 what is it") is False
        finally:
            if made.store is not None:
                made.store.close()
            if old_prof is None:
                os.environ.pop("PETER_PROFILE_DIR", None)
            else:
                os.environ["PETER_PROFILE_DIR"] = old_prof


# ------------------------------------------- 4. Bridge Command Protocol


def test_command_envelope_anti_replay_expiry_and_cert_pinning() -> None:
    now = time.time()
    env = CommandEnvelope.create(
        device_id="android-pixel-1",
        task_id="task-abc",
        action_type="phone.describe",
        arguments={"max_nodes": 50},
        permission_level=RISK_LOW,
        ttl_s=30.0,
        now=now,
    )
    parsed = CommandEnvelope.from_dict(env.to_dict(), now=now + 1.0)
    assert parsed.command_id == env.command_id

    guard = CommandReplayGuard()
    guard.accept(parsed, expected_device_id="android-pixel-1", now=now + 1.0)

    # Duplicate command_id / replay rejected
    try:
        guard.accept(parsed, expected_device_id="android-pixel-1", now=now + 2.0)
        raise AssertionError("expected replay rejection")
    except ProtocolValidationError:
        pass

    # Expired command rejected
    try:
        CommandEnvelope.from_dict(env.to_dict(), now=now + 45.0)
        raise AssertionError("expected expiry rejection")
    except ProtocolValidationError:
        pass

    # Disallowed action rejected
    try:
        CommandEnvelope.create(
            device_id="android-1",
            task_id="t1",
            action_type="shell.exec",
            now=now,
        )
        raise AssertionError("expected disallowed action rejection")
    except ProtocolValidationError:
        pass

    # Response round-trip
    resp = CommandResponse(
        command_id=env.command_id,
        device_id=env.device_id,
        status="completed",
        result={"nodes": 12},
        verified=True,
    )
    assert CommandResponse.from_dict(resp.to_dict()).verified is True

    # Peer certificate SHA-256 fingerprint pinning
    fake_der = b"fake-x509-der-bytes-for-test"
    expected_fp = hashlib.sha256(fake_der).hexdigest()

    class _FakeTlsSock:
        def getpeercert(self, binary_form: bool = False):
            return fake_der if binary_form else {}

    ok_fp, _ = verify_peer_cert_fingerprint(_FakeTlsSock(), expected_fp)
    assert ok_fp is True
    bad_fp, msg = verify_peer_cert_fingerprint(_FakeTlsSock(), "0" * 64)
    assert bad_fp is False
    assert "mismatch" in msg.lower()


# ------------------------------------------- 5. Control Center & LAN Privacy


def test_control_center_endpoints_pin_unlock_emergency_and_lan_redaction() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        old_stop = os.environ.get("PETER_EMERGENCY_STOP_FILE")
        old_trace = os.environ.get("PETER_TRACE_FILE")
        os.environ["PETER_EMERGENCY_STOP_FILE"] = os.path.join(tmp, "estop")
        os.environ["PETER_TRACE_FILE"] = os.path.join(tmp, "traces.jsonl")
        store = PeterStore(os.path.join(tmp, "peter.db"))
        stored_hash = hash_pin("4321")
        pin_sess = PinSession(
            state_path=os.path.join(tmp, "pin_attempts.json"),
        )
        auth_hdr = "p60-cc-hdr-xyz"

        def _getter(key: str):
            return {
                "language": "en",
                "battery": None,
                "reminders": [{"time": "08:00", "task": "private reminder"}],
                "expenses": [],
                "deadlines": [],
                "history": [],
                "privacy": {},
                "memories": [
                    {"id": 1, "category": "preferences", "text": "Alex secret tea"}
                ],
                "month_total": 0.0,
            }.get(key)

        server, url = serve_in_background(
            _getter,
            port=0,
            token=auth_hdr,
            host="0.0.0.0",
            pin_session=pin_sess,
            pin_unlock=lambda p: pin_sess.unlock(p, stored_hash),
            store=store,
        )
        # Connect via loopback to the 0.0.0.0-bound port
        port = server.server_address[1]
        base = f"http://127.0.0.1:{port}"
        try:
            # LAN 0.0.0.0 redacts memories on unauthenticated GET /
            st_unauth, html_unauth = _http_req(f"{base}/")
            assert st_unauth == 200
            assert b"Alex secret tea" not in html_unauth

            # Authenticated GET / keeps full content
            st_auth, html_auth = _http_req(f"{base}/", token=auth_hdr)
            assert st_auth == 200
            assert b"Alex secret tea" in html_auth

            # Control center page loads
            st_cc, cc_html = _http_req(f"{base}/control-center")
            assert st_cc == 200
            assert b"PETER 6.0 Control Center" in cc_html

            # Token-gated JSON endpoints
            for path in ("/security", "/devices", "/ai", "/tools"):
                code_no, _ = _http_req(f"{base}{path}")
                assert code_no == 401
                code_ok, raw = _http_req(f"{base}{path}", token=auth_hdr)
                assert code_ok == 200, path
                parsed = json.loads(raw.decode("utf-8"))
                assert isinstance(parsed, dict)

            tools_data = json.loads(
                _http_req(f"{base}/tools", token=auth_hdr)[1].decode("utf-8")
            )
            assert tools_data["count"] == 79

            # PIN unlock endpoint: wrong PIN -> 403, right PIN -> 200
            st_wrong, _ = _http_req(
                f"{base}/security/pin/unlock",
                method="POST",
                token=auth_hdr,
                body={"pin": "0000"},
            )
            assert st_wrong == 403
            st_right, body_right = _http_req(
                f"{base}/security/pin/unlock",
                method="POST",
                token=auth_hdr,
                body={"pin": "4321"},
            )
            assert st_right == 200
            assert json.loads(body_right.decode("utf-8"))["unlocked"] is True

            # Emergency stop toggle blocks /phone-agent/plan
            st_e1, _ = _http_req(
                f"{base}/security/emergency",
                method="POST",
                token=auth_hdr,
                body={"engaged": True, "reason": "test"},
            )
            assert st_e1 == 200
            st_plan, _ = _http_req(
                f"{base}/phone-agent/plan",
                method="POST",
                token=auth_hdr,
                body={"goal": "open chrome", "screen": {}},
            )
            assert st_plan == 403

            # Disengage emergency stop
            st_e0, _ = _http_req(
                f"{base}/security/emergency",
                method="POST",
                token=auth_hdr,
                body={"engaged": False},
            )
            assert st_e0 == 200
            assert emergency.is_engaged() is False
        finally:
            emergency.disengage()
            server.shutdown()
            server.server_close()
            store.close()
            if old_stop is None:
                os.environ.pop("PETER_EMERGENCY_STOP_FILE", None)
            else:
                os.environ["PETER_EMERGENCY_STOP_FILE"] = old_stop
            if old_trace is None:
                os.environ.pop("PETER_TRACE_FILE", None)
            else:
                os.environ["PETER_TRACE_FILE"] = old_trace
