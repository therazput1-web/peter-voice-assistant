# External benchmarks — setup index (PETER 5.0 Section 11)

Feasibility and prep for the three environment-bound benchmarks
(items 11.2–11.4), done 2026-12-02. GAIA (11.1) and AgentDojo (11.5)
are separate workers' items and are not covered here — GAIA's own
setup doc is [gaia-setup.md](gaia-setup.md) (BLOCKED: gated
dataset, HTTP 401 without an accepted-terms HF token; adapter +
runner + 37 tests ready, no score exists).

## Verdicts (all BLOCKED — with proof, not assumed)

| Benchmark | Verdict | Exact missing piece |
|---|---|---|
| WebArena (11.2) | **BLOCKED** | Docker + the self-hosted site stack. No container runtime on this VM, and the cell (1.5 CPU, 6 GiB RAM) cannot host the stack anyway (GitLab alone ~4 GB). |
| OSWorld (11.3) | **BLOCKED** | A desktop VM. KVM flags: 0, `/dev/kvm` absent, no hypervisor, no Docker. This VM is itself virtualized, so nested virtualization is unavailable. |
| AndroidWorld (11.4) | **BLOCKED** | The emulator. ADB + SDK command-line tools are present, but there is no emulator package, no system image, no AVD, and no attached device — and no KVM for x86 acceleration. |

No run has happened for any of the three. **No score exists, and no
report file under `evals/reports/` was created by this work.**
A blocked verdict is a result, not a failure — it must never be
papered over with a fake run.

## Setup docs

- [WebArena setup](webarena-setup.md) — harness v0.2.0 @
  `dce04686`, 812 tasks, Apache-2.0; adapter gaps (scroll/hover/
  press/tabs); unblock = Docker host with ≥16 GB RAM.
- [OSWorld setup](osworld-setup.md) — harness @ `98c0c708`,
  369 tasks, Apache-2.0; unblock = KVM host, or Modal/Daytona/AWS.
- [AndroidWorld setup](androidworld-setup.md) — harness @
  `55ddaf5e`, 116 tasks / 20 apps, Apache-2.0; unblock = emulator +
  system image + AVD on a KVM host, or a physical device.

Each doc records the harness identity (repo, pinned commit,
license, task count), the exact setup commands, the environment
check results for this VM with the evidence commands, the
adapter/interface Peter needs, the adapter gaps, and the precise
unblock condition (whose action / what hardware).

## Adapters (pure interfaces — unit-tested, no environment needed)

| Module | Tests | What it does |
|---|---|---|
| `peter/external_benchmarks/environment.py` | `tests/test_section11_environment.py` | Side-effect-free probes (Docker? KVM? emulator? display? Playwright? PyAutoGUI?) + per-benchmark readiness. Never installs, downloads, or starts a daemon. |
| `peter/external_benchmarks/webarena.py` | `tests/test_section11_webarena.py` | Task-config parsing (schema verified against `test.raw.json` at the pinned commit), start-URL placeholder resolution, id-based action → `BrowserDriver` mapping, local `string_match` re-implementation (tests only). |
| `peter/external_benchmarks/osworld.py` | `tests/test_section11_osworld.py` | `OSWorldAction` validation (1920x1080 guest screen), `peter.computer.desktop` → OSWorld mapping, observation requests, trajectory budget check. |
| `peter/external_benchmarks/androidworld.py` | `tests/test_section11_androidworld.py` | ADB argv builders (never a shell string), Pixel 6 1080x2400 coordinate validation, `JSONAction` → ADB, emulator launch command, task-state parsing. `open_app` refuses packages outside `peter.android.policy.PERMITTED_APPS`. |

62 new tests, all passing, no network, no subprocess, mocked
drivers/VM/emulator throughout. The adapters add no tools: the
77 Agent Tools and 34 function-calling tools are unchanged
(verified by the existing suite — see the report back).

## Re-checking the verdicts

```bash
/home/hatch/workspace/peter-test-venv/bin/python -c \
  "import sys; sys.path.insert(0, '.'); \
   from peter.external_benchmarks.environment import probe_all, benchmark_readiness; \
   r = probe_all(); print({k: v.available for k, v in r.items()}); \
   print(benchmark_readiness(r))"
```

If any probe flips to available on another machine, the verdicts in
the per-benchmark docs must be re-checked there — do not carry the
2026-12-02 verdicts over blindly.
