"""Fall-detection + SOS cancel-countdown (v3.8.0) — PROTOTYPE ONLY.

PROTOTYPE: this module is a *simulation harness*, not a safety feature.
It runs only on synthetic accelerometer samples in the VM (no real
sensor exists here), its thresholds are community numbers that have
NOT been verified on a real fall, and it must NEVER be presented as
"fall detection", a safety claim, or a replacement for the manual SOS
(``peter/sos.py``) and the "I fell / help" voice trigger. Shipping it
as a real safety feature needs: real falls simulated by the user himself,
a cancel countdown he can actually reach, measured false-positive /
false-negative rates, and the failure modes documented. Until then,
this is a prototype for that future work — nothing more.

The detection pattern (from the v3.6.0 study, §2.6, community numbers,
unverified): free-fall, then an impact spike, then stillness.

1. **Free-fall:** acceleration magnitude drops below ~0.4 g for at
   least ~0.08 s (the phone is in the air).
2. **Impact:** within 1.0 s after free-fall ends, magnitude spikes
   above ~3.0 g (the phone — and, presumably, the person — hits).
3. **Stillness:** for the next ~2.0 s, magnitude stays near 1 g with
   little variation (the person is not moving afterwards).

All three phases must happen in order or there is no detection. A
bump alone (no free-fall), a drop of the phone that is then picked up
(no stillness), and normal walking (no free-fall, no spike) all return
None. Samples are ``(t_seconds, ax, ay, az)`` tuples in **g units**
(1 g ≈ 9.81 m/s² at rest); the caller converts raw m/s² if needed.

The SOS cancel-countdown (``SosCountdown``) is the other half of the
prototype: after a candidate fall, Peter would start a countdown
(default 30 s) the user can cancel. Only if the countdown expires
uncancelled would SOS be sent — and the *sending* itself is not done
here; the caller uses ``peter/sos.py``. The countdown is pure logic
with injectable time, so it is fully VM-testable.
"""

from __future__ import annotations

import math
import time

#: Prototype thresholds — community numbers, UNVERIFIED (see docstring).
FREEFALL_MAX_G = 0.4        # magnitude below this counts as free-fall
FREEFALL_MIN_S = 0.08       # free-fall must last at least this long
IMPACT_MIN_G = 3.0          # magnitude above this counts as an impact
IMPACT_WINDOW_S = 1.0       # impact must follow free-fall within this
STILLNESS_S = 2.0           # stillness must last at least this long
STILLNESS_MIN_G = 0.8       # stillness magnitude stays in this band...
STILLNESS_MAX_G = 1.25      # ...and its spread stays under this:
STILLNESS_SPREAD_G = 0.3

#: Default cancel-countdown length (seconds) after a candidate fall.
DEFAULT_COUNTDOWN_S = 30.0


def magnitude(sample: tuple[float, float, float, float]) -> float:
    """Acceleration magnitude in g for one ``(t, ax, ay, az)`` sample."""
    _, ax, ay, az = sample
    return math.sqrt(ax * ax + ay * ay + az * az)


def detect_fall(samples: list[tuple[float, float, float, float]]) -> dict | None:
    """Detect a candidate fall in simulated accelerometer samples.

    Returns ``{"fall": True, ...}`` (with ``"confidence": "prototype"``)
    when free-fall -> impact -> stillness all happen in order, else
    None. Empty or too-short input returns None. This is a prototype:
    the result means "worth starting the cancel countdown", never
    "a fall definitely happened".
    """
    if not samples or len(samples) < 3:
        return None
    mags = [magnitude(s) for s in samples]
    times = [s[0] for s in samples]

    # Phase 1: free-fall — a run of low-magnitude samples lasting
    # at least FREEFALL_MIN_S.
    freefall_end = None
    run_start = None
    for i, mag in enumerate(mags):
        if mag < FREEFALL_MAX_G:
            if run_start is None:
                run_start = i
        else:
            if run_start is not None and times[i - 1] - times[run_start] >= FREEFALL_MIN_S:
                freefall_end = i - 1
                break
            run_start = None
    if freefall_end is None:
        return None
    if run_start is None:
        # Unreachable: freefall_end is only set inside the branch
        # where a run had started (run_start is not None there).
        return None
    freefall_time = times[run_start]

    # Phase 2: impact — a spike above IMPACT_MIN_G within
    # IMPACT_WINDOW_S after free-fall ends.
    impact_idx = None
    for i in range(freefall_end + 1, len(mags)):
        if times[i] - times[freefall_end] > IMPACT_WINDOW_S:
            break
        if mags[i] > IMPACT_MIN_G:
            impact_idx = i
            break
    if impact_idx is None:
        return None
    impact_time = times[impact_idx]

    # Phase 3: stillness — from just after the impact, magnitude stays
    # near 1 g with a small spread for at least STILLNESS_S.
    still_start = impact_idx + 1
    still_end = None
    for i in range(still_start, len(mags)):
        if times[i] - times[still_start] < STILLNESS_S:
            continue
        window = mags[still_start:i + 1]
        if (all(STILLNESS_MIN_G <= m <= STILLNESS_MAX_G for m in window)
                and max(window) - min(window) <= STILLNESS_SPREAD_G):
            still_end = i
            break
        # Stillness broke before the window completed: keep scanning
        # from the next sample as a fresh stillness window.
        still_start = i + 1
        if times[i] - times[impact_idx] > STILLNESS_S + 2.0:
            break
    if still_end is None:
        return None

    return {
        "fall": True,
        "confidence": "prototype",
        "freefall_time": freefall_time,
        "impact_time": impact_time,
        "stillness_seconds": round(times[still_end] - times[still_start], 2),
    }


class SosCountdown:
    """Cancel-countdown after a candidate fall (prototype, pure logic).

    ``start()`` begins the countdown; ``cancel()`` stops it (the user
    is fine); ``state(now)`` is ``"idle"``, ``"counting"``,
    ``"cancelled"`` or ``"expired"``. ``should_send_sos(now)`` is True
    only once the countdown has expired uncancelled — that is the
    single moment the caller may send the SOS (via ``peter/sos.py``).
    Time is injectable (``now`` in seconds, e.g. ``time.monotonic()``)
    so tests never wait on a wall clock.
    """

    def __init__(self, duration_s: float = DEFAULT_COUNTDOWN_S):
        self.duration_s = float(duration_s)
        self._started_at: float | None = None
        self._cancelled = False

    def start(self, now: float | None = None) -> None:
        """Begin (or restart) the countdown at ``now``."""
        self._started_at = time.monotonic() if now is None else float(now)
        self._cancelled = False

    def cancel(self) -> None:
        """The user cancelled: no SOS will be sent for this countdown."""
        self._cancelled = True

    def remaining(self, now: float | None = None) -> float:
        """Seconds left; 0.0 when idle, cancelled, or expired."""
        if self._started_at is None or self._cancelled:
            return 0.0
        now = time.monotonic() if now is None else float(now)
        return max(0.0, self.duration_s - (now - self._started_at))

    def state(self, now: float | None = None) -> str:
        """``"idle"`` | ``"counting"`` | ``"cancelled"`` | ``"expired"``."""
        if self._started_at is None:
            return "idle"
        if self._cancelled:
            return "cancelled"
        if self.remaining(now) <= 0.0:
            return "expired"
        return "counting"

    def should_send_sos(self, now: float | None = None) -> bool:
        """True only when the countdown expired without a cancel."""
        return self.state(now) == "expired"
