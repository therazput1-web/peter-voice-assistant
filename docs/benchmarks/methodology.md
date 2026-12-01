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

- The set is fixed and versioned in `prompts.json` (30 prompts, v1).
  A run uses the set as-is. Prompts are never added, removed, or
  reworded to make a run look better.
- Categories: `time_date`, `arithmetic`, `convert`, `math`,
  `help_intro`, `greeting_fun`, `hinglish`, `llm_path`, `unknown`.
- **Offline-safe by design.** Every prompt must be answerable without
  the network, the microphone, or a model — except the `llm_path`
  category, which deliberately exercises Peter's real answering paths
  (on-device LLM, and the web when routing sends a question there).
  No prompt has side effects: no timers, alarms, reminders, notes,
  messages, calls, purchases, or settings changes.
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
  30-prompt baseline must still be run on a quiet machine before any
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
  make inside a measurement.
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
benchmark result.

## 8. Honesty rules

- Never invent a number, a user, or feedback. A missing measurement
  is reported as "not measured", never filled in.
- Never publish a comparison number without a real measured run (see
  `comparison-protocol.md`).
- Never cherry-pick prompts, runs, or categories. The full failure
  list ships with every report.
- The benchmark measures the product as it is. A bad score is a
  finding, not a reason to change the scoring.
