"""Phone camera as laptop remote vision (Phase 5, 3D.25) — design + loopback test.

The laptop asks the paired phone for one camera frame over the
authenticated channel; the phone answers with a single frame
(PNG bytes, base64) plus its size. The laptop then describes the
frame with the same OCR path Phase 3 uses on desktop
(:mod:`peter.ocr`, Tesseract when installed) — never by guessing.

What is real here: the wire protocol (``remote_vision.request`` /
reply), the frame handling, and the loopback test, where a
:class:`LoopbackVisionResponder` answers with a locally built
test frame so the whole path runs end to end. What is NOT real
here: an actual phone camera. The phone-side capture (Camera2 /
camera permission, asked on the vision screen only) and the
responder that serves real frames are phone-side work, specified
by this module's protocol — see ``docs/android/phase5.md``. No
frame is ever stored: it is described and dropped.
"""

from __future__ import annotations

import base64
import os
import struct
import tempfile
import zlib
from dataclasses import dataclass

from ..pairing.channel import ChannelAuthError, ChannelError

MSG_REMOTE_VISION = "remote_vision.request"

#: Limits disclosed in every result.
LIMITS = (
    "One frame per request — no video stream, no background capture.",
    "The frame is described and dropped; it is never stored or logged.",
    "Camera capture on the phone needs the camera permission, asked "
    "on the vision screen only; without it the phone refuses.",
    "Loopback frames are synthetic test images, not a real camera.",
)


@dataclass
class RemoteVisionFrame:
    width: int
    height: int
    png_bytes: bytes
    source: str = "phone-camera"  # or "loopback" for the test responder

    @property
    def size_bytes(self) -> int:
        return len(self.png_bytes)


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    chunk = struct.pack(">I", len(data)) + kind + data
    return chunk + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def make_test_png(width: int = 8, height: int = 8) -> bytes:
    """A tiny valid PNG (solid mid-grey), built with stdlib only.

    Used by the loopback responder so the frame path can be tested
    without a camera, a file, or Pillow.
    """
    raw = b"".join(b"\x00" + b"\x80\x80\x80" * width for _ in range(height))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(raw))
        + _png_chunk(b"IEND", b"")
    )


def request_frame(channel, timeout_note: str = "") -> dict:
    """Ask the paired phone for one camera frame.

    Returns ``{"ok", "frame", "limits"}`` or ``{"ok": False,
    "error", "limits"}``. A closed channel, a rejected message,
    or a malformed reply all fail closed — never a guessed frame.
    """
    if getattr(channel, "closed", True):
        return {"ok": False, "error": "paired channel is closed",
                "limits": list(LIMITS)}
    try:
        channel.send_message(MSG_REMOTE_VISION, {})
        envelope = channel.recv_message()
    except (ChannelError, ChannelAuthError, OSError) as exc:
        return {"ok": False, "error": f"phone unreachable: {exc}",
                "limits": list(LIMITS)}
    if envelope.get("type") != MSG_REMOTE_VISION + ".reply":
        return {"ok": False,
                "error": f"unexpected reply {envelope.get('type')!r}",
                "limits": list(LIMITS)}
    payload = envelope.get("payload")
    if not isinstance(payload, dict) or not payload.get("ok"):
        return {"ok": False,
                "error": str((payload or {}).get("error", "phone refused")),
                "limits": list(LIMITS)}
    try:
        png_bytes = base64.b64decode(str(payload["png_b64"]), validate=True)
        width = int(payload["width"])
        height = int(payload["height"])
    except (KeyError, ValueError, TypeError) as exc:
        return {"ok": False, "error": f"malformed frame reply: {exc}",
                "limits": list(LIMITS)}
    if not png_bytes.startswith(b"\x89PNG"):
        return {"ok": False, "error": "frame reply was not a PNG",
                "limits": list(LIMITS)}
    return {
        "ok": True,
        "frame": RemoteVisionFrame(
            width=width, height=height, png_bytes=png_bytes,
            source=str(payload.get("source", "phone-camera")),
        ),
        "limits": list(LIMITS),
    }


def describe_frame(frame: RemoteVisionFrame) -> dict:
    """Describe one frame: size + OCR text when Tesseract exists.

    The frame is written to a temp file for OCR and deleted right
    after; nothing about the frame is kept. When OCR is
    unavailable the result says so and still reports the size.
    """
    result: dict = {
        "ok": True,
        "source": frame.source,
        "width": frame.width,
        "height": frame.height,
        "size_bytes": frame.size_bytes,
        "ocr_text": None,
        "limits": list(LIMITS),
    }
    tmp_path = None
    try:
        from ..ocr import ocr_image
    except Exception:  # noqa: BLE001 — OCR is optional
        result["ocr_note"] = "OCR unavailable in this environment."
        return result
    try:
        fd, tmp_path = tempfile.mkstemp(suffix=".png", prefix="peter-vision-")
        with os.fdopen(fd, "wb") as handle:
            handle.write(frame.png_bytes)
        text = ocr_image(tmp_path)
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
    if text:
        result["ocr_text"] = text.strip()[:1000]
    else:
        result["ocr_note"] = (
            "Tesseract could not read any text from this frame "
            "(not installed, or no readable text)."
        )
    return result


class LoopbackVisionResponder:
    """Phone side of remote vision (tests ONLY).

    Answers ``remote_vision.request`` with a synthetic test frame.
    The real phone responder serves a camera frame in the same
    envelope shape.
    """

    def __init__(self, width: int = 8, height: int = 8) -> None:
        self.width = width
        self.height = height

    def handle(self, envelope: dict) -> dict:
        if envelope.get("type") != MSG_REMOTE_VISION:
            return {"ok": False, "error": "not a remote-vision request"}
        png_bytes = make_test_png(self.width, self.height)
        return {
            "ok": True,
            "width": self.width,
            "height": self.height,
            "png_b64": base64.b64encode(png_bytes).decode("ascii"),
            "source": "loopback",
        }
