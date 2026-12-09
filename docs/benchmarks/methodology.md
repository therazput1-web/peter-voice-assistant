# Peter public benchmark — methodology

How the public benchmark is run, scored, and reported. The harness is
`evals/benchmarks/run_benchmark.py`; the fixed prompt set is
`evals/benchmarks/prompts.json`. This document is the contract: any
number published under the benchmark's name must have been produced by
following it.

## 1. What is measured

Four things, and only these four:

| Dimension | What it means |
|---|---|
| **Hinglish command accuracy** | Does Peter do what an English or Hinglish command asks, with the right value? |
| **Latency** | Per-command end-to-end time plus per-stage time (routing, LLM), against the budgets in `peter/latency.py` (`BUDGETS`). |
| **Battery consumption** | Battery percentage change across the run, where a sensor exists. |
| **Task success rate** | Share of prompts that pass (see §4). This is the headline number. |

Anything not in this table is not a benchmark result — it is an
observation, and must be labelled as one.

## 2. Prompt-set construction

- The set is fixed and versioned in `prompts.json` (205 prompts, v2
  since 1 Dec 2026, P1 — see the set-change record below). A run uses
  the set as-is. Prompts are never added, removed, or reworded to make
  a run look better.
- Categories: `time_date`, `arithmetic`, `convert`, `math`,
  `help_intro`, `greeting_fun`, `hinglish`, `llm_path`, `unknown`,
  plus the four P1 categories — `noisy_speech` (45), `mispronunciation`
  (45), `hinglish_slang` (45), `multi_step` (40).
- **Offline-safe by design.** Every prompt must be answerable without
  the network, the microphone, or a model — except the `llm_path`
  category, which deliberately exercises Peter's real answering paths
  (on-device LLM, and the web when routing sends a question there).
  No prompt has side effects: no timers, alarms, reminders, notes,
  messages, calls, purchases, or settings changes.
- **Noisy speech and mispronunciation are TEXT proxies, not audio.**
  The harness runs in text mode (no microphone, no audio path), so
  there is no real speech to be noisy or mispronounced. The
  `noisy_speech` prompts simulate what an ASR transcript of noisy
  speech looks like as text — filler words (`umm`, `uh`, `er`, `hmm`),
  false starts and repetitions (`what what is the time`, `time time
  batao`), dropped words (`what time`, `date today`), stutters
  (`wh-what is the time`), and fillers that break the arithmetic
  parser (`calculate 45 * 12 umm`). The `mispronunciation` prompts
  simulate it with phonetic misspellings (`wut is the tyme`,
  `calculet 45 * 12`, `squar root of 144`, `tym batao`). What these
  categories measure is **text robustness of the router and the
  skill parsers against ASR-shaped text**. They do NOT measure
  speech-recognition accuracy, word error rate, or robustness to real
  acoustic noise — those need a microphone and real audio, which this
  VM cannot provide (see §7). No number from these categories may
  ever be described as an audio or ASR measurement.
- **Multi-step prompts run through the agent loop.** A single
  `Assistant.handle` call routes to exactly one tool, so it cannot
  execute a compound command. Prompts flagged `agent_loop` (the
  whole `multi_step` category) run through `peter.agent.AgentLoop`
  instead: one planned step per `and`/`aur` clause, with the loop's
  own per-step verification. A multi-step prompt passes only when
  the loop finishes (`status == "done"`, every step executed and
  verified) AND the joined step replies satisfy the prompt's scoring
  mode (existing `contains` on stable substrings — see §3). The loop
  runs with `auto_confirm=False`, so a write/sensitive step stops at
  `awaiting_confirmation` and the prompt fails instead of executing
  without a user. All shipped multi-step prompts use read-only local
  tools only (time, date, greeting, help, introduce, joke, quote,
  convert), and they run inside the run's temporary profile/project
  directories, which are deleted afterwards — no real user state is
  ever changed. Two honest loop limitations are measured by design
  and kept in the set (see "Known failures stay in" below):
  the loop passes the *full* compound query to every step handler,
  so two *different* conversions in one command repeat the first
  conversion's value; and arithmetic, coin-flip, prime-check and
  square-root clauses cannot be placed by the loop's router (no such
  tool in the registry), so those runs end in `needs_clarification`.
- **Known failures stay in.** Three Hinglish prompts are known to fail
  on the current build and are kept in the set on purpose, so the
  benchmark measures the gap instead of hiding it:
  - `b24` — "aaj ki tareekh batao" (date) → answered with a
    "did you mean" suggestion instead of the date.
  - `b25` — "mujhe hasao" (tell me a joke) → "did you mean" suggestion
    instead of a joke.
  - `b26` — "paanch plus teen kitna hai" (Hindi-number arithmetic) →
    "did you mean" suggestion instead of the answer.
  A prompt leaves the set only when the underlying behaviour is fixed
  and the change is recorded — never because a run scored badly.
- **Update 1 Dec 2026 (v2 baseline,
  `benchmark-2026-12-01-065214.json`): `b24`, `b25` and `b26` all
  passed 3/3 on the local path — the gap recorded above is closed on
  this build. They stay in the set as regression guards. The one
  original-set prompt that fails in the v2 baseline is `b30`
  ("zzqx unknown gibberish"): the on-device LLM answers it
  confidently with the capitals of France and Japan (echoed from the
  two preceding prompts) instead of clarifying, so no fallback
  marker appears and the prompt fails.
- **Known failures stay in (P1 categories).** The new categories
  deliberately include prompts that fail on the current build, so the
  benchmark measures the gap instead of hiding it. Failure counts
  below are from the v2 baseline run (`benchmark-2026-12-01-065214.json`,
  1 Dec 2026, LLM enabled):
  - `noisy_speech` (4 failures: `ns26`–`ns29`): a filler word before
    or after an arithmetic expression breaks the calculator
    (`calculate 45 * 12 umm`, `umm calculate 45 * 12`,
    `calculate calculate 45 * 12`, `calculate 100 - 37 umm`).
    `ns31`/`ns32` (`umm what is 12 times 8`, `what is 12 times 8
    umm`) pass only through the on-device LLM — they fail local-only.
  - `mispronunciation` (28 failures: `mp01`, `mp06`–`mp09`, `mp14`,
    `mp15`, `mp18`, `mp20`–`mp27`, `mp30`–`mp32`, `mp35`–`mp40`,
    `mp42`–`mp44`): most misspellings fall back to a "did you mean"
    suggestion instead of the answer (`wut is the tyme`,
    `tell me the tym`, `tym batao`, `samae kya hai`,
    `calculet 45 * 12`, `convirt 5 kilometers to miles`,
    `squar root of 144`, `jok sunao`, `tum kon ho`, `namste`,
    `helo`, `gud morning`); a misspelled unit is read as a currency
    code (`convert 5 kilomters to myles` → "I do not know the rate
    for MYL"). `mp28`/`mp29` (`is 17 a prime numbr` / `is 17 a prim
    number`) and `mp33`/`mp34` (`paanch plus teen kitna he` /
    `panch plus teen kitna hai`) pass only through the on-device LLM
    — they fail local-only.
  - `hinglish_slang` (4 failures: `hs42`–`hs45`): `what can you do
    yaar` / `what can you do please` and `kya haal hai` /
    `kya haal hai bhai` do not route.
  - `multi_step` (4 failures: `ms37`–`ms40`): two different
    conversions in one command (`ms37`, `ms38`) — the second step
    repeats the first value (loop passes the full query to each
    handler); arithmetic and coin-flip clauses cannot be planned
    (`ms39`, `ms40` — `needs_clarification`).
- **Set changes (recorded).** 1 Dec 2026 (P1, tracker 29–30): the set
  grew from 30 to 205 prompts (v1 → v2) with four new categories
  (`noisy_speech` 45, `mispronunciation` 45, `hinglish_slang` 45,
  `multi_step` 40). The original 30 prompts (`b01`–`b30`) are
  unchanged in id, wording, mode, and expectations. `BENCHMARK_VERSION`
  in `run_benchmark.py` went from 1 to 2 at the same time, so a v1
  report (30 prompts) and a v2 report (205 prompts) are never
  compared as if they were the same set.
- **v2 baseline run.** 1 Dec 2026, `benchmark-2026-12-01-065214.json`
  (full run, LLM enabled, 3 runs/prompt, ~7.5 min): 205 attempted,
  0 skipped, 164 passed — task success 0.80. Per-category:
  `time_date` 3/3, `arithmetic` 4/4, `convert` 2/2, `math` 2/2,
  `help_intro` 2/2, `greeting_fun` 4/4, `hinglish` 9/9, `llm_path`
  3/3, `noisy_speech` 41/45, `mispronunciation` 17/45,
  `hinglish_slang` 41/45, `multi_step` 36/40, `unknown` 0/1.
  Latency (all attempts): median 1.6 ms, p95 6842.0 ms, max
  22390.7 ms; 16 prompts over the 2000 ms budget (the LLM-path
  ones). Battery: not measured (no sensor on this machine).
  By answering path: local 155/186, LLM 8/16, web 1/1, no reply 0/2
  (the two `needs_clarification` multi-step runs). The drop from the
  v1 24/24 headline is the new categories measuring real gaps, not a
  regression in the original 30 — 29 of the original 30 pass in this
  run (only `b30` fails, see above).
- **Set changes (recorded).** 1 Dec 2026 (Phase 8): `b14` ("hello")
  and `b23` ("namaste") gained `"good night"` in their `expected`
  lists. The prompts are `any_of` greetings; Peter's daypart greeting
  (`peter/strings.py: daypart`) is "Good night" for hours outside
  05:00–21:00, and the set only listed morning/afternoon/evening —
  so a correct night-time greeting failed. The first Phase 8 run
  (`benchmark-2026-11-30-231637.json`, 22/24) failed on exactly those
  two prompts with the reply "Good night, Alex. How can I help you?";
  the re-run after the fix scored 24/24. This is a fix to the set's
  expectation, not to Peter, and it is recorded here rather than
  hidden — the earlier report stays in the history untouched.
- **No real personal data.** The run uses the fictional sample user
  "Alex" (`benchmark_config.json`, `profile/fictional-profile.json`).
  Every
  value in those files is invented. No real name, college, hometown,
  contact, or account may ever appear in the prompt set, the profile,
  or a report. Replies are recorded in the report, so the profile
  must stay fictional.
- **LLM-fallback flag.** Prompts flagged `llm_fallback` in
  `prompts.json` (b25, b26, b27, b28, b29, b30) reach the on-device
  LLM instead of a local skill. They are part of the full set, but
  the harness can skip them with `--skip-llm-fallback` — see §5.

## 3. Scoring rules

Scoring is value-exact or rule-based. There is no fuzzy similarity,
no LLM judge, and no human re-scoring after the run.

| Mode | Rule (case-insensitive) |
|---|---|
| `contains` | **Every** string in `expected` must appear in the reply. |
| `any_of` | **At least one** string in `expected` must appear (used for greetings, whose daypart depends on the hour, and coin flips). |
| `time` | The reply must state the current clock time, within **±1 minute** (the clock may tick mid-command). |
| `date` | The reply must state today's date in `Monday, 30 November 2026` form. |
| `fallback` | The reply must contain a clarification/refusal marker (`gibberish`, `clarif`, `rephrase`, `don't recognize`, `did not understand`, `didn't understand`, `not sure`, `couldn't understand`). A confident invented answer fails. |
| `replied` | Any non-empty reply passes (used for jokes and random facts, whose text legitimately varies). |

Additional rules:

- **`absent` guard.** A prompt may list substrings that must *not*
  appear. A "did you mean …?" suggestion is a recovery, not a
  completed task: if it appears, the prompt fails even when the mode
  matches.
- **Majority of runs.** Each prompt runs 3 times (default). A prompt
  passes when it passes in a majority of runs (≥2 of 3). One lucky —
  or unlucky — LLM draw must not decide a prompt. Latency is reported
  as the median across runs.
- **Answering path.** Each reply is classified from its prefix:
  `local` (no prefix), `llm` (`From on-device AI:`), `web`
  (`From the web:`), `none` (no reply). The path is reported
  per-prompt and in aggregate; a factoid answered from the web is a
  pass on value, but it is a *web* pass, not a *local* pass, and must
  be described that way.
- **A crash is a failure**, not a skipped prompt. An exception while
  handling a prompt scores `passed: false` with the exception as the
  detail.
- **`agent_loop` gate (multi-step only).** A prompt flagged
  `agent_loop` passes only when the loop run finishes with
  `status == "done"` (every planned step executed and verified) AND
  the joined step replies satisfy the prompt's mode. A run that stops
  early — `needs_clarification`, `awaiting_confirmation`, `failed`,
  `budget_exceeded` — fails even if the replies produced so far
  happen to contain the expected values. The per-step outcome (tool,
  status, verified) is recorded on every attempt as `agent_steps`.
  Route/LLM stage times are not meaningful for loop runs (routing
  happens inside the loop, per clause) and are recorded as 0.0; the
  loop's own latency is the attempt's total latency.

## 4. Latency budgets

Budgets come from `peter/latency.py` (`BUDGETS`) — the harness does not
invent its own:

- `local_skill_ms` — 2000 ms: a local skill should answer within 2 s.
- `llm_first_sentence_ms` — 3000 ms: first spoken LLM sentence on the
  laptop. **Note:** this benchmark measures the *full* reply in text
  mode, not the first spoken sentence, so LLM-path prompts are
  reported against the 2000 ms local budget as "over budget" and their
  LLM-stage time is reported separately. The 3000 ms budget is a
  voice-mode target and is not claimed from text-mode runs.
- `route_ms` — 500 ms: finding the handler must never be the bottleneck.
- `tts_start_ms` — 1000 ms: reply ready → speaking starts. Not
  measurable in text mode; reported as not measured, never as zero.

A prompt is "over budget" when its median latency exceeds
`local_skill_ms`. Over-budget prompts are listed, not averaged away.

## 5. Runs and reporting

- **Runs:** 3 runs per prompt by default (`--runs` overrides). The
  canonical baseline is 3 runs.
- **Skipping LLM-fallback prompts.** `--skip-llm-fallback` runs only
  the prompts that stay on local skills. Skipped prompts are listed
  in the report under `skipped` with their ids — they count as "not
  measured", never as passes or failures, and the task success rate
  is computed over attempted prompts only. Use this flag for fast
  local-path runs (e.g. in CI, or on a loaded machine). The full
  205-prompt baseline must still be run on a quiet machine before any
  headline number is published.
- **Report:** one JSON file per run,
  `evals/benchmarks/reports/benchmark-YYYY-MM-DD-HHMMSS.json`.
  Reports are append-only history: never edit a report in place. A
  re-run writes a new file.
- **Every report records:** benchmark name and version, date, runs per
  prompt, the full environment block (Python version, platform, CPU
  count, LLM on/off, model name and size, network availability),
  the summary (task success rate, median/p95/max latency, over-budget
  count), per-category and per-path breakdowns, every prompt's
  attempts (latency, route/LLM stage times, pass/fail, detail, reply),
  and the failure list with replies.
- **Battery:** measured with `evals/battery.py` around the whole run.
  On a machine with no battery sensor (this VM, a desktop) the report
  says `available: false` — a missing sensor is not zero drain.
- **One run at a time (Phase 13).** Never run two benchmarks
  concurrently, and do not run a benchmark while the full test suite
  (or another heavy model-loading process) runs. On this VM (8 GB RAM,
  4 shared CPUs) concurrent heavy runs segfault: 3 of 4 full-benchmark
  invocations died with SIGSEGV (exit 139, no report) in Phase 12,
  and the pattern reproduced in Phase 13 — one of two concurrent
  runs died the same way, while the survivor took 534 s instead of
  337 s. The harness enforces the discipline two ways: (1) a lock file,
  `evals/benchmarks/reports/.benchmark.lock`, serialises CLI runs
  that share this checkout — a second invocation waits up to
  `--lock-timeout` seconds (default 1800) instead of running
  concurrently (the lock is released when its holder exits, including
  on a segfault, so a crashed run never leaves a stale lock); (2) a
  supervisor runs the benchmark in a worker child and retries it once
  (`--max-segfault-retries`, default 1) if the child dies with
  SIGSEGV, and the completed report records `segfault_retries` (0
  normally) plus a note when a retry happened. A retried run's numbers
  are from the completed run, not the crashed attempt. The lock does
  NOT serialise against the test suite or other processes — that part
  remains operator discipline, and the retry guard is the backstop.
- **Root cause identified (Phase 14).** The faulting library is
  llama.cpp (via `llama-cpp-python` 0.3.38) — not the embedding
  stack. With the fault handler on, three crashes in one
  concurrent-load repro all showed the same signature: two worker
  threads inside `llama_cpp/_internals.py:329 decode` (→ `eval` →
  `generate` → `peter/llm.py ask_stream`) at once, and the third
  died in `libllama.so (llama_sampler_sample)` → `libggml-base.so
  (ggml_abort)` while another thread was in `decode`. The mechanism:
  `LocalLLM` holds one shared `Llama` instance and `llama-cpp-python`
  holds no lock, so two threads calling `llama_decode` on the same
  context corrupt its KV-cache/batch state. The second thread comes
  from the harness itself: `run_prompt` abandons a worker thread
  when an attempt hits the 120 s timeout, and under load an LLM
  generation exceeds 120 s, so the abandoned thread keeps
  generating while the next LLM prompt starts a second call. (The
  Phase 12/13 reading — "crash just after Loading weights: 100%" —
  was wrong: that tqdm line is simply the last stdout before the
  prompt loop; the crash is in the LLM generation phase.) The fix
  is a per-instance `RLock` in `peter/llm.py` (`LocalLLM._lock`)
  serialising every call into the shared instance — verified by
  concurrent-call tests and by a two-thread real-model repro that
  segfaulted in 5 s without the lock and completed with it. The
  single-run discipline above stays as defence-in-depth (contention
  still slows runs ~58% and piles up timeouts), but it is no longer
  load-bearing for correctness.
- **Worker fast exit (Phase 14).** After a run, the worker process
  used to linger ~10 s on a quiet host and ~1–2 min under load
  after its report was written, before exiting: interpreter
  finalisation faults evicted torch CUDA shared-library pages
  (`libtorch_cuda.so`, `libtorch_cpu.so`, `libtorch_python.so`,
  `libtriton.so` …) back from disk (main thread only, D-state
  `folio_wait_bit_common`; not swap, not a thread join, not
  onnxruntime — it is never loaded — and explicit model release
  does not help, because the faulted pages are the libraries, not
  the model; the llama-cpp stack alone exits in ~8 s). The worker
  therefore flushes its streams and exits directly via `os._exit`
  once `main()` returns (`_exit_worker` in `run_benchmark.py`) —
  the report is already written, so nothing is lost. The
  supervisor exits normally. Evidence:
  `~/workspace/peter-phase60-14/shutdown-hang/progress.md`.

## 6. Environment disclosure

A number without its environment is not a result. Every report's
`environment` block states the Python version, platform, CPU count,
whether the on-device LLM was enabled and which model file (name and
size) was present, and whether the network was reachable at run time.
Any comparison between two runs must first check that these match;
if they do not, the difference is disclosed alongside the numbers.

## 7. What this VM can and cannot measure

Honest about the limits — the benchmark runs in text mode in this VM:

**Can be measured here:**

- Routing and local-skill correctness and latency (the whole prompt
  set except the voice stages).
- On-device LLM inference latency *on this VM's CPU* (shared, ~1.5
  cores). It is slower and noisier than on a laptop or phone; the
  numbers describe this VM, not the product on a user's device.
  **Measured 30 Nov 2026:** under heavy parallel load (three other
  Python processes sharing the VM's CPUs), a single LLM-fallback call
  took ~6 minutes (b25 run 1), and the next identical call was still
  running after 45 minutes, when the run was killed — the product's
  LLM path has no wall-clock timeout, so one slow call can stall a
  whole run. LLM-path latency on this VM is therefore reported only
  from runs on a quiet machine, and `--skip-llm-fallback` exists for
  runs that cannot wait. Adding a per-prompt timeout to the harness
  (and to the product's LLM path) is Phase 6 work, not a change to
  make inside a measurement. **Update 9 Dec 2026 (Phase 6): the
  harness timeout now exists** — `run_benchmark.py` has a
  thread-based per-attempt timeout (`--prompt-timeout` /
  `PETER_BENCHMARK_PROMPT_TIMEOUT_S`, default 120 s); a timed-out
  attempt is recorded with `detail == "timeout"` and `timed_out:
  true` and the run continues. The product's LLM path itself still
  has no wall-clock timeout — that remains future work.
- Task success for text commands, including Hinglish text commands.
- Battery-sensor presence (absent here → reported unavailable).

**Cannot be measured here — needs a real phone:**

- Microphone input, speech-recognition accuracy, and hotword
  detection (no mic in the VM).
- Text-to-speech latency and quality (no audio path in text mode).
- Real battery drain over a day of use (needs a phone battery sensor
  and a usage session, not a 5-minute VM run).
- On-device LLM speed on phone hardware (different CPU/GPU, thermal
  limits, background apps).
- Behaviour on mobile networks, offline mode on the move, and
  interruptions (calls, notifications).

Until those are measured on a real phone, no claim about voice
accuracy, TTS latency, or battery life may be published as a
benchmark result. The same applies to the `noisy_speech` and
`mispronunciation` categories: they measure robustness to ASR-shaped
*text*, not to real audio — speech-recognition accuracy on noisy or
mispronounced speech is still unmeasured until it is recorded
through a real microphone.

## 8. Honesty rules

- Never invent a number, a user, or feedback. A missing measurement
  is reported as "not measured", never filled in.
- Never publish a comparison number without a real measured run (see
  `comparison-protocol.md`).
- Never cherry-pick prompts, runs, or categories. The full failure
  list ships with every report.
- The benchmark measures the product as it is. A bad score is a
  finding, not a reason to change the scoring.
