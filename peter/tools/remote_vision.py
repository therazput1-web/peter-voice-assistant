"""Tool: remote_vision — phone camera as laptop remote vision (Phase 5, 3D.25).

"Look through my phone camera" asks the paired phone for one
camera frame over the authenticated channel and describes it
(size + OCR text when Tesseract exists). One frame per request —
no video stream, no background capture — and the frame is
described and dropped, never stored. Without a paired phone, or
without the camera permission on the phone, it says so.
"""

from __future__ import annotations

from ..android.link import get_link
from ..android.remote_vision import describe_frame, request_frame
from .registry import Tool, register


def _remote_vision_handler(ctx, query):
    link = get_link(ctx)
    if link is None or not link.connected:
        ctx.say(
            "No phone is paired and connected right now. Pair your phone "
            "first (python main.py pairing request), then ask again."
        )
        return
    result = request_frame(link.channel)
    if not result.get("ok"):
        ctx.say(f"Could not get a frame from your phone: {result.get('error')}")
        return
    described = describe_frame(result["frame"])
    parts = [
        "Your phone camera sees a frame "
        f"{described['width']} by {described['height']} pixels "
        f"({described['size_bytes']} bytes)."
    ]
    if described.get("ocr_text"):
        parts.append(f"Text in the frame: {described['ocr_text']}")
    elif described.get("ocr_note"):
        parts.append(described["ocr_note"])
    ctx.say(" ".join(parts))


TOOL = register(
    Tool(
        name="remote_vision",
        description="Phone camera as laptop remote vision: one frame, described, never stored",
        keywords=("look through my phone camera", "phone camera",
                  "remote vision", "what does my phone camera see"),
        examples=("look through my phone camera",),
        permissions=("read", "network"),
        handler=_remote_vision_handler,
    )
)

__all__ = ["TOOL"]
