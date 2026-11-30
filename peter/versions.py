"""Version support matrix (Phase 1, F1.21).

One place that says which Python versions Peter supports. The rule:
3.11–3.12 are supported; 3.13+ works with a patch (the
``audioop-lts`` / ``standard-aifc`` backports, because CPython 3.13
removed ``audioop`` / ``aifc`` and SpeechRecognition 3.10.4 still
imports them). 3.10 is the declared minimum but is no longer tested.
"""

from __future__ import annotations

import sys

#: (major, minor) -> support status.
SUPPORTED: dict[tuple[int, int], str] = {
    (3, 10): "minimum (untested)",
    (3, 11): "supported",
    (3, 12): "supported",
    (3, 13): "supported with patch (audioop-lts + standard-aifc)",
    (3, 14): "supported with patch (audioop-lts + standard-aifc)",
}

MATRIX_TEXT = (
    "Python support: 3.11–3.12 supported; 3.13+ with patch "
    "(audioop-lts + standard-aifc backports); 3.10 minimum, untested."
)


def current_support() -> str:
    """Support status for the running interpreter."""
    return SUPPORTED.get(sys.version_info[:2], "unsupported")


def is_supported() -> bool:
    return current_support().startswith("supported")
