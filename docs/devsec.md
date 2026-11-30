# Developer & Cybersecurity Tooling — `peter.devsec`

PETER 4.0, Phase 7 (Part 3 section G, items 46–55). Scaffolding and
analysis helpers for the Coding agent and the Cybersecurity agent.

> **Defensive only.** Nothing in this package scans a network, probes
> a host, runs Nmap, exploits anything, or attacks credentials in any
> form. Nothing here touches the network at all. Every tool works on
> local files / local data the user supplied, and every use needs the
> user's explicit approval for that specific use. If a future feature
> would need network access or an active probe, it does **not** belong
> here without a new design review and a new authorization flow.

The fictional sample user in examples and tests is "Alex". No personal
data is hardcoded anywhere in this package.

## Modules

| Module | What it does | Genuinely implemented |
|---|---|---|
| `peter.devsec.coding` | Template-based code scaffolding (Python, Java, C++, JavaScript, HTML, CSS) + HTML page / CSS generation + PDF reports | Yes — deterministic templates; PDF via reportlab when installed, plain-text fallback otherwise |
| `peter.devsec.debug` | Parses a Python traceback (passed in as data), extracts the failing frame/function, builds a minimal pytest skeleton + a checks checklist | Yes — deterministic parsing; **never invents a fix** |
| `peter.devsec.repo` | Analyses a local repo directory: file/language counts, line counts, test presence, dependency files + names, coverage markers; produces a PR review checklist | Yes — read-only, local paths only, no API calls |
| `peter.devsec.logs` | Parses local log files (Python logging, ISO, syslog-ish, Apache common log), counts error classes, builds timelines, flags suspicious patterns (failed logins, repeated errors) with counts | Yes — analysis only |
| `peter.devsec.secure` | Static checks: hardcoded-secret regex scan, overly broad permissions, plaintext credential files | Yes — read-only reporting; secret values are **never** included in output and credential files' contents are never read |
| `peter.devsec.docker` | Parses local Dockerfiles / compose files; lists local images/containers only if the `docker` CLI exists | Yes — parsing is real; listing is guarded (reports "unavailable" when Docker is absent); **never** starts/stops/builds/removes anything |
| `peter.devsec.env` | Detects installed toolchains (python, node, java, git, docker, npm, pip) and reports versions | Yes — detection only; **never installs anything** |

## What is interface-only / honestly limited

- **No LLM anywhere in this package.** `coding.generate_snippet`
  returns fixed templates, not generated code. Real code generation
  still needs the Coding agent + an LLM call, wired in Phase 7.
- **No auto-fix.** `debug` suggests a test skeleton and a checklist,
  not a repair. Nothing is edited automatically.
- **No coverage measurement.** `repo` only reports whether coverage
  config/markers exist; it does not run tests or compute coverage.
- **No real PDF without reportlab.** `coding.generate_pdf_report`
  writes a genuine PDF only when reportlab is installed; otherwise it
  writes a plain-text file (`.txt`) and says so in the result.
- **Compose parsing is a subset parser** (service names, images,
  container names, ports) because PyYAML is not a Peter dependency.
  Complex files are flagged `partial: True` rather than mis-parsed.
- **Docker listing needs a local Docker daemon/CLI.** Without it,
  the functions report `available: False` — they do not install or
  start Docker.
- **Secret patterns are heuristics.** A match can be a test fixture
  or placeholder. Every finding needs human review.

## What needs the user's explicit authorization per use (and is NOT done here)

These tools must only run after the user approves that specific use,
with the scope stated (which directory / file, and why). The package
itself performs no authorization — the calling agent must obtain it
first (see `peter/confirm.py` conventions in Phase 1) and pass the
user-approved path in:

- **Scanning a codebase** (`secure.scan_secrets`, `repo.analyse_repo`):
  the user must approve the directory. Never scan a directory the
  user did not name — especially not another person's code, and never
  exfiltrate findings anywhere.
- **Reading logs** (`logs.parse_log_file`): the user must approve the
  log file. Logs can contain other people's data; only the file the
  user named is read.
- **Generating code / reports** (`coding.*`): the user must approve
  the destination path. Generated scaffolding is unreviewed template
  text until the user reads it.
- **Docker listing** (`docker.list_images`, `docker.list_containers`):
  the user must approve inspecting their local Docker state.
- **Toolchain detection** (`env.detect_toolchains`): read-only, but
  still only run when the user asks for an environment check.

## Explicitly out of scope (never add without a new brief)

Network scanning, port scanning, Nmap, vulnerability exploitation,
credential brute-forcing or testing, password cracking, phishing or
social engineering helpers, sending findings to any remote service,
modifying files during a "scan", and executing generated or
user-supplied code.

## Tests

`tests/test_devsec_*.py` — one file per module; all fixtures live in
pytest tmp dirs. Run with the project test venv:

```bash
~/workspace/peter-test-venv/bin/python -m pytest tests/test_devsec_coding.py \
  tests/test_devsec_debug.py tests/test_devsec_repo.py tests/test_devsec_logs.py \
  tests/test_devsec_secure.py tests/test_devsec_docker.py tests/test_devsec_env.py -v
```

Lint only the new files:

```bash
~/workspace/peter-test-venv/bin/ruff check peter/devsec/ tests/test_devsec_*.py
```
