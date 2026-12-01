"""Android ecosystem (PETER 4.0, Phase 5 — tracker 1D.1–1D.5, 3D.21–3D.28).

Python side of the phone: the Accessibility policy (a port of the
Kotlin gate, same rules), the phone bridge (the transport-agnostic
link to the APK's Accessibility Service), per-action and
per-integration opt-ins (everything defaults OFF), calendar /
contacts / email / Drive integrations (each behind its own opt-in),
encrypted device sync / control / clipboard / notifications over
the paired channel from :mod:`peter.pairing`, remote vision from
the phone camera, and battery / background-reliability reporting.

Nothing here talks to a real phone on its own: every live path
needs a paired device (see :mod:`peter.android.link`) and the
user's explicit grants on that phone. Anything that cannot run
here says so instead of pretending — loopback bridges exist for
tests only and are labelled as such.
"""

from __future__ import annotations

__all__: list[str] = []
