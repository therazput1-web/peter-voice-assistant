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
    except (ImportError, OSError, RuntimeError, AttributeError, ValueError):
        # OCR is optional.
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


#: What the LLM screen-understanding path is, stated honestly in
#: every result: the brain here is a TEXT model (the local Qwen or
#: an opted-in cloud model via :mod:`peter.brain`). It reads the
#: OCR text and the node-tree labels — it does NOT see the image
#: pixels. There is no on-device vision model: a 7B VLM does not
#: fit a 6 GB phone (see ``peter.llm.RULED_OUT_LOCAL_MODELS``).
UNDERSTANDING_LIMITS = (
    "The brain is a text model: it reads OCR text and node-tree "
    "labels, not the image pixels.",
    "No on-device vision model exists — a 7B VLM is ruled out on a "
    "6 GB phone; this is the existing local/cloud text brain, "
    "labelled as such.",
    "The description is only as good as the OCR text and the node "
    "tree; a screen with no readable text or labels yields a thin "
    "description, said so plainly.",
)


def _understanding_prompt(ocr_text: str | None, node_text: str | None,
                          app: str) -> str:
    """Build the prompt: OCR + node tree, nothing invented."""
    ocr_part = ocr_text.strip() if ocr_text else "(no text was read from the screen)"
    node_part = node_text.strip() if node_text else "(no node tree available)"
    return (
        "Describe in plain, simple words what is on this phone screen, "
        "as if answering 'is screen par kya hai?'. Use only the "
        "information below — do not invent apps, messages or buttons "
        "that are not listed. Reply in the same language as the "
        "screen text where possible, in 2-4 short sentences.\n\n"
        f"App on screen: {app or 'unknown'}\n\n"
        f"Text read from the screen (OCR):\n{ocr_part}\n\n"
        f"Screen elements (node tree, labels only):\n{node_part}"
    )


def understand_frame(frame: RemoteVisionFrame, snapshot=None,
                     brain=None) -> dict:
    """Understand one frame with the brain (LLM), not just OCR.

    Feeds the frame's OCR text (via :func:`describe_frame`) and,
    when given, the Accessibility node tree (``snapshot`` — a
    :class:`peter.android.policy.ScreenSnapshot` or anything with
    a ``describe()`` method) to the brain and returns its
    natural-language description of what is on screen.

    The image pixels themselves are NOT sent to the brain: the
    brain is a text model. That limit is disclosed in the result.
    Without a brain, or when the brain returns nothing, the result
    says so and falls back to the plain OCR + node-tree text —
    a description is never invented.
    """
    described = describe_frame(frame)
    ocr_text = described.get("ocr_text")
    node_text = None
    app = ""
    if snapshot is not None:
        try:
            node_text = snapshot.describe()
            app = getattr(snapshot, "package_name", "") or ""
        except (AttributeError, ValueError, TypeError, RuntimeError, OSError, KeyError, IndexError):
            # Node tree is optional.
            node_text = None
    base = {
        "ok": True,
        "source": frame.source,
        "width": frame.width,
        "height": frame.height,
        "ocr_text": ocr_text,
        "node_text": node_text,
        "limits": list(LIMITS) + list(UNDERSTANDING_LIMITS),
    }
    if brain is None:
        base["ok"] = False
        base["error"] = (
            "No brain available to understand the screen — only the "
            "OCR text and node tree are reported, no description made."
        )
        base["description"] = None
        base["provider"] = None
        return base
    try:
        answer = brain.ask(_understanding_prompt(ocr_text, node_text, app))
    except Exception:  # noqa: BLE001 - DELIBERATE broad: the brain is a pluggable provider; ANY brain failure means "no description", never a crash
        answer = None
    if not answer or not str(answer).strip():
        base["ok"] = False
        base["error"] = (
            "The brain returned no description for this screen."
        )
        base["description"] = None
        base["provider"] = getattr(brain, "last_provider", None)
        return base
    base["description"] = str(answer).strip()
    base["provider"] = getattr(brain, "last_provider", None)
    return base


def understand_screen(snapshot, brain=None, frame=None) -> dict:
    """Understand a screen snapshot with the brain (LLM).

    ``snapshot`` is a :class:`peter.android.policy.ScreenSnapshot`
    (from a phone bridge's ``describe()``). When a camera/screenshot
    ``frame`` is also supplied its OCR text joins the prompt; the
    node tree alone is enough for a description. Same honesty
    rules as :func:`understand_frame`: no brain means no
    description, only the plain node-tree text.
    """
    node_text = None
    app = ""
    if snapshot is not None:
        try:
            node_text = snapshot.describe()
            app = getattr(snapshot, "package_name", "") or ""
        except (AttributeError, ValueError, TypeError, RuntimeError, OSError, KeyError, IndexError):
            # Snapshot is the input.
            node_text = None
    ocr_text = None
    if frame is not None:
        described = describe_frame(frame)
        ocr_text = described.get("ocr_text")
    result = {
        "ok": True,
        "app": app,
        "ocr_text": ocr_text,
        "node_text": node_text,
        "description": None,
        "provider": None,
        "limits": list(UNDERSTANDING_LIMITS),
    }
    if brain is None:
        result["ok"] = False
        result["error"] = (
            "No brain available to understand the screen — the node "
            "tree above is all there is, no description made."
        )
        return result
    try:
        answer = brain.ask(_understanding_prompt(ocr_text, node_text, app))
    except Exception:  # noqa: BLE001 - DELIBERATE broad: the brain is a pluggable provider; ANY brain failure means "no description", never a crash
        answer = None
    if not answer or not str(answer).strip():
        result["ok"] = False
        result["error"] = "The brain returned no description for this screen."
        result["provider"] = getattr(brain, "last_provider", None)
        return result
    result["description"] = str(answer).strip()
    result["provider"] = getattr(brain, "last_provider", None)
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
