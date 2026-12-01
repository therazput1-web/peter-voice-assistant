# Developer & Cybersecurity Tooling — `peter.devsec`

PETER 4.0, Phase 7 (Part 3 section G, items 46–55). Scaffolding and
analysis helpers for the Coding agent and the Cybersecurity agent.

> **Defensive only, with one guarded exception.** Everything in
> this package works on local files / local data the user supplied
> — except the defensive network scan in `peter.devsec.nmap_scan`
> (PETER 4.1, Decision 3), which checks the user's *own* network
> for open ports and services. That scan only runs after the user's
> explicit per-use confirmation (`yes <nonce>`, see
> `peter/confirm.py`), only targets loopback, RFC1918 private and
> link-local addresses, and only does TCP connect port/service
> discovery — no exploits, no payloads, no credential attacks, no
> packet crafting, no vulnerability scripts. Nothing here exploits
> anything or attacks credentials in any form, and no scan ever
> targets anyone else's network. Every other use still needs the
> user's explicit approval for that specific use. If a future
> feature would need wider network access or an active probe, it
> does **not** belong here without a new design review and a new
> authorization flow.
>
> **Honest limit:** the scan runs on the user's own device, on his
> own LAN. This VM is not on his LAN, so no real scan can run or be
> verified from here — the feature is implemented and tested with
> mocked network calls, but no scan has been run from this VM and
> none is claimed.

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
| `peter.devsec.nmap_scan` | Defensive own-network assessment (Decision 3): TCP connect port/service discovery on 16 common ports; nmap binary when present (connect scan, discovery flags only), else a pure-Python socket fallback | Yes — per-use nonce confirmation required (`scan_network(confirmed=True)`); loopback / RFC1918 / link-local targets only; public IPs, public hostnames and malformed input refused before any network activity; **no exploits, no payloads, no scripts** |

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
- **Network scan** (`nmap_scan.scan_network`): the user must approve
  the scan for that specific target, every time, by answering the
  spoken proposal with `yes <nonce>`. The voice tool only proposes
  the scan; the confirmed execution runs through
  `Assistant._execute_tool_call` (action `"network_scan"`). A scan
  proposed for one target never covers another target, and a scan
  never runs without a fresh confirmation — the library refuses
  (`confirmed=False`) before any validation or network activity.

## Explicitly out of scope (never add without a new brief)

Scanning any network that is not the user's own, port scanning
beyond the small common-port set, Nmap script/version/OS-detection
flags, vulnerability exploitation, credential brute-forcing or
testing, password cracking, phishing or social engineering helpers,
sending findings to any remote service, modifying files during a
"scan", and executing generated or user-supplied code. The one
guarded exception is the own-network defensive scan in
`peter.devsec.nmap_scan` (Decision 3): per-use confirmation,
loopback / RFC1918 / link-local targets only, TCP connect discovery
only.

## Tests

`tests/test_devsec_*.py` — one file per module; all fixtures live in
pytest tmp dirs. Run with the project test venv:

```bash
~/workspace/peter-test-venv/bin/python -m pytest tests/test_devsec_coding.py \
  tests/test_devsec_debug.py tests/test_devsec_repo.py tests/test_devsec_logs.py \
  tests/test_devsec_secure.py tests/test_devsec_docker.py tests/test_devsec_env.py \
  tests/test_devsec_nmap.py -v
```

The nmap tests mock every network touch (`socket.create_connection`,
`socket.getaddrinfo`, `subprocess.run`, `shutil.which`) — no real
scan runs in tests, and no scan has been run from this VM (it is not
on the user's LAN).

Lint only the new files:

```bash
~/workspace/peter-test-venv/bin/ruff check peter/devsec/ tests/test_devsec_*.py
```
