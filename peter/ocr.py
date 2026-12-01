"""Photo OCR (v3.4.0).

"is photo me kya likha hai" — read the text in a photo with
Tesseract (``pkg install tesseract`` on Termux; ``apt install
tesseract-ocr`` on a laptop) and speak it back. When Tesseract is not
installed Peter says so plainly and tells the user the one install
command — it never pretends to have read the photo.

The photo is either the newest one in the camera folder (phone:
``/sdcard/DCIM/Camera``) or a file path the user gives ("ocr
/sdcard/Download/note.jpg"). ``runner`` is injectable so tests can
fake the Tesseract binary.
"""

from __future__ import annotations

import os
import shutil
import subprocess

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff")


def tesseract_available() -> bool:
    """True when the `tesseract` binary is on this device."""
    return shutil.which("tesseract") is not None


def _default_runner(args, timeout: int = 30):
    try:
        result = subprocess.run(
            args, capture_output=True, text=True, timeout=timeout
        )
        return result.returncode, result.stdout, result.stderr
    except (OSError, subprocess.SubprocessError, ValueError):
        return 1, "", ""


def ocr_image(path: str, lang: str = "eng+hin", runner=None) -> str | None:
    """Text in an image, or None when it cannot be read.

    ``runner`` is a ``(args, timeout) -> (returncode, stdout, stderr)``
    callable (tests pass a fake). Returns None when Tesseract is
    missing, the file is missing, or nothing readable is found.
    """
    if not path or not os.path.isfile(path):
        return None
    if runner is None and not tesseract_available():
        return None
    run = runner or _default_runner
    code, out, _err = run(
        ["tesseract", path, "stdout", "--psm", "6", "-l", lang], timeout=60
    )
    if code != 0:
        return None
    text = " ".join((out or "").split())
    return text or None


def latest_photo(folders: list[str]) -> str | None:
    """Newest image file in any of ``folders`` (camera roll first)."""
    newest: str | None = None
    newest_mtime = -1.0
    for folder in folders:
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            if not name.lower().endswith(IMAGE_EXTS):
                continue
            path = os.path.join(folder, name)
            try:
                mtime = os.path.getmtime(path)
            except OSError:
                continue
            if mtime > newest_mtime:
                newest_mtime = mtime
                newest = path
    return newest


def find_image_file(name: str, search_roots: list[str]) -> str | None:
    """Find an image by (partial) file name under the search roots."""
    needle = (name or "").strip().lower()
    if not needle:
        return None
    for root in search_roots:
        for dirpath, _dirs, files in os.walk(root):
            for filename in files:
                if not filename.lower().endswith(IMAGE_EXTS):
                    continue
                if needle in filename.lower():
                    return os.path.join(dirpath, filename)
    return None
