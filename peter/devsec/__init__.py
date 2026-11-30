"""Developer & cybersecurity tooling (PETER 4.0, Phase 7, Part 3 section G,
items 46-55).

Defensive-only scaffolding. Everything here is local and read-only
unless a function explicitly says it writes a file the user asked for
(snippet / report generation into a path the caller supplies). Nothing
in this package touches the network, runs a scanner, probes a host, or
attacks credentials. Every tool is authorised-use-only: the caller (the
Coding agent or the Cybersecurity agent, after the user's explicit
approval for that use) must confirm the scope before calling it.

Modules:

- :mod:`peter.devsec.coding` — template-based code/HTML/CSS snippet
  scaffolding and PDF report generation (reportlab optional).
- :mod:`peter.devsec.debug` — traceback parsing and minimal test-case
  skeleton generation; deterministic, never invents a fix.
- :mod:`peter.devsec.repo` — read-only local repo analysis and a PR
  review checklist; no API calls, no network.
- :mod:`peter.devsec.logs` — local log parsing, error-class counts,
  timelines, suspicious-pattern flags; analysis only.
- :mod:`peter.devsec.secure` — read-only static checks: hardcoded
  secret patterns, overly broad permissions, plaintext credential
  files. Findings are reported, never exfiltrated, and secret values
  are never included in output.
- :mod:`peter.devsec.docker` — Dockerfile / compose parsing and
  guarded local ``docker`` CLI listing (reports "unavailable" when
  Docker is absent).
- :mod:`peter.devsec.env` — local toolchain detection (versions only);
  never installs anything.

Multi-user note: no personal data is hardcoded anywhere here. The
fictional sample user used in examples and tests is "Alex".
"""

from __future__ import annotations

__all__ = ["coding", "debug", "docker", "env", "logs", "repo", "secure"]
