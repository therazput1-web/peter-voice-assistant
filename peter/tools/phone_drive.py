"""Tool: phone_drive — Drive behind an explicit opt-in (Phase 5, 1D.3).

List and read files in the local ``~/peter-files/`` folder
(sandbox-guarded), behind the ``drive`` opt-in. Google Drive is
not wired: it stays honestly unavailable until the user opts in
AND supplies credentials.
"""

from __future__ import annotations

import re

from ..android.integrations import (
    GoogleDriveProvider,
    IntegrationNotEnabled,
    drive_list,
    drive_read,
)
from ..android.optins import OptInStore
from .registry import Tool, register


def _phone_drive_handler(ctx, query):
    optins = OptInStore()
    low = (query or "").strip().lower()
    if "google drive" in low:
        available, reason = GoogleDriveProvider().available(optins)
        ctx.say(
            "Google Drive is available."
            if available else f"Google Drive: {reason}"
        )
        return
    match = re.search(r"read drive (?:file\s+)?(.+)", low)
    if match:
        try:
            text = drive_read(match.group(1).strip(), optins=optins)
        except IntegrationNotEnabled as exc:
            ctx.say(str(exc))
            return
        except (ValueError, OSError) as exc:
            ctx.say(f"Could not read that file: {exc}")
            return
        if text is None:
            ctx.say("That file could not be read as text.")
            return
        ctx.say(f"File contents: {text[:500]}")
        return
    try:
        files = drive_list(optins=optins)
    except IntegrationNotEnabled as exc:
        ctx.say(str(exc))
        return
    if not files:
        ctx.say("Your Drive folder is empty.")
        return
    ctx.say("Your Drive files: " + "; ".join(
        f["name"] + (" (folder)" if f["is_dir"] else "") for f in files[:15]
    ) + ".")


TOOL = register(
    Tool(
        name="phone_drive",
        description="Drive: list and read files in the local Drive folder (opt-in)",
        keywords=("my drive", "list drive", "drive files", "read drive file",
                  "google drive"),
        examples=("my drive", "list drive files"),
        permissions=("read",),
        handler=_phone_drive_handler,
    )
)

__all__ = ["TOOL"]
