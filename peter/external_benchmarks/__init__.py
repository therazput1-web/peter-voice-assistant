"""External-benchmark adapters (PETER 5.0 Section 11, items 11.1-11.4).

Pure interface/mapping code between Peter and the official
GAIA, WebArena, OSWorld, and AndroidWorld harnesses. Nothing here
runs a benchmark: WebArena, OSWorld, and AndroidWorld need an
environment this VM does not have (Docker + self-hosted sites, a
desktop VM with KVM, an Android emulator), and GAIA needs a gated
dataset download (an accepted-terms Hugging Face token). See
``docs/external-benchmarks/`` for the per-benchmark setup docs,
the dated feasibility verdicts, and the exact unblock condition
for each.

Submodules:

- :mod:`peter.external_benchmarks.environment` — side-effect-free
  probes (Docker? KVM? emulator? display?) and per-benchmark
  readiness.
- :mod:`peter.external_benchmarks.gaia` — GAIA quasi-exact-match
  scoring, final-answer extraction, deterministic subset
  selection, and the gated validation-split loader.
- :mod:`peter.external_benchmarks.webarena` — task-config parsing,
  id-based action mapping onto ``peter.computer.browser``, and the
  ``string_match`` reference checks.
- :mod:`peter.external_benchmarks.osworld` — action validation and
  mapping from ``peter.computer.desktop`` onto OSWorld's action
  space.
- :mod:`peter.external_benchmarks.androidworld` — ADB command
  building (argv vectors, never a shell) and task-state parsing.
"""

from __future__ import annotations

__all__ = [
    "androidworld",
    "environment",
    "gaia",
    "osworld",
    "webarena",
]

from . import androidworld, environment, gaia, osworld, webarena
