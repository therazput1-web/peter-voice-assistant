"""Tool: pairing — authenticated pairing, revocable sessions (Phase 5, 3D.28).

Pairing status, session list, and revocation by voice. Starting
a pairing is deliberately NOT a voice action: the 6-digit code
must be shown on screen, never spoken aloud (anyone in earshot
could use it in its 5-minute life), so the tool directs the user
to ``python main.py pairing request``. Revoking a session needs
"confirm" in the query — it permanently kills the session.
"""

from __future__ import annotations

import re

from ..android.link import default_store
from .registry import Tool, register


def _pairing_handler(ctx, query):
    low = (query or "").strip().lower()
    store = default_store()
    if "pair my phone" in low or "start pairing" in low:
        ctx.say(
            "To pair your phone, run: python main.py pairing request. "
            "The 6-digit code appears on screen there — I never speak "
            "it aloud. Type it on your phone and confirm on both devices."
        )
        return
    match = re.search(r"revoke pairing\s+(\S+)", low)
    if match:
        if "confirm" not in low and not getattr(ctx, "agent_confirmed", False):
            ctx.say(
                "To revoke that pairing session, say it again with "
                "'confirm'. Revoking is permanent."
            )
            return
        session_id = match.group(1).strip()
        session = store.get(session_id)
        if session is None:
            ctx.say(f"No pairing session {session_id!r} exists.")
            return
        store.revoke(session_id)
        ctx.say(f"Pairing session {session_id[:8]}… revoked permanently.")
        return
    sessions = store.list_sessions()
    if "list" in low or "pairing status" in low or "paired devices" in low:
        if not sessions:
            ctx.say("No devices are paired. Say 'pair my phone' to start.")
            return
        ctx.say("Paired devices: " + "; ".join(
            f"{s.device_name} ({s.state})" for s in sessions) + ".")
        return
    ctx.say(
        "Say 'pair my phone' to start pairing, 'pairing status' to list "
        "sessions, or 'revoke pairing <id> confirm' to revoke one."
    )


TOOL = register(
    Tool(
        name="pairing",
        description="Authenticated pairing: status, session list, revocation (code never spoken)",
        keywords=("pair my phone", "start pairing", "pairing status",
                  "paired devices", "revoke pairing"),
        examples=("pairing status", "revoke pairing abc123 confirm"),
        permissions=("write", "sensitive"),
        handler=_pairing_handler,
    )
)

__all__ = ["TOOL"]
