"""Sync the shared core to the Termux phone assistant (Phase 1, F1.2).

``peter/core.py`` is the single canonical copy of the stdlib-only
helpers shared by the laptop and the phone. Termux cannot import the
``peter`` package, so the phone carries a byte-identical copy at
``android/pa_core/core.py``. Run this after editing ``peter/core.py``:

    python scripts/sync_android_core.py

``tests/test_shared_core.py`` fails if the two copies drift.
"""

from __future__ import annotations

import os
import shutil
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = (
    ("peter/core.py", "android/pa_core/core.py"),
    ("peter/pin.py", "android/pa_core/pin.py"),
)


def main() -> int:
    for src_rel, dst_rel in FILES:
        src = os.path.join(REPO_ROOT, src_rel)
        dst = os.path.join(REPO_ROOT, dst_rel)
        if open(src, "rb").read() == open(dst, "rb").read():
            print(f"{dst_rel} is already in sync with {src_rel}.")
            continue
        shutil.copyfile(src, dst)
        print(f"Synced {src_rel} -> {dst_rel}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
