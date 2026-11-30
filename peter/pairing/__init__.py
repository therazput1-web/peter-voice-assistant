"""Authenticated pairing for PETER 4.0 (Phase 5, items 3D.21-3D.28).

This package is groundwork only: it implements the pairing state
machine, an encrypted channel, clipboard/notification sync and device
health reporting, and tests all of it over localhost loopback. There
is no real second device here yet, and nothing in this package talks
to a network beyond ``127.0.0.1``.

Modules:

- :mod:`peter.pairing.pairing` -- pairing codes, confirm-on-both-sides
  flow, revocable sessions, file-based session store.
- :mod:`peter.pairing.channel` -- TLS (stdlib ``ssl``) framing plus a
  per-message HMAC, with a documented handshake.
- :mod:`peter.pairing.clipboard` -- universal clipboard sync messages.
- :mod:`peter.pairing.notify` -- cross-device notifications.
- :mod:`peter.pairing.health` -- device health reporting from local
  platform APIs, with honest "unavailable" where a reading cannot be
  obtained.

Design rules for this package (PETER 4.0 is a general multi-user
product): no hardcoded personal data anywhere -- sample users in tests
and docs are the fictional "Alex". No fake functionality: anything
that cannot be done here says so in its docstring and in
``docs/pairing.md``.

Security note: session state lives in a JSON file owned by this
package (mode ``0600``). Phase 5 will move it into ``peter.db``; see
``docs/pairing.md`` for the threat model.
"""

from peter.pairing.channel import (
    ChannelAuthError,
    ChannelError,
    SecureChannel,
    create_client_context,
    create_loopback_credentials,
    create_server_context,
)
from peter.pairing.clipboard import ClipboardMessage, ClipboardSync
from peter.pairing.health import DeviceHealthReport, collect_health
from peter.pairing.notify import Notification, NotificationHub
from peter.pairing.pairing import (
    PairingError,
    PairingSession,
    PairingStore,
)

__all__ = [
    "ChannelAuthError",
    "ChannelError",
    "ClipboardMessage",
    "ClipboardSync",
    "DeviceHealthReport",
    "Notification",
    "NotificationHub",
    "PairingError",
    "PairingSession",
    "PairingStore",
    "SecureChannel",
    "collect_health",
    "create_client_context",
    "create_loopback_credentials",
    "create_server_context",
]
