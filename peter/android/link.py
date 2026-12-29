"""Device link (Phase 5, 3D.21–3D.28): one paired phone, one object.

A :class:`DeviceLink` bundles everything the agent loop needs to
talk to a paired phone: the pairing session, the encrypted channel
(TLS + HMAC, replay-checked), the clipboard / notification sync
ends, and the phone bridge (Accessibility). It is built only from
a session that is PAIRED and authenticated — a revoked, expired,
denied or unknown session can never produce a link.

Tools resolve their link with :func:`get_link`: first
``ctx.device_link`` (the running assistant's link), then the
module default set by :func:`set_default_link` (CLI / tests).
When there is no link, tools say the phone is not paired or not
connected — they never silently fall back to a fake phone.
"""

from __future__ import annotations

import os
import threading

from ..pairing.channel import (
    ChannelError,
    connect,
    create_client_context,
    create_server_context,
    serve_once,
)
from ..pairing.clipboard import ClipboardSync
from ..pairing.notify import NotificationHub
from ..pairing.pairing import PairingStore
from ..profiles import profile_dir
from .bridge import LoopbackPhoneBridge, PairedChannelBridge

#: Module default link (CLI / tests). Real runs set it explicitly.
_DEFAULT_LINK: DeviceLink | None = None


def default_pairing_store_path() -> str:
    """Profile-local path for pairing sessions (0600 file)."""
    return os.path.join(profile_dir(), "pairing_sessions.json")


def default_store() -> PairingStore:
    """The pairing store for this profile."""
    return PairingStore(default_pairing_store_path())


def set_default_link(link: DeviceLink | None) -> None:
    global _DEFAULT_LINK
    _DEFAULT_LINK = link


def get_link(ctx=None) -> DeviceLink | None:
    """The device link for this call, or None when no phone is linked."""
    if ctx is not None:
        link = getattr(ctx, "device_link", None)
        if link is not None:
            return link
    return _DEFAULT_LINK


def attach_device_link(assistant, link: DeviceLink | None) -> None:
    """Attach a link (and its phone bridge) to a running assistant."""
    assistant.device_link = link
    assistant.phone_bridge = link.bridge if link is not None else None


class DeviceLink:
    """One paired phone: session + channel + sync ends + bridge."""

    def __init__(
        self,
        store: PairingStore,
        session_id: str,
        channel,
        device_name: str = "laptop",
        bridge: PairedChannelBridge | LoopbackPhoneBridge | None = None,
    ) -> None:
        session = store.get(session_id)
        if session is None or not store.authenticate(session_id):
            raise ValueError(
                f"session {session_id!r} is not paired/authenticated"
            )
        self.store = store
        self.session_id = session_id
        self.device_name = device_name
        self.channel = channel
        self.clipboard = ClipboardSync(channel, device_name)
        self.notifications = NotificationHub(channel, device_name)
        self.bridge = bridge or PairedChannelBridge(channel)
        # Set only by from_loopback(): the test-only loopback server
        # behind this link (see close()). None for a real LAN link.
        self._server_thread: threading.Thread | None = None
        self._server_channel_holder: dict | None = None
        self._server_stop: threading.Event | None = None

    @property
    def connected(self) -> bool:
        return not getattr(self.channel, "closed", True)

    def close(self) -> None:
        stop = getattr(self, "_server_stop", None)
        if stop is not None:
            stop.set()
        try:
            self.channel.close()
        except (ChannelError, OSError):
            pass
        thread = getattr(self, "_server_thread", None)
        if thread is not None:
            thread.join(timeout=5)

    # -- real use: connect to a paired phone over the LAN -----------------

    @classmethod
    def from_paired_session(
        cls,
        store: PairingStore,
        session_id: str,
        host: str,
        port: int,
        ca_path: str,
        device_name: str = "laptop",
        timeout: float = 10.0,
    ) -> DeviceLink:
        """Connect to a paired phone at ``host:port`` over TLS.

        ``ca_path`` is the CA certificate to verify the phone's
        server certificate against (provisioned during pairing —
        see docs/pairing.md §2; until production provisioning
        exists this is the loopback/self-signed path, not a device
        identity). Raises when the session is not authenticated
        or the handshake fails.
        """
        session = store.get(session_id)
        key = store.session_key(session_id)
        if session is None or key is None or not store.authenticate(session_id):
            raise ValueError(
                f"session {session_id!r} is not paired/authenticated"
            )
        context = create_client_context(ca_path)
        hostname = "localhost" if host in ("127.0.0.1", "::1") else host
        channel = connect(
            host, port, context, key, device_name, session_id,
            server_hostname=hostname,
            timeout=timeout,
            expected_cert_fingerprint=session.cert_fingerprint,
        )
        return cls(store, session_id, channel, device_name=device_name)

    # -- tests / local dev: a loopback pair --------------------------------

    @classmethod
    def connect_loopback(
        cls,
        store: PairingStore,
        session_id: str,
        cert_path: str,
        key_path: str,
        device_name: str = "laptop",
        handler=None,
    ) -> DeviceLink:
        """Connect to a loopback server for ``session_id`` (tests only).

        ``handler`` receives the server-side channel (use it to run
        a :class:`peter.android.bridge.LoopbackPhoneResponder` or a
        clipboard/notify peer). Returns the client-side link; the
        server thread is a daemon and exits when its handler returns.
        """
        import socket

        key = store.session_key(session_id)
        if key is None or not store.authenticate(session_id):
            raise ValueError(
                f"session {session_id!r} is not paired/authenticated"
            )
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        ready = threading.Event()
        stop = threading.Event()
        holder: dict = {}

        def _hold_open(channel) -> None:
            # Like the pairing tests' _capture: hold the server
            # channel open for the link's lifetime. serve_once
            # closes the channel when the handler returns, so a
            # handler that returns at once would kill the link.
            holder["server_channel"] = channel
            while not stop.wait(timeout=0.5):
                pass

        def _serve() -> None:
            serve_once(
                host="127.0.0.1",
                port=port,
                server_context=create_server_context(cert_path, key_path),
                session_key=key,
                device_name="phone",
                authenticate=store.authenticate,
                handler=(handler or _hold_open),
                ready=ready,
            )

        thread = threading.Thread(target=_serve, daemon=True)
        thread.start()
        if not ready.wait(timeout=10):
            raise ChannelError("loopback server did not start")
        context = create_client_context(cert_path)
        channel = connect(
            "127.0.0.1", port, context, key, device_name, session_id
        )
        link = cls(store, session_id, channel, device_name=device_name)
        link._server_thread = thread  # noqa: SLF001 — tests hold it alive
        link._server_channel_holder = holder  # noqa: SLF001
        link._server_stop = stop  # noqa: SLF001 — close() signals it
        return link
