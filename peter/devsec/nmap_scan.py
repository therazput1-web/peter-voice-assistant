"""Defensive network assessment (PETER 4.1, Decision 3 — Nmap).

Own-network-only, defensive-only port/service discovery for the
user's own LAN. This module exists because Decision 3 explicitly
authorised it; the rest of the ``peter.devsec`` package stays
local-only and read-only (see ``docs/devsec.md``).

Three gates, in order, on every call:

1. **Per-use confirmation.** :func:`scan_network` refuses unless
   ``confirmed=True``. The voice tool (``peter/tools/devsec.py``)
   proposes the scan through the project's nonce confirmation flow
   (``peter/confirm.py`` — ``yes <nonce>`` on the next turn) and
   only the confirmed execution path passes ``confirmed=True``.
   A direct call without confirmation never touches the network.
2. **Target validation, before any network activity.**
   :func:`validate_target` allows only loopback (``127.0.0.0/8``,
   ``::1``), RFC1918 private ranges (``10/8``, ``172.16/12``,
   ``192.168/16``) and link-local (``169.254/16``). Public IPs,
   hostnames resolving to a public IP, CIDR notation, ports, URLs
   and malformed input are all rejected. Hostnames are resolved
   as part of validation — that DNS lookup is the only network
   touch before the scan itself, and every resolved address must
   be allowed or the target is rejected.
3. **Defensive only.** TCP connect discovery on a small set of
   common ports, reporting which are open and (from the socket
   fallback) any banner the service volunteers. No exploitation,
   no payloads, no credential attacks, no packet crafting, no
   vulnerability scripts.

Method: the ``nmap`` binary when present (connect scan only —
:func:`build_nmap_args` builds the argv; it contains no script,
version-probe, OS-detection or exploit flag), otherwise a
pure-Python socket fallback, so the feature works without Nmap
installed. The target is always passed as a single argv element;
``shell=True`` is never used.

Honest limit: this VM is not on the user's LAN, so no real scan
can run or be verified from here. The feature runs on the user's
own device when he uses Peter there. No scan has been run from
this VM and none is claimed.
"""

from __future__ import annotations

import ipaddress
import re
import shutil
import socket
import subprocess

#: Common ports checked by the defensive scan, with the service
#: normally listening on each. Kept small on purpose: this is a
#: "what is open on my own network" check, not a full port sweep.
COMMON_PORTS: dict[int, str] = {
    21: "ftp",
    22: "ssh",
    23: "telnet",
    25: "smtp",
    53: "dns",
    80: "http",
    110: "pop3",
    143: "imap",
    443: "https",
    445: "smb",
    993: "imaps",
    995: "pop3s",
    3306: "mysql",
    3389: "rdp",
    5432: "postgresql",
    8080: "http-alt",
}

#: Flags that must never appear in an nmap invocation from this
#: module. ``-sV``/``-sC``/``--script`` send probes or run scripts,
#: ``-A``/``-O`` enable OS detection, ``-sU`` is UDP probing,
#: ``--script-args``/``-sN``/``-sF``/``-sX`` are scan techniques
#: beyond a plain TCP connect.
FORBIDDEN_NMAP_FLAGS = frozenset({
    "-sV", "--version-intensity", "-sC", "--script", "--script-args",
    "-A", "-O", "--osscan-guess", "-sU", "-sN", "-sF", "-sX",
    "--traceroute", "-D", "--spoof-mac",
})

_HOSTNAME_RE = re.compile(
    r"^(?=.{1,253}$)([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)"
    r"(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$"
)
_DIGITS_DOTS_RE = re.compile(r"^[0-9.]+$")


#: The only IPv4 ranges a scan may target, checked explicitly.
#: ``ip.is_private`` is NOT used here on purpose — it also covers
#: documentation (192.0.2.0/24), benchmarking (198.18.0.0/15) and
#: reserved space, none of which is the user's own network.
_ALLOWED_V4 = (
    ipaddress.ip_network("127.0.0.0/8"),    # loopback
    ipaddress.ip_network("10.0.0.0/8"),     # RFC1918
    ipaddress.ip_network("172.16.0.0/12"),  # RFC1918
    ipaddress.ip_network("192.168.0.0/16"),  # RFC1918
    ipaddress.ip_network("169.254.0.0/16"),  # link-local
)


def _is_allowed_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """True only for loopback, RFC1918 private, or link-local."""
    if isinstance(ip, ipaddress.IPv6Address):
        # IPv6: only ::1 is allowed. fe80::/10 (link-local) and
        # every other v6 range stay refused — the authorised scope
        # is the user's IPv4 LAN plus loopback.
        return ip == ipaddress.IPv6Address("::1")
    return any(ip in net for net in _ALLOWED_V4)


def validate_target(raw: str) -> dict:
    """Validate a scan target; no scan activity happens here.

    Returns ``{"ok": True, "ip": "<address>", "hostname": ...}`` for
    an allowed target, else ``{"ok": False, "error": ...}``. An IP
    literal is checked without any DNS. A hostname is resolved with
    ``getaddrinfo`` and rejected unless *every* resolved address is
    allowed — a name that also resolves to a public IP is refused.
    """
    target = (raw or "").strip()
    if not target:
        return {"ok": False, "error": "no target given"}
    if "/" in target or ":" in target and not target.startswith("["):
        # CIDR notation, a port (192.168.1.1:80), or a URL — a scan
        # target is a single host, never a range or an address:port.
        # ("::1" is the one colon form allowed; it is handled below
        # by ip_address before this branch can reject it.)
        if target != "::1":
            return {"ok": False, "error":
                    "scan target must be a single host, not a range, "
                    f"port or URL: {target}"}
    if "://" in target or any(c in target for c in " \t\r\n;|&$`\"'\\<>"):
        return {"ok": False, "error":
                f"malformed scan target: {target}"}
    if target.startswith("[") or target.endswith("]"):
        return {"ok": False, "error":
                f"malformed scan target: {target}"}
    try:
        ip = ipaddress.ip_address(target)
    except ValueError:
        ip = None
    if ip is not None:
        if _is_allowed_ip(ip):
            return {"ok": True, "ip": str(ip), "hostname": None}
        return {"ok": False, "error":
                f"{target} is not on your own network — only loopback, "
                "private (10/8, 172.16/12, 192.168/16) and link-local "
                "(169.254/16) targets are allowed"}
    if _DIGITS_DOTS_RE.match(target):
        # Looks like an IP literal but is not a valid one.
        return {"ok": False, "error": f"not a valid IP address: {target}"}
    if not _HOSTNAME_RE.match(target):
        return {"ok": False, "error": f"malformed hostname: {target}"}
    try:
        infos = socket.getaddrinfo(target, None)
    except (socket.gaierror, UnicodeError, OSError):
        return {"ok": False, "error":
                f"could not resolve hostname: {target}"}
    addresses = []
    for info in infos:
        sockaddr = info[4]
        if not sockaddr:
            continue
        try:
            addresses.append(ipaddress.ip_address(sockaddr[0]))
        except ValueError:
            continue
    if not addresses:
        return {"ok": False, "error":
                f"could not resolve hostname: {target}"}
    if not all(_is_allowed_ip(addr) for addr in addresses):
        return {"ok": False, "error":
                f"{target} resolves to an address outside your own "
                "network — only loopback, private and link-local "
                "targets are allowed"}
    return {"ok": True, "ip": str(addresses[0]), "hostname": target}


def nmap_available() -> bool:
    """True when an ``nmap`` binary is on PATH."""
    return shutil.which("nmap") is not None


def build_nmap_args(target: str, ports: list[int]) -> list[str]:
    """Build the nmap argv for a validated target.

    Discovery flags only: ``-sT`` (TCP connect — no raw packets,
    no root needed), ``-Pn`` (no host-discovery ping),
    ``-p`` (the port list), ``--open`` (only open ports),
    ``-oG -`` (greppable output on stdout for parsing). No
    script, version-probe, OS-detection or exploit flag is ever
    added — see :data:`FORBIDDEN_NMAP_FLAGS`.
    """
    port_list = ",".join(str(p) for p in ports)
    args = ["nmap", "-sT", "-Pn", "-p", port_list, "--open",
            "-oG", "-", target]
    bad = [a for a in args if a in FORBIDDEN_NMAP_FLAGS]
    if bad:  # pragma: no cover - the literal above has no such flag
        raise ValueError(f"forbidden nmap flag in argv: {bad}")
    return args


def _parse_nmap_grepable(text: str) -> list[dict]:
    """Parse ``nmap -oG -`` output into open-port entries."""
    open_ports: list[dict] = []
    for line in (text or "").splitlines():
        if "Ports:" not in line:
            continue
        ports_field = line.split("Ports:", 1)[1].strip()
        for entry in ports_field.split(","):
            fields = [f.strip() for f in entry.strip().split("/")]
            if len(fields) < 5 or fields[1] != "open":
                continue
            try:
                port = int(fields[0])
            except ValueError:
                continue
            service = fields[4] or COMMON_PORTS.get(port, "unknown")
            open_ports.append({"port": port, "service": service,
                               "banner": ""})
    open_ports.sort(key=lambda item: item["port"])
    return open_ports


def _scan_with_nmap(ip: str, ports: list[int]) -> dict:
    """Run the nmap connect scan; returns the result dict."""
    args = build_nmap_args(ip, ports)
    timeout = max(15, len(ports) * 2)
    try:
        proc = subprocess.run(args, capture_output=True, text=True,
                              timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "error": f"nmap did not run: {exc}"}
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        return {"ok": False, "error":
                "nmap failed" + (f": {detail[:200]}" if detail else "")}
    return {"ok": True, "target": ip, "method": "nmap",
            "open": _parse_nmap_grepable(proc.stdout or ""),
            "scanned_ports": sorted(ports)}


def _scan_with_sockets(ip: str, ports: list[int],
                       timeout: float) -> dict:
    """Pure-Python TCP connect scan + banner read (no nmap needed)."""
    open_ports: list[dict] = []
    for port in sorted(ports):
        sock = None
        try:
            sock = socket.create_connection((ip, port), timeout=timeout)
            banner = ""
            try:
                sock.settimeout(0.5)
                data = sock.recv(128)
                if data:
                    banner = data.decode("utf-8", "replace").strip()[:128]
            except (OSError, TimeoutError):
                banner = ""
            open_ports.append({
                "port": port,
                "service": COMMON_PORTS.get(port, "unknown"),
                "banner": banner,
            })
        except (OSError, TimeoutError):
            continue
        finally:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
    return {"ok": True, "target": ip, "method": "socket",
            "open": open_ports, "scanned_ports": sorted(ports)}


def scan_network(target: str, *, confirmed: bool = False,
                 ports: list[int] | None = None,
                 timeout: float = 1.0) -> dict:
    """Defensively scan one own-network target for open ports.

    Refuses unless ``confirmed`` is True — the refusal happens
    before any validation or network activity, so an unconfirmed
    call cannot scan anything. With confirmation, the target is
    validated (only loopback / RFC1918 / link-local), then scanned
    with nmap when the binary exists, else with the pure-Python
    socket fallback. Returns ``{"ok": True, "target", "method",
    "open": [{"port", "service", "banner"}], "scanned_ports"}``
    or ``{"ok": False, "error": ...}``.
    """
    if not confirmed:
        return {"ok": False, "error":
                "confirmation required: a network scan only runs after "
                "you confirm it for that target (say 'yes <code>' when "
                "Peter asks)"}
    checked = validate_target(target)
    if not checked.get("ok"):
        return {"ok": False, "error": checked.get("error", "invalid target")}
    ip = checked["ip"]
    wanted = sorted({int(p) for p in (ports or list(COMMON_PORTS))})
    if nmap_available():
        return _scan_with_nmap(ip, wanted)
    return _scan_with_sockets(ip, wanted, timeout)


__all__ = [
    "COMMON_PORTS",
    "FORBIDDEN_NMAP_FLAGS",
    "build_nmap_args",
    "nmap_available",
    "scan_network",
    "validate_target",
]
