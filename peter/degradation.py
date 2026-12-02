"""Graceful degradation matrix (Phase 1, S5.10 / 2D.25).

When something Peter depends on is missing, Peter must say so
plainly and keep working with what is left — never pretend, never
crash. The matrix is the single place that maps each capability to
its fallback:

    model missing  -> web search answers, LLM step skipped
    network down   -> offline-only answers (time, memory, files, quiz)
    microphone busy/unavailable -> text mode
    TTS unavailable -> text replies only
    wake word unavailable -> push-to-talk / typed commands

:func:`degradation_status` evaluates the matrix from explicit
availability flags (callers probe the real hardware); :func:`detect`
does best-effort live probing with short timeouts and never raises.
"""

from __future__ import annotations

import os
import socket
import threading
import time
from datetime import datetime, timezone

#: capability -> (what it needs, fallback behaviour)
MATRIX: dict[str, dict[str, str]] = {
    "local_llm": {
        "requires": "a downloaded GGUF model + llama-cpp-python",
        "fallback": "Web search answers; the LLM step is skipped.",
    },
    "network": {
        "requires": "internet access",
        "fallback": "Offline-only answers: time, memory, files, quiz.",
    },
    "microphone": {
        "requires": "a working microphone + SpeechRecognition/Vosk",
        "fallback": "Text mode — type commands instead of speaking.",
    },
    "tts": {
        "requires": "pyttsx3 / Piper voice",
        "fallback": "Text replies only, nothing spoken.",
    },
    "wake_word": {
        "requires": "OpenWakeWord + the hey-peter.onnx model",
        "fallback": "Push-to-talk / typed commands; no wake word.",
    },
    "gemini": {
        "requires": "opt-in + the user's own Gemini API key",
        "fallback": "Local model / web search only.",
    },
}


def degradation_status(available: dict[str, bool]) -> list[dict]:
    """One row per capability: available?, fallback when not.

    ``available`` maps capability names to True/False; anything not
    mentioned is reported as unknown (not assumed working).
    """
    rows = []
    for name, info in MATRIX.items():
        state = available.get(name)
        rows.append({
            "capability": name,
            "available": state,
            "status": "ok" if state is True else ("degraded" if state is False else "unknown"),
            "requires": info["requires"],
            "fallback": "" if state is True else info["fallback"],
        })
    return rows


def probe_network(timeout: float = 2.0) -> bool:
    """Real network probe: a TCP connect to a public DNS resolver.

    No HTTP, no DNS lookup of a hostname (the connect itself is the
    test), short timeout, never raises — False means "no route to the
    internet right now", not "the internet is down everywhere".
    """
    try:
        with socket.create_connection(("8.8.8.8", 53), timeout=timeout):
            return True
    except OSError:
        return False


def detect(probe_network_fn=None) -> dict[str, bool]:
    """Best-effort live probe; never raises.

    ``probe_network_fn`` is an injectable ``() -> bool`` (tests pass
    a fake); the default is the real :func:`probe_network` — the
    network entry is no longer hardcoded False.
    """
    from .llm import find_model

    probe = probe_network_fn or probe_network
    try:
        network = bool(probe())
    except Exception:  # noqa: BLE001 - a probe must never break detect()
        network = False
    return {
        "local_llm": find_model() is not None,
        "network": network,
        "microphone": False,  # no stdlib way to prove a mic exists; callers probe it
        "tts": True,  # pyttsx3 import is cheap; failure surfaces at use
        "wake_word": os.path.exists(
            os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                "models", "hey-peter.onnx",
            )
        ),
        "gemini": False,  # opt-in + own key; checked by the brain gate, not here
    }


# ---------------------------------------------------------------------------
# Offline capability report (PETER 4.1, item 176)
#
# The report is GENERATED from the live MATRIX, never hand-written:
# every feature row is computed from degradation_status() of the
# probed availability, so the document cannot drift from the code.
# ---------------------------------------------------------------------------

#: Feature -> capabilities it needs + what happens offline.
#: ``offline`` is the status when a required capability is missing:
#: "degraded" means Peter still answers with the matrix fallback,
#: "needs_internet" means the feature cannot run at all offline.
OFFLINE_FEATURES: dict[str, dict[str, object]] = {
    "time and date": {"requires": [], "offline": "works_offline"},
    "reminders": {"requires": [], "offline": "works_offline"},
    "expenses": {"requires": [], "offline": "works_offline"},
    "deadlines": {"requires": [], "offline": "works_offline"},
    "memory recall (stored facts)": {"requires": [], "offline": "works_offline"},
    "quiz and study mode": {"requires": [], "offline": "works_offline"},
    "local files and notes": {"requires": [], "offline": "works_offline"},
    "local LLM answers": {"requires": ["local_llm"], "offline": "degraded"},
    "voice input (speech recognition)": {"requires": ["microphone"], "offline": "degraded"},
    "spoken replies (TTS)": {"requires": ["tts"], "offline": "degraded"},
    "wake word ('Hey Peter')": {"requires": ["wake_word"], "offline": "degraded"},
    "weather": {"requires": ["network"], "offline": "needs_internet"},
    "news and web search": {"requires": ["network"], "offline": "needs_internet"},
    "Gemini cloud answers": {"requires": ["network", "gemini"], "offline": "needs_internet"},
}


def offline_capability_report(available: dict[str, bool] | None = None) -> dict:
    """Build the offline-capability report from the live matrix.

    ``available`` maps capability names to True/False; when omitted
    the live :func:`detect` probe runs. Every row is derived from
    :func:`degradation_status` — no feature status is hand-written.
    """
    if available is None:
        available = detect()
    capabilities = degradation_status(available)
    by_name = {row["capability"]: row for row in capabilities}
    features = []
    for name, spec in OFFLINE_FEATURES.items():
        requires = list(spec["requires"])  # type: ignore[call-overload]
        missing = [c for c in requires if by_name.get(c, {}).get("available") is not True]
        if not requires:
            status = "works_offline"
        elif not missing:
            status = "works_offline"
        else:
            status = str(spec["offline"])
        features.append({
            "feature": name,
            "requires": requires,
            "missing": missing,
            "status": status,
            "fallback": "; ".join(
                by_name[c]["fallback"] for c in missing if by_name.get(c, {}).get("fallback")
            ) if missing else "",
        })
    summary = {
        "works_offline": sum(1 for f in features if f["status"] == "works_offline"),
        "degraded": sum(1 for f in features if f["status"] == "degraded"),
        "needs_internet": sum(1 for f in features if f["status"] == "needs_internet"),
    }
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "generated_from": "peter.degradation.MATRIX + OFFLINE_FEATURES (live code, not hand-written claims)",
        "capabilities": capabilities,
        "features": features,
        "summary": summary,
    }


def render_offline_report(report: dict) -> str:
    """Render :func:`offline_capability_report` as Markdown."""
    lines = [
        "# Peter — Offline Capabilities",
        "",
        f"Generated {report['generated_at']} from the live capability "
        "matrix in `peter/degradation.py` (`MATRIX` + `OFFLINE_FEATURES`). "
        "Every row below is computed from that matrix, not hand-written: "
        "re-running the generator updates this document when the code changes.",
        "",
        f"Summary: {report['summary']['works_offline']} features work offline, "
        f"{report['summary']['degraded']} degrade with a fallback, "
        f"{report['summary']['needs_internet']} need internet.",
        "",
        "## Capabilities",
        "",
        "| Capability | Available | Status | Requires | Fallback when unavailable |",
        "|---|---|---|---|---|",
    ]
    for row in report["capabilities"]:
        lines.append(
            f"| {row['capability']} | {row['available']} | {row['status']} | "
            f"{row['requires']} | {row['fallback'] or '—'} |"
        )
    lines += ["", "## Features", "",
              "| Feature | Status | Requires | Missing | Fallback |",
              "|---|---|---|---|---|"]
    for feat in report["features"]:
        lines.append(
            f"| {feat['feature']} | {feat['status']} | "
            f"{', '.join(feat['requires']) or 'nothing (local only)'} | "
            f"{', '.join(feat['missing']) or '—'} | {feat['fallback'] or '—'} |"
        )
    lines += ["",
              "## How to regenerate",
              "",
              "```python",
              "from peter.degradation import offline_capability_report, render_offline_report",
              "from pathlib import Path",
              "Path('docs/offline-capabilities.md').write_text(",
              "    render_offline_report(offline_capability_report()))",
              "```",
              "",
              "The test `tests/test_p9_health.py::test_offline_report_matches_live_matrix` "
              "regenerates the report and checks it matches the matrix.",
              ""]
    return "\n".join(lines)


def write_offline_report(path, available: dict[str, bool] | None = None) -> str:
    """Generate the report and write it to ``path``. Returns the text."""
    text = render_offline_report(offline_capability_report(available))
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return text


# ---------------------------------------------------------------------------
# Reconnection recovery (PETER 4.1, item 178)
#
# There is NO work queue in this codebase to resume (no queue module,
# no pending-jobs table for network work — grep: nothing to resume),
# so this is the prober + state machine + reconnect hook only: it
# re-probes a dropped connection with exponential backoff, walks
# online -> degraded -> offline -> online, and calls ``on_reconnect``
# when connectivity returns so the caller can resume whatever it
# was doing. It never touches the real network in tests — the probe
# is injected.
# ---------------------------------------------------------------------------

class ConnectionMonitor:
    """Re-probe a dropped connection with backoff; report transitions.

    States: ``online`` (last probe ok), ``degraded`` (one probe
    failed), ``offline`` (two or more consecutive failures).
    ``on_transition(old, new)`` fires on every state change;
    ``on_reconnect()`` fires once when the state returns to online
    after being degraded/offline — the caller's resume hook.
    """

    def __init__(self, probe=None, *, base_delay: float = 1.0,
                 max_delay: float = 60.0, on_transition=None,
                 on_reconnect=None):
        self.probe = probe or probe_network
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.on_transition = on_transition
        self.on_reconnect = on_reconnect
        self.state = "online"
        self.consecutive_failures = 0
        self.checks = 0
        self.transitions: list[tuple[str, str]] = []

    def _set_state(self, new: str) -> None:
        old = self.state
        if old == new:
            return
        self.state = new
        self.transitions.append((old, new))
        if self.on_transition is not None:
            self.on_transition(old, new)
        if new == "online" and old in ("degraded", "offline") and self.on_reconnect is not None:
            self.on_reconnect()

    def check(self) -> str:
        """One probe; returns the new state. Never raises."""
        self.checks += 1
        try:
            ok = bool(self.probe())
        except Exception:  # noqa: BLE001 - a failing probe is "offline", not a crash
            ok = False
        if ok:
            self.consecutive_failures = 0
            self._set_state("online")
        else:
            self.consecutive_failures += 1
            self._set_state("degraded" if self.consecutive_failures == 1 else "offline")
        return self.state

    def next_delay(self) -> float:
        """Exponential backoff between re-probes, capped at max_delay."""
        if self.consecutive_failures == 0:
            return self.base_delay
        return min(self.max_delay, self.base_delay * (2 ** (self.consecutive_failures - 1)))

    def run(self, *, max_checks: int | None = None, sleep=None,
            stop_event: threading.Event | None = None) -> str:
        """Re-probe loop: check, wait ``next_delay()``, repeat.

        Stops after ``max_checks`` checks or when ``stop_event`` is
        set. ``sleep`` is injectable (tests pass a no-op). Returns
        the final state.
        """
        _sleep = sleep or time.sleep
        done = 0
        while True:
            if stop_event is not None and stop_event.is_set():
                break
            if max_checks is not None and done >= max_checks:
                break
            self.check()
            done += 1
            if stop_event is not None and stop_event.is_set():
                break
            if max_checks is not None and done >= max_checks:
                break
            _sleep(self.next_delay())
        return self.state
