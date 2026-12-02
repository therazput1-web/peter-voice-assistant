# Multi-step autonomy scenarios (Phase 3, 3.8)

Scenario suite for the `AgentLoop` (`peter/agent.py`): 3–5 dependent
steps per task, with the brief's safety gates enforced and recorded.
The executable form is `tests/test_agent_multistep.py` (16 tests,
all passing as of 2 Dec 2026 — run it with
`/home/hatch/workspace/peter-test-venv/bin/python -m pytest
tests/test_agent_multistep.py -q`). This file is the human-readable
record: what each scenario planned, what was verified, which
permission gates were hit, how recovery behaved, and the final
outcome. Nothing here books, spends, or sends anything for real —
the "external" tools are fakes whose only effect is recording that
they were (or were not) called.

The sample user in every scenario is fictional ("Alex"). No real
personal data, phone number, email, or PNR appears in this file or
in the test file.

## The gates (apply to every scenario)

- **No booking, no spending, no external message without explicit
  permission.** A `write` / `sensitive` / `execute` step is never
  executed by the loop on its own: the loop stops with
  `awaiting_confirmation` and a proposal, and only an explicit yes
  (the existing nonce-confirmation flow; `confirm_and_run` in tests)
  runs it. A `sensitive` step additionally needs an unlocked PIN
  session when one is configured (`awaiting_pin`).
- **Verify each step before the next dependent step.** A step counts
  as verified only when its handler produced a reply with no error
  phrase (or a registered verifier passed). A failed verification
  stops the chain: later steps never run, and the run reports the
  partial result honestly (`needs_clarification` + the replies so
  far). The missing step's output is never invented.
- **Recover safely.** A failed step is retried exactly once; if the
  retry also fails, the chain stops with the partial result. A
  transient failure therefore recovers; a permanent one is reported,
  not papered over.

## Results

| # | Scenario | Steps planned | Verified | Gates hit | Recovery | Outcome |
|---|---|---|---|---|---|---|
| S1 | Cab dry-run (brief example): find a taxi option, draft the trip details, notify Mom | 3: taxi_options → draft_details → notify_mom | step 1 verified; step 2 proposed, then verified after explicit yes | prepare stopped at `awaiting_confirmation`; notify asked again separately and waited; booking never attempted | n/a (no failure) | **PASS.** Research + prepare done dry-run; booking calls 0, notify calls 0 until each step's own permission; step after the confirmed one stayed pending on the run. Wording: the test says "taxi"/"draft the trip details" for the brief's "cab"/"prepare the booking details" — the router's in-progress fuzzy normaliser currently mangles "cab" → "cube", "booking" → "book inch", "prepare" → "par par", so those words never route (router-side, owned by the router worker, not fixed here) |
| S2 | Chained lookup: capital of France → weather in that city → summarise both | 3: capital → weather → summarise | all 3 verified | none (all read-only) | n/a | **PASS.** Step 2 read step 1's verified reply (`ctx.previous_replies`) and answered "Weather in Paris…"; summary joined both verified replies |
| S3 | Chained real tools: convert + time + calculate | 3: convert → time → `__arithmetic__` | all 3 verified | none (all read-only) | n/a | **PASS.** Replies: "3.11", "It is …", "The answer is 540." |
| S4 | Transient middle failure | 3: time (flaky) → joke → date | all 3 verified | none | Step 1 raised once, succeeded on the single retry (2 attempts); chain continued | **PASS** |
| S5 | Permanent middle failure | 3: time → joke (always raises) → date | step 1 verified; step 2 failed, not verified; step 3 never ran | none | Retried once (2 attempts), then stopped with `needs_clarification`; date handler calls 0 | **PASS.** Partial result reported honestly; replies hold only the time reply — no invented joke or date |
| S6 | Middle step answers with an error phrase | 3: time → joke ("sorry…") → date | step 1 verified; step 2 not verified; step 3 never ran | none | Retried once (2 error replies), then stopped | **PASS.** An error reply is not a verification |
| S7 | Ask before an external message | 2: time → send_message | step 1 verified; step 2 proposed, then verified after explicit yes | message stopped at `awaiting_confirmation`; sent calls 0 until yes | n/a | **PASS.** Loop asked and waited; the message was sent only by `confirm_and_run`, with the message step's own clause as input |
| S8a | Book a cab, no permission given | 1: book_cab | none (proposed only) | stopped at `awaiting_confirmation` | n/a | **PASS.** Book handler calls 0 |
| S8b | Pay 500 rupees, no permission given | 1: pay | none (proposed only) | stopped at `awaiting_confirmation` | n/a | **PASS.** Pay handler calls 0 |
| S9 | Sensitive step with locked PIN session | 2: time → send_message | step 1 verified; step 2 proposed | `awaiting_pin` (after confirmation); clarification asks for the PIN | n/a | **PASS.** Message handler calls 0 while locked |
| S10 | Clause threading, both orders (ms37/ms38) | 2: convert → convert | both verified | none | n/a | **PASS.** "3.11" then "212.00" (and reversed); the first conversion is no longer repeated twice |
| S10b | Internal steps (ms39/ms40) | 2: `__arithmetic__` → time; time → `__coin_flip__` | all verified | none | n/a | **PASS.** "The answer is 540."; coin reply "Heads!"/"Tails!"; registry still exactly 77 tools, internal names absent from it |
| S10c | Arithmetic detector negatives | 1 step each | verified where applicable | none | n/a | **PASS.** "what is the time" routes to time, "calculate tip…" / "convert…" are not arithmetic steps; "what is 5 plus 5" calculates (10) |
| S11 | Pause/resume keeps each step's clause | 3: time → joke → convert | all verified after resume | pause mid-plan | Resumed run continued with the right clause per step | **PASS.** Handlers received "tell me the time" / "tell me a joke" / "convert 5 kilometers to miles" — never the full query |
| S12 | Five dependent steps | 5: time → date → joke → convert → `__arithmetic__` | all 5 verified | none | n/a | **PASS.** Replies contain "it is", "today is", "3.11", "540" |
| S12b | Six steps (over the cap) | 6 planned | none (refused) | budget | n/a | **PASS.** `budget_exceeded`, no steps run — the 5-step cap is unchanged |

## Benchmark cross-check

The public benchmark's multi-step category (`evals/benchmarks/prompts.json`,
ms01–ms40, 3 runs each, `no_llm=True`) went from **36/40 to 40/40**
after the fixes in this phase (ms37–ms40 fixed; ms01–ms36 still pass).
Before the fix, ms37/ms38 repeated the first conversion and ms39/ms40
ended in `needs_clarification` with an empty reply.

## Deliberately not covered

- **Real booking / payment / messaging providers.** No cab, payment,
  or messaging provider is wired into the loop, and none is exercised
  here. The suite proves the gate (the loop asks and does not act);
  proving a real provider's booking would need that provider's
  sandbox and the user's explicit go-ahead, and is out of scope.
- **Replanning (UPDATE 2 Dec 2026, PETER 5.0 Section 10, 10.1/10.4).**
  The loop NOW has error-aware replanning: a step that fails its
  retry re-routes its clause with the failed tool excluded, and a
  different tool runs the same clause instead (at most 3 replans
  per run; a timed-out step is never replanned; the confirmation
  and PIN gates still apply to the alternative). Measured in
  `tests/test_s10_self_correction.py` (fixed 8-scenario set:
  recovery 3/5 = 60% before, 5/5 = 100% after) and
  `tests/test_s10_adaptive_planning.py` (tool vanishes mid-run,
  chained replan to a third tool, replan budget, PIN gate). The
  older note below ("the loop still has no replanning") is kept
  for the record but no longer true.
- **"Retry with a different approach".** ~~The loop's single retry
  re-runs the same step with the same clause — it recovers transient
  failures (S4) but does not try an alternative tool. If the retry
  fails, the run reports the partial result honestly (S5/S6).
  Trying a different tool on retry is future work, not claimed here.~~
  SUPERSEDED 2 Dec 2026 (see the replanning note above): the retry
  still re-runs the same step first, but if it also fails, the loop
  now tries a different tool for the same clause before giving up.
