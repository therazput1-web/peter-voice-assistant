# Comparing Peter with Google Assistant, Siri, and ChatGPT Voice

A fair, reproducible protocol for comparing Peter against other voice
assistants. **This document contains no comparison numbers.** It only
defines how a comparison must be run before any number may be
published. The harness (`evals/benchmarks/run_benchmark.py`) measures
Peter only; it never produces a comparison number.

## 1. The rule that governs everything

**No comparison number is published without a real measured run.**
No estimates, no vendor marketing numbers, no review-site figures, no
"expected" values, and no numbers copied from another benchmark. A
comparison that was not run is reported as "not measured" — never as
zero, never as parity, never as a guess.

## 2. Same prompts, same conditions

- **Identical prompts.** Every assistant gets the exact same prompt
  set (`evals/benchmarks/prompts.json`), in the same order, with the
  same wording. Prompts are not reworded per assistant ("Siri likes
  it phrased this way" is not a reason to change the prompt — the
  rewording itself would be the thing being measured).
- **Same scoring.** The same rules as `methodology.md` §3 apply to
  every assistant: value-exact `contains` / `any_of` / `time` /
  `date`, the same fallback markers, the same `absent` guard, the same
  majority-of-runs rule (3 runs per prompt, median latency).
- **Same conditions.** Runs for all assistants happen in the same
  session window, on the same network, in the same room (for voice),
  with the same fictional "Alex" profile data where the assistant
  allows a profile to be set. Anything that differs (device, network,
  account) is written into the environment block of the report.
- **Same input channel — and disclose which.** Voice assistants must
  be compared voice-to-voice or text-to-text, never mixed. The
  default is **voice**: a human operator reads each prompt aloud
  exactly as written, once per run, and records the assistant's first
  audible reply. If a text path is used instead (typing the prompt),
  the report must say so, because typing removes speech-recognition
  errors from the measurement.

## 3. What can be measured

| Dimension | How |
|---|---|
| Task accuracy | Same prompts, same value-exact scoring. A reply that contains the expected value passes; anything else fails. |
| End-to-end latency | Time from the end of the spoken prompt (or from pressing send, for text) to the first audible/visible reply. Median across runs. |
| Task success rate | Share of prompts passed, per assistant and per category — the headline comparison. |
| Graceful failure | The `unknown` prompt: does the assistant clarify/refuse, or hallucinate a confident answer? Scored with the same fallback markers. |
| Hinglish handling | The `hinglish` category, scored identically. No transliteration help, no rephrasing. |

## 4. What cannot be measured (and must not be claimed)

- **Internals.** Model size, routing, on-device vs cloud split,
  training data, and ranking logic are not visible from outside.
  Never infer them from a reply, and never report them as findings.
- **Per-assistant battery attribution.** On a phone, battery drain
  cannot be attributed to one assistant without instrumentation
  neither the OS nor the assistant exposes. Report whole-device drain
  for a session, or report nothing.
- **Speech-recognition accuracy separately from understanding.** From
  the outside, a wrong answer after a spoken prompt could be a
  mishearing or a misunderstanding; the two cannot be separated
  without transcripts the assistants do not provide. Report the
  combined result only.
- **Privacy and data handling.** What an assistant sends to a server
  cannot be established by asking it questions. Any privacy claim
  needs a separate, network-level investigation — it is out of scope
  for this protocol.
- **Cost, availability, and account requirements** beyond what the
  run itself demonstrates (e.g. "needs a paid plan for voice mode"
  is a finding only if the run actually hit the paywall).

## 5. Devices and accounts required (blocked on the user)

A comparison run needs all of the following, none of which this VM
has. Until the user provides them, no comparison can be run:

- An **Android phone** with Google Assistant, signed in to a Google
  account.
- An **iPhone** with Siri, signed in to an Apple account.
- The **ChatGPT app** (voice mode) on a phone, signed in to an
  OpenAI account — noting whether voice mode required a paid plan at
  the time of the run.
- A **human operator** to speak the prompts and record replies (the
  assistants above cannot be driven from this VM).
- Peter running on a **real phone** (not the VM text-mode harness),
  so the comparison is voice-to-voice on comparable hardware.

The comparison also needs the user's explicit go-ahead: it uses their
devices and their accounts, and the operator's voice is recorded in
the session notes.

## 6. Procedure for one comparison run

1. Confirm all devices, accounts, and the operator are ready; record
   device models, app versions, network type, and time in the run
   sheet.
2. Run Peter's benchmark first (same prompt set, same order) on the
   phone, voice mode, 3 runs per prompt.
3. Run each other assistant the same way, in the same session window.
4. For every prompt and every assistant, record: the reply verbatim
   (or "no reply"), the latency, and the pass/fail under the shared
   scoring rules.
5. Write one report per assistant plus one comparison table. The table
   shows only measured numbers; any cell without a measurement says
   "not measured".
6. Publish the raw replies alongside the table, so any reader can
   re-score the run.

## 7. What "fair" does not mean

- It does not mean giving every assistant its favourite phrasing.
- It does not mean dropping prompts one assistant fails. A prompt
  leaves the set only under the same rule as `methodology.md` §2
  (the underlying behaviour changed), and then it leaves for *all*
  assistants.
- It does not mean averaging away a bad category. Per-category
  results are published with the headline number.
- It does not mean claiming superiority from one run. A difference
  counts only if it survives the 3-run majority rule and is visible
  in the raw replies.

## 8. Status (Phase 8, 1 Dec 2026) — blocked on measurement

The protocol above is complete and Peter's own numbers exist
(Peter-only benchmark 24/24 = 1.0 on the local-skill set with
`--skip-llm-fallback`, 1 Dec 2026 — see
`evals/reports/benchmark-phase8-2026-11-30.json`; quality report
`evals/reports/quality-2026-11-30.json`). **No comparison run has
been done, and no comparison number exists.** The comparison is
blocked on measurement, not on the protocol: it needs the devices,
accounts, and human operator listed in §5, none of which this VM
has, plus the user's explicit go-ahead. This item (tracker 1F.2 /
XQ.6) is therefore **not done** — it is recorded as
blocked-on-measurement, and it stays that way until a real run
produces a real table. Any claim of superiority over Google
Assistant, Siri, or ChatGPT Voice before that run would violate
§1 and must not be published.
