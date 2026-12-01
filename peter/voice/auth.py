"""Speaker recognition + secure voice authentication (Phase 4, V3.10/3C.18).

Two jobs, kept strictly separate — confusing them is how voice
authentication gets people robbed:

1. **Identification** — "who is speaking?" (:func:`identify_speaker`,
   via the pre-existing experimental :mod:`peter.voiceprint`). The
   answer is a hint: a name and a similarity score. It personalises
   replies ("welcome back") and it *never* authorises anything.
2. **Authorisation** — "may this sensitive action run?"
   (:func:`authorize_sensitive`). Voice alone **NEVER** authorises a
   financial or highly sensitive action (rule G12 / tracker G12).
   The function returns ``allowed=True`` only when ``pin_verified``
   is True — i.e. the user entered their PIN. A perfect voice score
   with no PIN is still refused, and the refusal says why.

The voiceprint itself is the v3.3.0 experimental feature, unchanged:
WeSpeaker embedding, threshold 0.70, validated on synthetic voices
only, "NOT strong security" by its own docstring. This module adds
the enforcement around it — the code path that makes G12 true
instead of a comment.
"""

from __future__ import annotations

import logging
import os

log = logging.getLogger(__name__)

#: The rule, as a constant, so no caller can "forget" it.
VOICE_ALONE_NEVER_AUTHORIZES = True


def identify_speaker(pcm: bytes, voiceprint_path: str | None = None,
                     model_path: str | None = None):
    """Identify the speaker: (name_or_None, score).

    Returns ``(None, 0.0)`` when no voiceprint is enrolled, no model
    is available, or the sample does not match the enrollment. The
    name is the enrolled profile name when one is stored, else
    ``"enrolled-user"``. This is identification only — see the module
    docstring.
    """
    from ..voiceprint import Voiceprint, load_voiceprint

    path = voiceprint_path or os.path.join(
        os.path.expanduser("~"), ".peter", "voiceprint.json"
    )
    stored = load_voiceprint(path)
    if not stored:
        return None, 0.0
    voiceprint = Voiceprint(model_path=model_path)
    if not voiceprint.available():
        return None, 0.0
    matched, score = voiceprint.verify(pcm, stored["embedding"])
    if not matched:
        return None, score
    name = stored.get("name") or "enrolled-user"
    return name, score


def authorize_sensitive(pin_verified: bool, voice_score: float | None = None,
                        action: str = "sensitive action") -> tuple[bool, str]:
    """(allowed, reason) for a financial/highly sensitive action.

    ``pin_verified`` must be True — the user entered their PIN (see
    :mod:`peter.pin`). ``voice_score`` is recorded in the reason for
    the audit log but cannot change the outcome: voice alone never
    authorises, however high the score. This is G12, enforced in
    code rather than documented as intent.
    """
    if pin_verified:
        return True, (
            f"{action} authorised by PIN"
            + (f" (voice score {voice_score:.2f} as identification only)"
               if voice_score is not None else "")
        )
    return False, (
        f"{action} refused: voice recognition alone never authorises "
        "financial or highly sensitive actions — PIN required (G12)"
        + (f" (voice score was {voice_score:.2f}, which changes nothing)"
           if voice_score is not None else "")
    )


def sensitive_action_gate(action: str = "sensitive action") -> str:
    """The user-facing sentence for a refused sensitive action."""
    return (
        f"I can't do that on voice alone — {action} needs your PIN. "
        "Voice recognition identifies you, it never authorises payments "
        "or sensitive actions."
    )
