# Hugging Face publication — dataset + demo space specification

**Status: SPEC READY — PUBLICATION BLOCKED.** Nothing here has been
created, uploaded, or announced. Publication needs the user's Hugging
Face account and his explicit consent naming this publication step.
Do **not** create a Hugging Face account, token, dataset, or Space on
his behalf, and do not upload anything. This document is the plan the
user approves — or changes — before anyone touches huggingface.co.

**Version:** PETER 5.0.0 · **Date:** 2 December 2026
**Roadmap items:** 4.5 (Hugging Face publication — BLOCKED) and 5.13
(Hugging Face demo space — BLOCKED)

## 1. What would be published

Two separate public artefacts, both under the user's Hugging Face
account once he provides it:

1. **A dataset** — the open benchmark package
   (`docs/open-benchmark-package.md` is the inventory; this document is
   the HF-specific packaging of it).
2. **A Space** — a demo of the benchmark/assistant in text mode
   (§4). The Space is a demo, not a hosted Peter.

Proposed names (suggestions only — the user picks the final names, and
no name is reserved until he creates it):

- Dataset: `peter-public-benchmark` (proposed)
- Space: `peter-benchmark-demo` (proposed)

## 2. Dataset package specification

### 2.1 Files in the dataset (and only these)

| File in the dataset | Source in the repo | Notes |
|---|---|---|
| `prompts-train.json` (proposed name; the tuning set) | `evals/benchmarks/prompts.json` minus the 176 held-out ids = **853 prompts** | Published **with** expected values — scoring requires them. These are the tuning prompts; publishing their answers is the point of an open benchmark. |
| `prompts-heldout-prompts-only.json` (proposed; prompts only, **no expected values**) | `evals/benchmarks/held_out.json`, `prompts` list with the `expected` field stripped | Lets others run the same held-out prompts — but nobody can score them against published answers, and nobody can tune against answers they cannot see. **Preferred alternative: withhold the held-out prompts entirely until the final evaluation is run and reported; publish them prompt-only only if the user explicitly approves that.** |
| `run_benchmark.py` | `evals/benchmarks/run_benchmark.py` | The scoring runner, unchanged. |
| `methodology.md` | `docs/benchmarks/methodology.md` | The scoring contract. |
| `benchmark-expansion.md` | `docs/benchmark-expansion.md` | How the set was built and verified. |
| `README.md` (dataset card) | Written at publication time from `docs/open-benchmark-package.md` | Must state, in the first paragraph: text-prompts-only, text-mode results, no audio, held-out answers sealed (§2.3), Peter-only, no comparison numbers. |
| `results-summary.md` | Written from `docs/open-benchmark-package.md` §2 | Summary figures only: original 205/205, tuning 694/853, held-out not run. No raw per-prompt report files. |

### 2.2 Files that must NOT be in the dataset

- `evals/benchmarks/held_out.json` **as-is** — it contains the held-out
  expected values (the validation answers). Publishing them would
  destroy the held-out set: anyone could tune against the answers.
  The sealed copy stays in the repo only, and its expected values
  never appear in any public file.
- `evals/benchmarks/reports/*.json` — raw per-prompt reports. They
  contain full replies (including on-device LLM replies that echo
  prompt content) and are not needed to reproduce a run; the runner
  regenerates them. Summary figures only.
- `evals/benchmarks/prompts.json` **as-is** — it mixes the 853 tuning
  prompts with the 176 held-out prompts. Publishing the mixed file
  would leak which prompts are held out together with their answers.
  Publish the split files (§2.1) instead.
- Any audio: `evals/voice/audio/` (130 synthesised WAVs) is **not**
  part of the dataset. It is TTS-synthesised fixture audio, not human
  speech, and publishing it as benchmark audio would be a false claim.
  Real human audio needs speaker permissions first
  (`docs/open-benchmark-package.md` §5).

### 2.3 Licensing

- **Code** (runner): MIT, as in the repo `LICENSE`.
- **Dataset** (prompts, methodology, docs): MIT as well, unless the
  user picks a data-specific licence at publication time (e.g. CC-BY-4.0).
  The choice is his; the dataset card must name the licence actually
  applied, and the repo `LICENSE` must not be contradicted.
- **Copyright-holder name — confirmed by the user on 2 Dec 2026: Golu Kumar.**
  The repo `LICENSE` now reads "Copyright (c) 2026 Golu Kumar". "Alex Sharma"
  was the fictional benchmark persona, not a real copyright holder, and is no
  longer named in the licence.

### 2.4 Privacy safeguards (checks before upload)

Every check below must pass before anything is uploaded; a single
failure stops the publication:

1. **No real personal data.** The prompt set uses the fictional "Alex"
   profile only. Re-run the existing guard before packaging:
   `pytest tests/test_benchmark_prompts.py` — it enforces no "Golu",
   no 10+ digit runs, no `@` in any prompt text. Also grep the packaged
   files for real names, phone numbers, emails, and addresses by hand;
   the test is a floor, not a substitute for reading.
2. **No validation answers in any public file.** Grep the packaged
   files for held-out ids and their expected values; the only held-out
   artefact allowed in public is the prompt-only file (§2.1), and
   only if the user approved it. Held-out expected values appear
   nowhere public.
3. **No credentials, keys, or tokens** in any packaged file (the
   benchmark config contains none; verify anyway).
4. **No audio** (§2.2).
5. **No comparison numbers.** The dataset card and Space must not
   contain any Google Assistant / Siri / ChatGPT Voice figure — none
   exists (`docs/benchmarks/comparison-protocol.md` §8).
6. **Scope labels on every surface.** "Text prompts, text-mode
   results, VM-measured, Peter-only" must appear on the dataset card
   and in the Space — not buried in a footnote.

## 3. Publication steps (for the user to approve, then run)

1. User creates (or names) the Hugging Face account and confirms the
   copyright-holder name and the dataset licence (§2.3).
2. User approves the held-out decision: withhold entirely (recommended)
   or publish prompt-only.
3. Maintainer builds the package from §2.1, runs the §2.4 checks, and
   shows the user the exact file list before upload.
4. Upload is done from the user's account (or with a token the user
   provides for this upload only — the token is never stored in the
   repo, never pasted into chat, and revoked after use if it was
   single-purpose).
5. After upload, verify the dataset page renders, the files download,
   and the runner reproduces the headline numbers from the published
   files alone. Record the dataset URL in `docs/open-benchmark-package.md`.

## 4. Demo Space specification (item 5.13)

### 4.1 What the Space would run

A **text-mode** interactive demo, and nothing more:

- A text box: the visitor types a prompt (English / Hinglish /
  Bhojpuri, as in the benchmark).
- Peter answers in text mode against the fictional "Alex" profile,
  using the same local-skill + on-device-LLM paths the benchmark
  measures. The reply, the answering path (local / LLM / web), and the
  latency are shown.
- A second tab: an explorer for the published benchmark results —
  per-category pass rates from the summary (not raw reports), with the
  scope labels from §2.4.6.
- A "run the benchmark" button is **out of scope for v1**: a full
  1,029-prompt run takes minutes on a VM and far longer on a free
  Space CPU; it would time out and mislead. If a later version adds
  it, it must run the published runner end-to-end and show progress,
  not a fake instant result.

### 4.2 What model it would use

- The on-device model from the benchmark: Qwen2.5-1.5B Q4_K_M GGUF
  (1,065.6 MB). **Feasibility is unproven and must be checked before
  promising the Space:** a free Hugging Face CPU Space is far slower
  than the VM the latency numbers were measured on (inference median
  2,900.4 ms on the VM — see `docs/performance-latency.md`), and the
  model file plus dependencies may exceed free-tier limits. The build
  must be tested on the actual Space hardware and its measured latency
  published on the Space page; if it is unusably slow, the honest
  fallback is a **local-skills-only demo** (no LLM path) with the
  limitation stated on the page, or a static results explorer with no
  live model. Do not claim a live LLM demo that does not run.
- No Gemini, no paid API, no user account is involved in the Space.

### 4.3 What the Space must NOT do

- **No voice, no microphone, no audio upload.** The demo is text-only.
  It must not record, store, or transmit any visitor audio, and must
  not present text-mode replies as voice results.
- **No personal data collection.** Visitor inputs are not stored, not
  logged with identifiers, and not used for tuning. No sign-in, no
  cookies for tracking, no analytics that identify visitors.
- **No actions.** No timers, alarms, reminders, notes, messages,
  calls, purchases, settings changes, or file access. The Space runs
  the benchmark's read-only local tools only — the same rule as the
  multi-step benchmark prompts. Any prompt that would trigger an
  action is refused with a plain explanation.
- **No PIN-gated or sensitive features.** Nothing in the Space touches
  encrypted memory, the device key, contacts, Gmail, or any account.
- **No comparison numbers, no superiority claims.** The Space shows
  Peter-only results, with the same scope labels as the dataset.
- **No fake liveness.** If the model is not loaded, the Space says so
  instead of serving canned replies as if they were live.
- **No secrets.** No API key, token, or credential in the Space code,
  config, or logs.

### 4.4 Space build notes (for whoever builds it)

- Stack: Gradio (Python) on a Hugging Face Space, code from the repo's
  benchmark/assistant paths only — no new assistant behaviour, no new
  tools. The Space is a thin UI over existing code.
- The Space repository must be public and must link back to
  `https://github.com/therazput1-web/peter-voice-assistant.git` and to
  the dataset page.
- Test before announcing: type 10 prompts across categories (time,
  arithmetic, Hinglish, Bhojpuri, unknown), confirm replies, paths,
  and latencies display correctly, and confirm nothing is stored.

## 5. Status verdict

**4.5 — BLOCKED. 5.13 — BLOCKED.** The dataset package spec and the
demo-space spec are ready, with the privacy safeguards and the
held-out sealing rule written down. Both items need the user's Hugging
Face account and his explicit consent naming the publication step.
No account, token, dataset, Space, or upload has been created.
