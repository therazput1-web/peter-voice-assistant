# Multi-step autonomy (Phase 3, 3.8)

How the `AgentLoop` (`peter/agent.py`) runs 3–5 dependent steps, what
was fixed in this phase, and where the honest limits are. The
scenario suite is `evals/multi_step_scenarios.md` (executable form:
`tests/test_agent_multistep.py`, 16 tests).

## The two defects that were fixed

### 1. The full compound query went to every step handler (ms37/ms38)

**Before.** `plan()` returned steps as `(tool, confidence)` pairs and
`_execute_plan()` called `_run_step(tool, query)` with the *whole*
query every time. A handler that parses its input — `convert` finds
the first unit pattern — therefore answered the first clause twice:

- "convert 5 kilometers to miles and convert 100 celsius to
  fahrenheit" → "5 kilometers is 3.11 miles." twice; "212" never
  appeared. Both ms37 and ms38 failed the benchmark's `contains`
  check.

**After.** Each step receives its *own clause's* text. `plan()` still
returns `(tool, confidence)` pairs (so `AgentRun.pending` keeps its
existing 2-tuple shape and `tests/test_p3_agent.py` is untouched),
and `_execute_plan()` derives the clause list from the query
(`_clauses_for()`: split the normalised query, use it only when the
clause count matches the planned step count, indexed by step number
— offset by the steps already finished, so a resumed run keeps the
right clause per step). A proposal carries its own clause, so
`confirm_and_run()` re-runs exactly that clause, never the full
query. A single-step plan always gets the raw query: normalisation
rewrites the pronouns a reference step's handler needs ("usko call
karo" normalises to just "call"), so threading a normalised clause
into a one-step plan would break it.

### 2. Arithmetic and coin-flip clauses could not be planned (ms39/ms40)

**Before.** "calculate 45 * 12" and "flip a coin" match no tool in
the 77-tool registry, so `plan()` returned no steps and the loop
ended in `needs_clarification` with an empty reply.

**After.** They plan as **internal steps** — `__arithmetic__` and
`__coin_flip__` — deterministic, stdlib-only executors defined in
`peter/agent.py`:

- Arithmetic reuses `peter.core.safe_calculate` (digits/operators
  only, so no code can sneak in through the expression). The
  detector (`_extract_arithmetic_expression`) accepts a clause only
  when it contains a digit and an operator and `safe_calculate`
  accepts it, so "what is the time", "calculate tip …",
  "calculate emi …" and "convert …" are *not* hijacked (verified by
  test S10c). Spoken operators work ("what is 5 plus 5" → 10).
- The coin flip is `random.choice(["heads", "tails"])` with the same
  reply words ("Heads!"/"Tails!") as the legacy coin skill.

The internal steps are **not registry tools**: no new module, no new
`register` call, they never appear in `AgentLoop.tools` or in any
agent's tool subset, and the registry stays exactly 77 tools
(verified in test S10b). They are checked *before* the router in
`plan()`, so "what is 5 plus 5" calculates instead of going to wiki.

## Safety gates (verified, not assumed)

The loop reuses the existing gates — nothing new was invented:

- **Confirmation (A2.4 / nonce flow).** A `write` / `sensitive` /
  `execute` step stops with `awaiting_confirmation` and a proposal;
  only an explicit yes (`confirm_and_run`, in real use after the
  user's "yes `<nonce>`") runs it. Scenarios S1, S7, S8a, S8b assert
  the handler was never called before that yes — booking, spending,
  and external messages are all gated the same way.
- **PIN (P2 item 43).** A `sensitive` step additionally needs an
  unlocked PIN session at execution time, *after* confirmation.
  Scenario S9 asserts a locked session stops the run with
  `awaiting_pin` and the handler never runs.
- **Steps after a proposal are preserved.** Stopping at
  `awaiting_confirmation` / `awaiting_pin` used to silently drop the
  rest of the plan (`run.pending` was only set on cancel/pause).
  Both branches now record the remaining steps on the run, like
  cancel/pause do (scenario S1 asserts the notify step stays
  pending after the prepare step is confirmed). The caller continues
  them after the user confirms.
- **`confirm_and_run` resolves the planned tool.** It used to look
  the proposed tool up only in the global registry, so a loop built
  with substitute or subset tools confirmed the wrong tool (or
  failed as "no longer exists"). It now checks the loop's own tool
  list first, then the internal steps, then the registry.

## Verify-before-proceeding and chaining

- Every step is verified before the next dependent step runs
  (non-empty reply, no error phrase, or a registered verifier). A
  failed verification stops the chain: later steps never run, the
  run reports the partial result honestly, and the missing step's
  output is never invented (scenarios S5, S6).
- A failed step is retried exactly once, with the same clause — it
  recovers transient failures (S4) but does not try an alternative
  tool. If the retry fails, the run stops (S5/S6).
- **Chained steps.** A handler receives the verified replies of the
  earlier steps on its capturing context (`ctx.previous_replies`),
  so a later step can look up Y from the result of step X
  (scenario S2: the weather step reads "Paris" from the capital
  step's verified reply). Only verified replies are exposed, and
  only to later steps in the same run — a failed step stops the
  chain before anything downstream can build on it.

## Limits (honest)

- **No replanning.** A plan is fixed at plan time. A step whose tool
  is only known after an earlier result must be driven by the caller
  (or by a handler reading `ctx.previous_replies`). The 5-step cap
  (`MAX_STEPS`) is unchanged; a 6-step request is still refused
  with `budget_exceeded` (S12b).
- **No real providers.** No cab, payment, or messaging provider is
  wired in. The suite proves the gate (the loop asks and does not
  act); a real provider booking would need that provider's sandbox.
- **Coin flip is random, not deterministic.** The benchmark only
  checks the time clause for ms40; the coin step itself is asserted
  as "Heads!"/"Tails!" (membership, not a fixed side).
- **Single retry, same approach.** See "Recover safely" above.

## How to verify

```sh
/home/hatch/workspace/peter-test-venv/bin/python -m pytest \
  tests/test_agent_multistep.py tests/test_agent.py \
  tests/test_p3_agent.py tests/test_agents.py -q
# 56 passed

/home/hatch/workspace/peter-test-venv/bin/python -m pytest \
  tests/test_benchmark.py tests/test_benchmark_p1.py -q
# benchmark harness + live-loop tests pass (ms39 now passes)

/home/hatch/workspace/peter-test-venv/bin/python - <<'EOF'
from evals.benchmarks.run_benchmark import load_prompts, run
prompts = [p for p in load_prompts()
           if p["category"] == "multi_step"]
report = run(prompts, runs=3, no_llm=True)
# multi_step: 40/40 (was 36/40 before this phase)
EOF
```
