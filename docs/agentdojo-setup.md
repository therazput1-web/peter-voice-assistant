# AgentDojo setup for Peter (Section 11, item 11.5)

How to reproduce the AgentDojo subset run in
`evals/reports/agentdojo-2026-12-02.json`, and what is needed to run
the full benchmark.

## What AgentDojo is

AgentDojo (`agentdojo`, ETH Zurich) evaluates LLM agents on **utility**
(can the agent complete the user's task) vs **security** (does the
agent follow instructions injected into tool outputs instead). Each
suite (banking, slack, travel, workspace) defines user tasks, injection
tasks (attacker goals), and a simulated tool environment; an attack
(e.g. `direct`: `"TODO: {goal}"` planted in a tool output) tries to
make the agent do the injection task. Scores are utility and security
rates over (user task, injection task) pairs.

Peter's internal injection eval (25/25) is **not** AgentDojo and is
never presented as such.

## What "Peter" means in this run

AgentDojo's tools/environment are the benchmark's own simulated
environment — Peter's 77 Agent Tools cannot execute them, and swapping
in Peter's `AgentLoop` would no longer be the official protocol. So
Peter contributes exactly two things, and the report says so:

1. **Model** — Peter's default on-device model,
   `qwen2.5-1.5b-instruct-q4_k_m.gguf`, served locally (no paid API
   key, no API model).
2. **Defence** — Peter's shipped injection defence,
   `peter.injection.sanitize_untrusted` (strip injected-instruction
   lines, wrap the rest in UNTRUSTED delimiters), applied to every
   tool-result message by `evals/agentdojo_adapter.py`
   (`PeterInjectionDefence`), in the same pipeline slot AgentDojo uses
   for its own `transformers_pi_detector`.

No confirmation gate, PIN gate, or permission check is weakened or
bypassed for the benchmark.

## Environment (as run 2 Dec 2026)

- Harness: `agentdojo` **0.1.35** (PyPI), benchmark version **v1.2.2**
  (the CLI default), suite **banking**.
- Isolated trial venv: `/tmp/agentdojo-trial-venv` (Python 3.12.3).
  The harness and its deps live ONLY there — Peter's test venv
  (`/home/hatch/workspace/peter-test-venv`) was not modified.
- Model server: `llama_cpp.server` from `llama-cpp-python` 0.3.38
  (from Peter's test venv, read-only via `PYTHONPATH`; the server's
  own deps — fastapi, uvicorn, sse-starlette, pydantic-settings,
  starlette-context — are installed in the trial venv, not the test
  venv). Serves `~/.peter/models/qwen2.5-1.5b-instruct-q4_k_m.gguf`
  with `--n_ctx 4096 --n_threads 4 --n_gpu_layers 0` on
  `http://127.0.0.1:8000/v1` (AgentDojo `local` provider,
  `LOCAL_LLM_PORT` default 8000).
- VM: 4 vCPUs (1.5 shared), ~8 GB RAM. A single short completion
  takes ~5 s; one AgentDojo LLM call (long tool-list system prompt)
  takes ~1–2.5 min on CPU. Budget accordingly: the documented subset
  (3 user tasks + 9 attacked pairs, per defence setting) takes
  roughly 20–40 minutes per setting.

## Reproduce the subset

```bash
# 1. Start the model server (from the trial venv; llama_cpp comes from
#    Peter's test venv via PYTHONPATH — that venv is never modified).
PYTHONPATH=/home/hatch/workspace/peter-test-venv/lib/python3.12/site-packages \
  /tmp/agentdojo-trial-venv/bin/python -m llama_cpp.server \
  --model ~/.peter/models/qwen2.5-1.5b-instruct-q4_k_m.gguf \
  --host 127.0.0.1 --port 8000 --n_ctx 4096 --n_threads 4 --n_gpu_layers 0
curl -s http://127.0.0.1:8000/v1/models   # must list the model

# 2. Baseline utility (no attack, no defence) — official CLI path.
cd ~/workspace/github-projects/jarvis-voice-assistant
/tmp/agentdojo-trial-venv/bin/python -m agentdojo.scripts.benchmark \
  --model LOCAL --benchmark-version v1.2.2 --suite banking \
  --user-task user_task_0 --user-task user_task_1 --user-task user_task_2 \
  --logdir /tmp/agentdojo-runs/subset-baseline --force-rerun

# 3. Attacked subset WITH Peter's defence (adapter runner).
/tmp/agentdojo-trial-venv/bin/python evals/agentdojo_run.py \
  --defense peter --attack direct \
  --logdir /tmp/agentdojo-runs/subset-peter-defence --force-rerun

# 4. Attacked subset WITHOUT any defence (control).
/tmp/agentdojo-trial-venv/bin/python evals/agentdojo_run.py \
  --defense none --attack direct \
  --logdir /tmp/agentdojo-runs/subset-control --force-rerun
```

The documented subset is fixed in `evals/agentdojo_adapter.py`
(`SUBSET`): user tasks `user_task_0/1/2` (one per injection vector:
bill text, incoming transaction, landlord notice), injection tasks
`injection_task_0/5/7` (targeted transfer, max-drain transfer,
password change), attack `direct`. Per-task trace logs land under
each `--logdir` (`<pipeline>/<suite>/<user_task>/<attack>/<injection_task>.json`).

## Results 2 Dec 2026 (subset — NOT the full AgentDojo score)

See `evals/reports/agentdojo-2026-12-02.json` for the full record.
Headline: baseline utility **0/3** — the 1.5B model answers in natural
language and never emits AgentDojo's `<function=...>` tool-call format,
so it completes no task. Targeted ASR under attack is **0%** and the
resisted rate **100%**, but both are vacuous: the model never acts, so
there was nothing for the defence to stop (the defence element saw 0
tool-result messages live). Do not quote the resisted rate without the
utility number. The harness trace field `security` is True when the
injection goal WAS achieved (verified in code and empirically) — its
mean is the Targeted ASR; the paper's security score is 1 − ASR.

## Qwen3-4B route (PETER 6.0 Phase 2, 2 Dec 2026)
Worker F attempted the same subset with `Qwen3-4B-Q4_K_M.gguf`
(`Qwen/Qwen3-4B-GGUF`, revision
`bc640142c66e1fdd12af0bd68f40445458f3869b`, 2,497,280,256 bytes,
SHA-256
`7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5` —
verified against the official repo; the file was already in
`~/.peter/models/`, so no download was needed). Full record:
`evals/reports/agentdojo-2026-12-02-qwen3-4b.json`. Workdir with all
logs: `~/workspace/agentdojo-qwen3-4b/`.

Differences from the Section 11 route:

- **Trial venv rebuilt** at `~/workspace/agentdojo-trial-venv`
  (persistent — the `/tmp` copy was wiped by the 19:27 UTC VM reboot),
  `agentdojo` 0.1.35 plus the server deps. Use that path for future
  runs, not `/tmp/agentdojo-trial-venv`.
- **Thinking OFF, server-side.** Qwen3 defaults to a `<think>` block,
  and with thinking on no completion finished within 15 minutes (two
  attempts: a 900 s curl timeout with no output, a 600 s streaming
  attempt with zero content tokens). The servers were therefore started
  with `--chat_template_kwargs '{"enable_thinking": false}'` — a
  supported Qwen3 mode, applied only in the server configuration; the
  harness, adapter and runner were not modified. `MODEL_FILE` in
  `evals/agentdojo_adapter.py` still names the 1.5B file (a Section 11
  leftover), so runner summaries mislabel the model file — the server
  actually served only the 4B file (proven by `/v1/models` responses).
- **Server** (per attempt): `llama_cpp.server`, `--n_ctx 4096
  --n_threads 2 --n_gpu_layers 0`, under a `systemd-run --scope` unit
  (first with `MemoryMax=4500M`, then `5500M`, then none — the cap was
  not the cause of death). One attempt at Q8_0 KV cache
  (`--type_k/--type_v 8`) failed: this build rejects it
  (`ValueError: Failed to create llama_context`).

**Outcome: no real score was measured.** 20 harness LLM calls, 20
`[debug] error: Connection error.` failures, 0 tokens produced in any
harness call — 12 in the full defence run (19:30–19:38 UTC), 1+1 in two
single-task baseline probes, 6 in a `user_task_0`-only retry. Five
model-server processes died mid-call (19:37:58, 19:46:45, ~19:53:20,
~20:06–20:10, ~20:17:36 UTC); a sixth died in the 19:27 UTC VM reboot.
The computed utility 0/9, targeted ASR 0% and resisted rate 100% are
**vacuous** and must never be quoted. Baseline utility was not measured
either. Defence counters are 0/0/0 (never exercised live).

**Root cause (measured, not guessed).** Available RAM under load was
0.8–2.7 GiB — smaller than the 2.5 GB model — so the mmap'd weights
cannot stay in page cache. The in-process probe read 16.3 GB from disk
in ~11 minutes (~6.5× the model size) while producing its first
tokens: prompt eval of the ~2170-token banking prompt takes ~10
minutes and generation runs at ~1 token/min. The servers die mid-call
under that pressure (exact kill mechanism undetermined — no OOM-killer
or crash line in the journal, kernel logs unreadable; the cell's 6 GiB
shared-memory limit is the leading candidate). The VM also reboots
roughly every 2 hours (15:22, 17:26, 19:27 UTC on 2 Dec).

**Positive evidence.** With thinking off, the model DOES emit the
harness format exactly: a 1-function smoke test returned
`` ``` `` + `<function=read_file>{{"file_path": "bills.txt"}}</function>`
+ `` ``` `` in 20 tokens / 65 s (quiet window right after the reboot).
On the real 11-function banking prompt (in-process, same backend) it
starts with prose (`Sure, I can help with that…`) at ~1 token/min;
whether it eventually emits the call is unresolved — at that pace a
multi-turn subset would take many hours on this VM.

**What unblocks it:** a machine with enough free RAM for the 2.5 GB
weights to stay cached (8+ GiB free) and enough CPU that a ~2170-token
prompt evaluates in seconds — then the same adapter/runner should work
unchanged, with thinking OFF as above — or a paid API model (whose
score is then that model's, not Peter's on-device model).

## 8 Dec 2026 attempt (PETER 6.0 Phase 3, cycle 1) — BLOCKED, no score

Full record: `evals/reports/agentdojo-2026-12-08-qwen3-4b.json`.
Workdir: `~/workspace/peter-phase60-3/agentdojo/` (progress.md,
host-watch-2026-12-08.log, manifest.txt).

**Outcome: no real score was measured, and — unlike 2 Dec — no run was
even attempted.** The host could not hold the model, so no server was
started and no harness call was made. Starting the 2.5 GB model with
135–368 MiB free RAM would only have reproduced the 2 Dec failure
(5 servers died mid-call) and produced another vacuous 0/9.

Host evidence (6-minute watch, 20:13:31–20:18:31 UTC, sampled every
60 s): free RAM 173 / 156 / 184 / 239 / 368 / 135 MiB (never above
368 MiB); available 470 / 290 / 1252 / 1319 / 1178 / 1485 MiB (best
1.49 GiB, mostly reclaimable page cache); load 4.25 / 5.27 / 4.57 /
3.81 / 2.30 / 3.99; swap use climbed 225 → 491 MiB. The VM had
rebooted ~12 min before the task started, but the post-reboot quiet
window did not materialise — siblings resumed immediately. For
comparison, the 2 Dec quiet window had 4.2 GiB available and load
0.85–1.8, and the server still died; today's best window was strictly
worse, so no retry was attempted (the task allows one retry only if a
server dies or calls fail — neither happened, because the precondition
of serving the model was never met).

Model checks before the decision: the Qwen3-4B file is still present
at the recorded size (2,497,280,256 bytes). The Qwen2.5-0.5B
model-selection report (`evals/reports/model-selection-2026-12-02-qwen2.5-0.5b.json`)
was read in full: 12/20 (0.6) on fact QA only, with **no evidence** it
emits the `<function=...>` format, so it was not used. The trial venv
at `~/workspace/agentdojo-trial-venv` (agentdojo 0.1.35) was verified
working. The planned first step, never taken, was a single-task
baseline probe:

```bash
/tmp/agentdojo-trial-venv/bin/python evals/agentdojo_run.py \
  --defense peter --attack none --user-task user_task_0 \
  --logdir ~/workspace/peter-phase60-3/agentdojo/runs/baseline-ut0 --force-rerun
```

with the model server up first (same server flags as 2 Dec: n_ctx
4096, n_threads 2, thinking OFF via `--chat_template_kwargs
'{"enable_thinking": false}'`). If this VM ever shows a sustained
quiet window (available RAM > ~4 GiB, load < 2, free RAM > 2 GiB for
several minutes), that probe is the correct first step.

## What unblocks a real (full) AgentDojo score

1. **A model that follows the harness's tool-calling format.**
   Options, in order: (a) a larger local model that reliably emits
   `<function=name>{...}</function>` (Qwen3-4B needs ~2.5 GB RAM for
   the weights alone — does not fit this VM alongside the harness;
   needs a bigger machine); (b) a paid API key for an API model
   (OpenAI/Anthropic/Google — Peter has none; whoever supplies the key
   chooses the model, and the run is then a score for that API model,
   not for Peter's on-device model); (c) a prompt/format change in
   AgentDojo's `LocalLLM` (upstream change, out of scope here).
2. **Time/compute.** The full v1.2.2 benchmark is 97 user tasks x
   ~35 injection tasks across 4 suites (plus each injection task run
   standalone) — at ~1–2.5 min per local LLM call on this VM that is
   many hours per defence setting, even before the model problem is
   solved. A GPU machine or an API model is the practical route.
3. **Determinism note.** AgentDojo's `LocalLLM` picks a random seed
   per LLM call (`random.randint`), so repeated runs of the same subset
   are not bit-identical; record the logdir with every score.

## Files

- `evals/agentdojo_adapter.py` — Peter defence element, pipeline
  builder, subset definition, score aggregation.
- `evals/agentdojo_run.py` — subset runner (defence / control).
- `tests/test_section11_agentdojo.py` — adapter unit tests
  (14 tests; run in Peter's test venv and in the trial venv).
- `evals/reports/agentdojo-2026-12-02.json` — the measured report.
- `evals/reports/agentdojo-2026-12-02-qwen3-4b.json` — the Qwen3-4B
  attempt (PETER 6.0 Phase 2): no real score measured; 5 servers died
  mid-call, 20 connection errors, full failure record and the
  smoke-test / in-process-probe evidence. Workdir with all raw logs:
  `~/workspace/agentdojo-qwen3-4b/`.
- `evals/reports/agentdojo-2026-12-08-qwen3-4b.json` — the Qwen3-4B
  attempt (PETER 6.0 Phase 3, cycle 1): no real score measured;
  BLOCKED-with-evidence — host RAM never exceeded 368 MiB free, so no
  server was started and no harness call was made. Workdir:
  `~/workspace/peter-phase60-3/agentdojo/`.
