"""Tests for the defensive network assessment (PETER 4.1, Decision 3).

``peter/devsec/nmap_scan.py`` + the ``scan network`` subcommand of
the devsec voice tool + the confirmed ``network_scan`` execution
branch in ``Assistant._execute_tool_call``.

No real scan ever runs here: every network touch is mocked
(``socket.create_connection``, ``socket.getaddrinfo``,
``subprocess.run``, ``shutil.which``). The fictional sample host
used throughout is 192.168.1.1 — a private address on the user's
own network, never a real device.
"""

from __future__ import annotations

import socket

import pytest

from peter.confirm import ConfirmationManager
from peter.devsec import nmap_scan
from peter.tools import get_tool


# -- target validation -------------------------------------------------------

ACCEPTED = (
    "127.0.0.1",
    "127.0.0.2",
    "10.0.0.5",
    "172.16.0.1",
    "172.31.255.255",
    "192.168.1.1",
    "169.254.1.1",
    "::1",
)

REJECTED = (
    "8.8.8.8",          # public
    "1.1.1.1",          # public
    "93.184.216.34",    # public
    "192.0.2.1",        # documentation range, not the user's LAN
    "198.18.0.1",       # benchmarking range, not the user's LAN
    "172.15.0.1",       # just outside 172.16/12
    "172.32.0.1",       # just outside 172.16/12
    "11.0.0.1",         # just outside 10/8
    "fe80::1",          # IPv6 link-local: out of the authorised scope
    "2001:db8::1",      # IPv6 documentation
    "",
    "   ",
    "192.168.1.1/24",   # CIDR range, not a single host
    "192.168.1.1:80",   # host:port, not a single host
    "http://192.168.1.1",
    "999.999.1.1",      # not a valid IP
    "256.1.1.1",        # not a valid IP
    "-sV 192.168.1.1",  # flags are never a target
    "192.168.1.1; rm -rf /",
    "192.168.1.1|cat",
    "[::1]",
)


@pytest.mark.parametrize("target", ACCEPTED)
def test_validate_target_accepts_own_network(target) -> None:
    result = nmap_scan.validate_target(target)
    assert result["ok"] is True
    assert result["ip"] == target


@pytest.mark.parametrize("target", REJECTED)
def test_validate_target_rejects_public_and_malformed(target) -> None:
    result = nmap_scan.validate_target(target)
    assert result["ok"] is False
    assert result["error"]


def test_validate_target_resolves_local_hostname(monkeypatch) -> None:
    def fake_getaddrinfo(host, port, *args, **kwargs):
        assert host == "router.lan"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "",
                 ("192.168.1.1", 0))]

    monkeypatch.setattr(nmap_scan.socket, "getaddrinfo", fake_getaddrinfo)
    result = nmap_scan.validate_target("router.lan")
    assert result["ok"] is True
    assert result["ip"] == "192.168.1.1"
    assert result["hostname"] == "router.lan"


def test_validate_target_rejects_public_hostname(monkeypatch) -> None:
    def fake_getaddrinfo(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "",
                 ("93.184.216.34", 0))]

    monkeypatch.setattr(nmap_scan.socket, "getaddrinfo", fake_getaddrinfo)
    result = nmap_scan.validate_target("example.com")
    assert result["ok"] is False
    assert "outside your own network" in result["error"]


def test_validate_target_rejects_mixed_resolution(monkeypatch) -> None:
    # One private address is not enough: if ANY resolved address is
    # public, the hostname is refused.
    def fake_getaddrinfo(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "",
                 ("192.168.1.1", 0)),
                (socket.AF_INET, socket.SOCK_STREAM, 6, "",
                 ("8.8.8.8", 0))]

    monkeypatch.setattr(nmap_scan.socket, "getaddrinfo", fake_getaddrinfo)
    result = nmap_scan.validate_target("sneaky.example")
    assert result["ok"] is False


def test_validate_target_rejects_unresolvable_hostname(monkeypatch) -> None:
    def fake_getaddrinfo(host, port, *args, **kwargs):
        raise socket.gaierror("Name or service not known")

    monkeypatch.setattr(nmap_scan.socket, "getaddrinfo", fake_getaddrinfo)
    result = nmap_scan.validate_target("no-such-host.lan")
    assert result["ok"] is False
    assert "could not resolve" in result["error"]


# -- no scan without confirmation -------------------------------------------

def test_scan_refuses_without_confirmation_and_touches_nothing(
        monkeypatch) -> None:
    """An unconfirmed call refuses before any network activity.

    Every network entry point raises if touched, so a call here
    proves the refusal happens first.
    """
    def _no_network(*args, **kwargs):
        raise AssertionError("network touched without confirmation")

    monkeypatch.setattr(nmap_scan.socket, "create_connection", _no_network)
    monkeypatch.setattr(nmap_scan.socket, "getaddrinfo", _no_network)
    monkeypatch.setattr(nmap_scan.subprocess, "run", _no_network)
    monkeypatch.setattr(nmap_scan.shutil, "which", _no_network)

    result = nmap_scan.scan_network("192.168.1.1")
    assert result["ok"] is False
    assert "confirmation required" in result["error"]
    result = nmap_scan.scan_network("192.168.1.1", confirmed=False)
    assert result["ok"] is False


def test_scan_refuses_invalid_target_even_when_confirmed() -> None:
    result = nmap_scan.scan_network("8.8.8.8", confirmed=True)
    assert result["ok"] is False
    assert "not on your own network" in result["error"]


# -- nmap path (mocked) ------------------------------------------------------

def test_build_nmap_args_are_discovery_only() -> None:
    args = nmap_scan.build_nmap_args("192.168.1.1", [22, 80, 443])
    assert args == ["nmap", "-sT", "-Pn", "-p", "22,80,443",
                    "--open", "-oG", "-", "192.168.1.1"]
    # The target is one argv element, never shell-joined.
    assert args[-1] == "192.168.1.1"
    for forbidden in nmap_scan.FORBIDDEN_NMAP_FLAGS:
        assert forbidden not in args
    assert "-sV" not in args
    assert "-sC" not in args
    assert "--script" not in args


class _CompletedProcess:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def test_scan_with_nmap_parses_open_ports(monkeypatch) -> None:
    monkeypatch.setattr(nmap_scan.shutil, "which",
                        lambda name: "/usr/bin/nmap")
    seen: dict = {}

    def fake_run(args, **kwargs):
        seen["args"] = args
        seen["kwargs"] = kwargs
        return _CompletedProcess(stdout=(
            "Host: 192.168.1.1 ()\tStatus: Up\n"
            "Host: 192.168.1.1 ()\tPorts: 22/open/tcp//ssh///, "
            "80/open/tcp//http///, 443/closed/tcp//https///\n"))

    monkeypatch.setattr(nmap_scan.subprocess, "run", fake_run)
    result = nmap_scan.scan_network("192.168.1.1", confirmed=True,
                                    ports=[22, 80, 443])
    assert result["ok"] is True
    assert result["method"] == "nmap"
    assert result["target"] == "192.168.1.1"
    assert result["open"] == [
        {"port": 22, "service": "ssh", "banner": ""},
        {"port": 80, "service": "http", "banner": ""},
    ]
    # No shell, target as a single argument.
    assert seen["kwargs"].get("shell") is not True
    assert seen["args"][-1] == "192.168.1.1"
    assert "192.168.1.1" not in " ".join(seen["args"][:-1])


def test_scan_with_nmap_failure_reports_error(monkeypatch) -> None:
    monkeypatch.setattr(nmap_scan.shutil, "which",
                        lambda name: "/usr/bin/nmap")

    def fake_run(args, **kwargs):
        return _CompletedProcess(returncode=1, stderr="nmap: failed")

    def _no_socket(*args, **kwargs):
        raise AssertionError("socket fallback ran after nmap failed")

    monkeypatch.setattr(nmap_scan.subprocess, "run", fake_run)
    monkeypatch.setattr(nmap_scan.socket, "create_connection", _no_socket)
    result = nmap_scan.scan_network("192.168.1.1", confirmed=True,
                                    ports=[22])
    assert result["ok"] is False
    assert "nmap failed" in result["error"]


# -- socket fallback (mocked) ------------------------------------------------

class _FakeSocket:
    """A connected socket that records any send (there must be none)."""

    def __init__(self, banner: bytes = b""):
        self._banner = banner
        self.sent: list[bytes] = []
        self.closed = False

    def settimeout(self, value) -> None:
        pass

    def recv(self, size: int) -> bytes:
        data, self._banner = self._banner, b""
        return data

    def send(self, data: bytes) -> int:
        self.sent.append(data)
        return len(data)

    def sendall(self, data: bytes) -> None:
        self.sent.append(data)

    def close(self) -> None:
        self.closed = True


def test_scan_socket_fallback_only_connects_and_reads(monkeypatch) -> None:
    monkeypatch.setattr(nmap_scan.shutil, "which", lambda name: None)
    sockets: list[_FakeSocket] = []
    attempted: list[tuple] = []

    def fake_create_connection(address, timeout=None):
        attempted.append(address)
        if address[1] == 22:
            sock = _FakeSocket(b"SSH-2.0-OpenSSH_9.0\r\n")
            sockets.append(sock)
            return sock
        raise ConnectionRefusedError("closed")

    monkeypatch.setattr(nmap_scan.socket, "create_connection",
                        fake_create_connection)
    result = nmap_scan.scan_network("192.168.1.1", confirmed=True,
                                    ports=[22, 80])
    assert result["ok"] is True
    assert result["method"] == "socket"
    assert result["open"] == [
        {"port": 22, "service": "ssh", "banner": "SSH-2.0-OpenSSH_9.0"},
    ]
    assert attempted == [("192.168.1.1", 22), ("192.168.1.1", 80)]
    # Defensive only: the scan connected and read a banner. It never
    # sent a byte, and every socket was closed.
    assert all(sock.sent == [] for sock in sockets)
    assert all(sock.closed for sock in sockets)


# -- voice tool: propose, never scan -----------------------------------------

class _Ctx:
    """Minimal assistant double with a real confirmation manager."""

    def __init__(self):
        self.said: list[str] = []
        self._confirmations = ConfirmationManager()

    def say(self, text):
        self.said.append(str(text))

    def t(self, key, **kwargs):
        if key == "tool_confirm_nonce":
            return (f"Say 'yes {kwargs['nonce']}' to confirm, "
                    "or 'no' to cancel.")
        return key


def test_devsec_tool_registers_scan_keywords() -> None:
    tool = get_tool("devsec")
    assert "scan network" in tool.keywords
    assert "nmap" in tool.keywords
    # The tool stays read-only on purpose: the direct router path
    # bypasses the agent loop's confirmation gate, so the scan's
    # confirmation lives in the handler's nonce proposal plus the
    # library's confirmed=True gate — not in the tool permissions.
    assert tool.read_only is True


def test_handler_proposes_scan_and_never_scans(monkeypatch) -> None:
    def _no_scan(*args, **kwargs):
        raise AssertionError("scan ran from the handler")

    monkeypatch.setattr(nmap_scan, "scan_network", _no_scan)
    ctx = _Ctx()
    get_tool("devsec").handler(ctx, "scan network 192.168.1.1")
    assert ctx.said
    assert "192.168.1.1" in ctx.said[0]
    assert "yes" in ctx.said[0]
    pending = ctx._confirmations.pending
    assert pending is not None
    assert pending.action == "network_scan"
    assert pending.args == {"target": "192.168.1.1"}
    nonce = pending.nonce
    assert nonce in ctx.said[0]
    # The spoken nonce confirms on the next turn.
    confirmed = ctx._confirmations.confirm(f"yes {nonce}")
    assert confirmed is not None
    assert confirmed.action == "network_scan"
    # A bare "yes" never confirms a fresh proposal.
    ctx2 = _Ctx()
    get_tool("devsec").handler(ctx2, "scan network 192.168.1.1")
    assert ctx2._confirmations.confirm("yes") is None


def test_handler_refuses_public_target_without_proposing() -> None:
    ctx = _Ctx()
    get_tool("devsec").handler(ctx, "scan network 8.8.8.8")
    assert ctx.said and "refused" in ctx.said[0].lower()
    assert ctx._confirmations.pending is None


def test_handler_fails_closed_without_confirmation_manager(
        monkeypatch) -> None:
    def _no_scan(*args, **kwargs):
        raise AssertionError("scan ran without a confirmation manager")

    monkeypatch.setattr(nmap_scan, "scan_network", _no_scan)

    class _NoManagerCtx(_Ctx):
        def __init__(self):
            self.said = []
            # No _confirmations attribute at all.

    ctx = _NoManagerCtx()
    get_tool("devsec").handler(ctx, "scan network 192.168.1.1")
    assert ctx.said and "did not run" in ctx.said[0]


# -- confirmed execution branch ----------------------------------------------

def test_execute_tool_call_runs_confirmed_scan(tmp_path, monkeypatch) -> None:
    from peter.assistant import Assistant
    from peter.config import Config

    monkeypatch.setenv("PETER_DB_PATH", str(tmp_path / "peter.db"))
    assistant = Assistant(Config.load(None), project_root=str(tmp_path),
                          text_mode=True)
    said: list[str] = []
    assistant.say = said.append
    seen: dict = {}

    def fake_scan(target, *, confirmed=False, **kwargs):
        seen["target"] = target
        seen["confirmed"] = confirmed
        return {"ok": True, "target": "192.168.1.1", "method": "socket",
                "open": [{"port": 22, "service": "ssh",
                          "banner": "SSH-2.0-OpenSSH_9.0"}],
                "scanned_ports": [22, 80]}

    monkeypatch.setattr(nmap_scan, "scan_network", fake_scan)
    assistant._execute_tool_call("network_scan",
                                 {"target": "192.168.1.1"})
    assert seen == {"target": "192.168.1.1", "confirmed": True}
    assert said and "192.168.1.1" in said[0]
    assert "22 ssh" in said[0]


def test_execute_tool_call_reports_failed_scan(tmp_path, monkeypatch) -> None:
    from peter.assistant import Assistant
    from peter.config import Config

    monkeypatch.setenv("PETER_DB_PATH", str(tmp_path / "peter.db"))
    assistant = Assistant(Config.load(None), project_root=str(tmp_path),
                          text_mode=True)
    said: list[str] = []
    assistant.say = said.append

    def fake_scan(target, *, confirmed=False, **kwargs):
        return {"ok": False, "error": "nmap did not run: not found"}

    monkeypatch.setattr(nmap_scan, "scan_network", fake_scan)
    assistant._execute_tool_call("network_scan",
                                 {"target": "192.168.1.1"})
    assert said and "did not run" in said[0]
