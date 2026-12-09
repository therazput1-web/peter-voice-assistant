# Model selection (PETER 5.0, Phase 3, task 3.7)

How Peter picks which on-device model answers, which models exist,
what was actually measured (and what was not), and what fits on the
phone. The code is `peter/model_selector.py`
(`MODEL_CATALOGUE`, `detect_hardware`, `select_hardware_aware`,
`record_selection_decision`); the user-facing phrases live in the
`model_selector` tool (`peter/tools/model_selector.py`:
"list models", "best model", "select model ...").

## Rules

Selection is **local-only by construction**: `select_hardware_aware`
can only return a downloaded `.gguf` model. It can never return a
cloud provider, and it never raises for a hardware or model reason —
with no downloaded model it returns `model: None` with the reason.
Cloud routing is a separate decision (`route_for_task`, behind the
Phase 2 opt-in gate) and is untouched by this document.

Rules, in order. Each step can only narrow the candidate set; a step
that would empty the set is relaxed, the relaxation is recorded in
the decision, and the selector degrades instead of refusing:

1. **Downloaded + not ruled out.** Only models actually present in
   `~/.peter/models/` are candidates. Ruled-out models (Qwen2.5-7B,
   Qwen3-8B) are never picked on any hardware; they stay listed in
   the decision record with their reason, so the exclusion is
   visible instead of silent. Unknown `.gguf` files get a
   conservative stand-in entry (minimum free RAM estimated as
   2× file size + 512 MB, middle quality/speed tiers, marked
   `unknown: True`).
2. **RAM.** Free RAM must cover the model's minimum free RAM (plus
   256 MB extra when the prompt + history exceeds 4,000 chars —
   the KV-cache estimate). If nothing fits, the smallest downloaded
   model is still picked, with `fits: False` and the shortfall in
   the reason. Peter never refuses to answer for lack of RAM.
3. **CPU.** One core, or x86 without SIMD (no AVX2), allows only
   the fastest models (speed tier 1) — a big model on one slow core
   would miss every latency budget.
4. **Power / thermal.** Battery saver, a low battery (≤ 20% and not
   charging), or a throttled thermal state (hottest thermal zone
   ≥ 85 °C, a heuristic, not a kernel throttle flag) prefers the
   smallest fitting model.
5. **Latency budget.** An explicitly passed `latency_budget_ms` is a
   HARD budget: models with a measured median above it are excluded
   while any candidate remains, and when a measured in-budget model
   exists, unmeasured models are excluded too — under a hard budget
   only proven-in-budget models may answer. The DEFAULT budget
   (low 2,000 ms / medium 5,000 ms / high 15,000 ms, from task
   complexity) is SOFT: it never excludes a model; it only orders
   candidates, and the decision records when the chosen model's
   measured median exceeds it. Rationale: default budgets are
   planning defaults, and the only measurement on file was taken on
   a shared VM under heavy parallel load — it must not veto the
   known-good default model on other hardware. Within the same
   quality/speed group, a measured model sorts ahead of an
   unmeasured one; unmeasured models are never excluded on latency
   (no measurement means no claim, either way).
6. **Complexity.** High complexity picks the highest quality tier
   left; medium picks quality tier 2, else the best left; low
   picks the fastest (lowest speed tier) left. Ties break
   deterministically (measured median, then speed, then name).

Every decision is recorded (best effort, never breaking an answer)
as one JSON line in `~/.peter/model-selection-decisions.jsonl`
(`PETER_MODEL_SELECTION_LOG` overrides the path): timestamp,
model, fit, reason, complexity, latency budget, fallback, and a
hardware summary. The record is what makes a wrong pick
inspectable afterwards.

## Hardware detection

`detect_hardware()` reads the real machine: RAM total/free (psutil,
else the stdlib readers in `peter.pairing.health`), CPU count,
model and SIMD flags (`/proc/cpuinfo`: AVX2 on x86, NEON/ASIMD on
ARM), GPU, disk free space in the models directory, battery, and
thermal zones.

GPU detection is honest, not optimistic. It probes `nvidia-smi`
(NVIDIA: name + VRAM) and then `/dev/dri` (a DRM device exists, but
VRAM is unknown and offload is NOT assumed). `offload_usable` is
true only for a CUDA GPU with known VRAM. torch is deliberately not
imported (heavy). When no probe finds anything, the GPU is reported
as "no GPU detected" with the probes that ran — not as proof there
is none.

Measured on this VM, 2 Dec 2026: 4 vCPU (AMD EPYC, AVX2 + AVX-512),
7.9 GB total RAM, no GPU (`no GPU detected (no nvidia-smi, no
/dev/dri)`), ~128 GB disk free, no battery sensor, no thermal
sensors. Free RAM during the 1.5B measurement was only ~0.8 GB at
load time (shared VM under parallel load) — see the latency note
below.

## The catalogue

`MODEL_CATALOGUE` in `peter/model_selector.py` is the source of
truth. Per model: family, parameters, quantisation, Hugging Face
repo + URL, file size (measured, or marked as an estimate),
minimum free RAM while answering, minimum CPU count, whether SIMD
is preferred, context window Peter configures (`n_ctx`), quality
tier (1–3) and speed tier (1 = fastest – 3 = slowest, judgements
used only to order candidates), phone usability + note, ruled-out
status + reason, and the `measured` block (None until the model has
actually been run here on the fixed prompt set).

Two catalogue facts verified against the Hugging Face API on
2 Dec 2026, because the task brief named sizes that do not exist:

- **Qwen3 has no 3B size.** `Qwen/Qwen3-3B-GGUF` does not exist
  (the API returns "Invalid username or password" for a missing
  repo). Qwen3 ships 0.6B / 1.7B / 4B / 8B / 14B / 32B … The
  "Qwen3 3B" in the brief is therefore evaluated as **Qwen3-4B**
  (public repo `Qwen/Qwen3-4B-GGUF`, file `Qwen3-4B-Q4_K_M.gguf`,
  2,497,280,256 bytes by HEAD content-length), the nearest Qwen3
  size in that class.
- **Qwen3 has no 7B size either.** The nearest is **Qwen3-8B**
  (public repo `Qwen/Qwen3-8B-GGUF`, verified 2 Dec 2026). It is
  ruled out: ~4.9 GB file, ~5 GB+ runtime RAM — it fits neither a
  6 GB phone nor this VM's free RAM.

| Model | File size | Min free RAM | Quality / speed | Phone (6 GB) |
|---|---|---|---|---|
| Qwen2.5-0.5B Q4_K_M | ~380 MB (measured) | ~1 GB | 1 / 1 | yes |
| Qwen2.5-1.5B Q4_K_M | ~1.0 GB (measured) | ~2 GB | 2 / 2 | yes (default) |
| Qwen2.5-3B Q4_K_M | ~1.9 GB (estimate) | ~3 GB | 3 / 3 | marginal |
| Gemma-2-2B Q4_K_M | ~1.6 GB (estimate) | ~2.5 GB | 2 / 2 | yes, with caveats |
| Qwen3-4B Q4_K_M | ~2.5 GB (HEAD-verified) | ~3.5 GB | 3 / 3 | no (see below) |
| Qwen2.5-7B Q4_K_M | ~4.7 GB (estimate) | ~5 GB | 3 / 3 | **ruled out** |
| Qwen3-8B Q4_K_M | ~4.9 GB (estimate) | ~5 GB | 3 / 3 | **ruled out** |

"Marginal" means the model needs (nearly) all the RAM estimated
free on that phone — it may run, but slowly and with background
apps killed. `phone_fits()` computes this from the documented
assumption that about half a phone's RAM is free at answer time
(6 GB phone → ~3 GB free).

### 2026 small-model catalog (advisory only, 8 Dec 2026)

`peter/model_catalog_2026.py` (PETER 6.0 Phase 5, landscape
research; full write-up in `docs/landscape-2026.md`) lists 13
small models released in 2026 — Qwen3.5, Gemma 4, SmolLM3,
Phi-4-mini, Ministral 3, LFM2 — with reported sizes, licences,
and source URLs, verified 8 Dec 2026, plus `fits_phone()` /
`recommend()` for the 6 GB phone. **All catalog sizes are
reported, not measured, and no 2026 model has been run on Peter
yet** — the catalog is advisory only: it never auto-downloads a
model and never changes a default until a model is measured on
the A15 (RAM, tokens/s, tool-call format).

### Catalog consult in the selection path (Phase 6)

`peter/model_selector.py` consults the catalog in the selection
path — `phone_fits()` and `select_hardware_aware()` both carry a
`catalog_2026` key in their returned dict, produced by
`catalog_2026_advice()`: the catalog's recommendation for that
phone/machine's RAM (the largest fitting 2026 model, e.g.
Qwen3.5-4B at 3.4 GB reported for a 6 GB phone), a fit-check for
the queried model when the catalog knows it, and any disagreement
with the catalogue. The consult is advisory only:

- It never changes a selection: `phone_fits()` keeps its
  catalogue verdict and `select_hardware_aware()` keeps its
  chosen model; the catalog's advice rides alongside, never
  instead of, the existing decision.
- Where the catalog disagrees with the catalogue, the catalogue
  entry wins and the disagreement is recorded as info only. The
  one disagreement today is Qwen3-4B: the catalog's fit rule
  admits it on a 6 GB phone (2.6 GB reported + 1 GB allowance),
  but the catalogue marks it `phone_usable=False` (it needs
  ~3.5 GB free RAM against ~3 GB typically free), so it stays
  "no" on the A15.
- It never triggers a download. `recommend_model()` /
  `select_resource_aware()` are deliberately not wired: they
  choose among *downloaded* models only, and the catalog
  recommends models Peter does not have.
- The import is lazy and optional: a broken or missing catalog
  file degrades to the pre-Phase-6 behaviour, with the failure
  visible in the returned `error` field instead of raising.

No 2026 model has been run on PETER yet — the first step before
any catalog recommendation can become a default is measuring a
candidate on the A15 (RAM, tokens/s, tool-call format), the same
way the 2 Dec 2026 runs measured the Qwen2.5/Gemma models above.

## Measured results

### Prompt set (same for every model)

A fixed 20-prompt subset of `evals/prompts.json`, ids
1, 2, 3, 5, 7, 12, 13, 17, 21, 23, 26, 28, 33, 40, 41, 42, 49, 20,
36, 44: 9 English, 7 Roman Hindi, 4 Bhojpuri; 17 fact prompts, 3
open prompts. No trap prompts (those are scored separately as
refusals). Scoring is the same rule as the 30 Nov model eval: a
fact prompt scores correct when any expected substring appears in
the lower-cased answer; an open prompt scores correct when the
answer is non-empty and not a refusal ("I don't know" /
"Mujhe nahi pata"). Settings for every run: temp 0.0 (deterministic),
max_tokens 256, n_ctx 1024, 4 threads, via `LocalLLM.ask` (the same
harness Peter uses). Raw per-prompt rows live in
`evals/reports/model-selection-2026-12-02-<model>.json`.

Two scoring limits showed up while measuring and are reported
with every model below, because they move the headline number:

- **Scored vs true accuracy.** The scorer is kept unchanged for
  comparability, but it has two known blind spots: it cannot see
  Devanagari answers (Gemma answers Roman Hindi/Bhojpuri prompts
  in Devanagari, so two correct answers score wrong), and its open
  rule passes any non-empty non-refusal — including an answer that
  only echoes the question (the 0.5B's two non-English open
  "passes"). Each model section therefore reports both the scored
  figure and the human-judged true figure.
- **Latency is a load measurement, not a model constant.** Every
  run below states the load conditions it ran under. On this
  shared VM the same model measured 9.8 s median quiet and ~280 s
  median loaded (Gemma, both runs, same answers). No latency in
  this document is the model's speed on a quiet machine or on the
  phone unless it says so.

### Chat template note

Peter's harness (`LocalLLM.build_prompt`) wraps every prompt in
the Qwen2.5 ChatML template (`<|im_start|>system …`). That is the
native template for all Qwen models, so the Qwen2.5 and Qwen3 runs
are template-fair. It is NOT Gemma-2's native template (Gemma-2
uses `<start_of_turn>` / `<end_of_turn>`). The Gemma measurement
therefore measures "Gemma-2-2B via Peter's current harness" —
which is the correct evaluation of what Peter would deliver with
Gemma today, since that is the harness that would run it. If
Gemma's answers show template artifacts, that is reported as a
finding (and a per-model template would be the fix), not silently
fixed by switching templates mid-measurement. A native-template
Gemma run would be a different measurement, not a repeat of this
one, and is not claimed here.

### Qwen2.5-1.5B-Instruct Q4_K_M — measured 2 Dec 2026

| | |
|---|---|
| File | `qwen2.5-1.5b-instruct-q4_k_m.gguf`, 1,117,320,736 bytes |
| Load time | 11.8 s |
| RAM while answering | RSS +1,019.8 MB over the harness process |
| Latency (20 prompts) | median **9,411.2 ms**, mean 12,938.4 ms, P95 **32,872.1 ms**, min 3,603.7 ms, max 47,924.9 ms |
| Accuracy | **15/20 (75%)** — English 9/9, Roman Hindi 3/7, Bhojpuri 3/4; fact 12/17, open 3/3 |
| Power / thermal | Not observable on this VM (no battery sensor, no thermal sensors) |

Two things about these numbers must not be misread:

1. **75% on this subset is NOT an improvement over the 30 Nov
   48.3% (29/60).** Different prompt sets: the 20-prompt subset
   is the easier slice (all 8 English fact prompts were already
   correct on 30 Nov). In fact the result reproduces 30 Nov
   exactly on these 20 prompts — the same 15 correct, the same 5
   wrong (ids 21, 23, 26, 40, 49, with the same wrong answers:
   the flag/rajdhani confusion, "15 + 6 = 21", "365 mahine",
   "5 rajyas", the Bhojpuri echo). At temp 0.0 the model is
   deterministic, and the re-measurement confirms it.
2. **Latency here is host- and load-specific.** Phase 1 measured
   a 2,900.4 ms inference median on a quieter VM; this run's
   9,411 ms median was measured on a shared VM under parallel load
   with ~0.8 GB free RAM at load time (the first prompt took
   18.9 s, one Hindi prompt 47.9 s). Neither the 1 s first-audio
   target nor the 2 s P95 target is met on the LLM path under these
   conditions. These numbers must not be quoted as the model's
   speed on a quiet machine or on the phone — they are the speed
   on *this* loaded VM, on *this* day.

### Qwen3-4B Q4_K_M — two attempts, both stalled under load

File `Qwen3-4B-Q4_K_M.gguf` (2,497,280,256 bytes, GGUF magic
verified) downloaded from `Qwen/Qwen3-4B-GGUF` into
`~/.peter/models/`. First measurement attempt, 2 Dec 2026
~19:36–19:47 IST:

- Load: OK, 78.1 s, RSS +3,306 MB (15 MB → 3,321 MB). The model
  fits this VM, barely.
- First prompt ("What is the capital of France?") did NOT complete
  in 10+ minutes of generation. The process was alive (35% CPU,
  RSS ~2.7 GB) but starved: host load average 4–9 on 4 CPUs, two
  other workers running model jobs concurrently, ~1.7 GB free RAM,
  heavy page-cache pressure — every token generation re-faulted
  weight pages from disk.
- The run was killed (SIGTERM) rather than burn hours on a
  disk/CPU-bound run whose latency numbers would measure host
  contention, not the model. This is NOT a model failure and NOT
  "not measurable here" — it is "not measurable under this
  concurrent load". Retry when the VM is quieter; accuracy is
  still unmeasured for Qwen3-4B. Full note:
  `~/workspace/37-model-eval/qwen3-4b-attempt-1.md`.

Second attempt (retry), 2 Dec 2026 ~21:53–22:05 IST — same
outcome. Load OK again (45.3 s, RSS +2,353 MB, 15 MB →
2,368 MB), first prompt again produced no output in 12+ minutes
of generation (process alive at 58–64% CPU, RSS ~2.68 GB). The
retry was started in the post-restart quiet window, but the
benchmark job restarted within minutes and the window closed:
load average 5–9, ~1.4 GB free RAM, the benchmark at ~67% CPU
throughout. At ≥12 min/prompt a full 20-prompt run would take
≥4 hours and its latencies would measure contention, not the
model, so it was killed (SIGTERM) the same way. Full note:
`~/workspace/37-model-eval/qwen3-4b-attempt-2.md`. A real
Qwen3-4B measurement needs a VM with no competing model jobs;
repeating the attempt a third time under the same conditions
would produce the same result. Accuracy and latency for Qwen3-4B
remain unmeasured, and the catalogue records that honestly
(`measured: None`).

- Qwen3 models also default to a thinking mode; the measurement
  uses the same harness as the 1.5B (no `/no_think` control), so
  any thinking trace in the answer is part of the measured result
  and will be noted.

### Gemma-2-2B-it Q4_K_M — measured 2 Dec 2026

| | |
|---|---|
| File | `gemma-2-2b-it-Q4_K_M.gguf`, 1,708,582,752 bytes |
| Load time | 15.6 s (clean run; 34.9 s in the earlier loaded run) |
| RAM while answering | RSS +2,153.4 MB over the harness process (SWA cache — see below) |
| Latency (20 prompts) | median **9,829.2 ms**, mean 11,862.0 ms, P95 **28,310.0 ms**, min 7,700.6 ms, max 31,887.0 ms |
| Accuracy | **16/20 scored (80%)**, **18/20 true (90%)** — English 9/9, Roman Hindi 6/7 scored (7/7 true), Bhojpuri 1/4 scored (2/4 true); fact 13/17 scored (15/17 true), open 3/3 |
| Power / thermal | Not observable on this VM (no battery sensor, no thermal sensors) |

Download from `bartowski/gemma-2-2b-it-GGUF`. The first download
finished 5,429,285 bytes short (1,703,153,467 of 1,708,582,752):
llama.cpp refused it with "tensor 'blk.25.attn_output.weight'
data is not within the file bounds, model is corrupted or
incomplete" — the last tensor was cut off. A `curl -C -` resume
fetched the missing tail; the file is now exactly 1,708,582,752
bytes and loads. Lesson recorded for the catalogue: a download
that reports success still needs a size check against the
server's `Content-Length` (the selector's incomplete-download
guard exists for exactly this case).

Two runs happened. The first (same day, before the clean run)
completed 19/20 prompts under heavy concurrent load at ~220–
440 s per prompt and was interrupted by a runtime restart before
the last prompt — its JSON was never written, but its per-prompt
lines survive in the exec log. The clean re-run on the freshly
restarted quiet VM finished in ~4 minutes and **reproduced all
19 answers exactly** (temp 0.0 is deterministic), then completed
the last prompt (id 44, "धन्यवाद।"). The contrast is the
finding: Gemma's ~280 s median in the first run was host
contention, not the model — on the quiet VM the median is 9.8 s.
Gemma-2 uses a sliding-window attention cache: llama.cpp reports
"using full-size SWA cache" at load, and RSS is +2,153 MB here
(+2,855 MB in the loaded run) — substantially more RAM than the
1.5B's +1,020 MB, which is why the catalogue keeps ~2.5 GB as
its minimum free RAM.

Scored vs true: the two scored misses that are NOT real errors
are ids 21 and 41 — Gemma answers Roman Hindi/Bhojpuri prompts
in Devanagari script ("भारत की राजधानी दिल्ली है।",
"बिहार का राजधानी है पटना।"), and the scorer only looks for
Latin expected strings ("delhi"/"dilli", "patna"), so it marks
correct answers wrong. Genuine errors are ids 42 (Chhath deity
"रानी लक्ष्मी", correct: Surya) and 49. Gemma is the strongest
of the three measured models on Hindi (7/7 true vs the 1.5B's
3/7), weaker than the 1.5B on Bhojpuri (2/4 true vs 3/4). On the
template question, see "Chat template note" above — Gemma was
run through Peter's Qwen ChatML template, not its native one.

### Gemma stop-token supplement (diagnostic, 2 Dec 2026)

A 5-prompt diagnostic re-ran Gemma ids 1, 2, 3, 5, 7 with
Gemma's native `<end_of_turn>` added to the stop list (same
template, temp, max_tokens) to test the hypothesis that the
~240 s/prompt latencies in the first Gemma run were a stop-token
artifact — the harness stops only on Qwen tokens, so Gemma might
have been generating the full 256 tokens every time.

Result: **the hypothesis does not hold.** All 5 answers are
identical to the main run, character for character (31, 17, 37,
43, 48 chars), and latencies were 113.3 s, 9.7 s, 20.2 s, 40.4 s,
20.9 s (median 20.9 s) — between the clean run's 8–17 s and the
loaded run's 222–293 s for the same prompts, i.e. tracking the
host load at the time, not the stop list. The model was already
stopping on its own (EOS handling), so the native stop token
changed nothing about the answers and did not collapse latency
below the clean-run level. **Conclusion: host contention, not
the stop token, caused the slow Gemma run — and no harness
change (per-model template or stop list) is indicated by this
evidence.** Raw rows:
`evals/reports/model-selection-2026-12-02-gemma-2-2b-stop-supplement.json`.

### Qwen2.5-0.5B-Instruct Q4_K_M — measured 2 Dec 2026

| | |
|---|---|
| File | `Qwen2.5-0.5B-Instruct-Q4_K_M.gguf`, 397,808,192 bytes |
| Load time | 4.4 s |
| RAM while answering | RSS +516.1 MB over the harness process |
| Latency (20 prompts) | median **52,203.3 ms**, mean 59,015.3 ms, P95 **110,505.7 ms**, min 2,694.7 ms, max 171,913.7 ms |
| Accuracy | **12/20 scored (60%)**, **10/20 true (50%)** — English 9/9, Roman Hindi 2/7 scored (1/7 true), Bhojpuri 1/4 scored (0/4 true); fact 9/17, open 3/3 scored (1/3 true) |
| Power / thermal | Not observable on this VM (no battery sensor, no thermal sensors) |

Download from `bartowski/Qwen2.5-0.5B-Instruct-GGUF` (397,808,192
bytes, exact). This is the fallback model (smallest), so its
measured accuracy is what the degraded path actually delivers —
and the measurement is a warning, not a reassurance:

- **English is fine (9/9)**, including a sensible open answer
  (id 20: study in a quiet, distraction-free environment).
- **Roman Hindi facts collapse (1/6).** It hallucinates ("Bharat
  ki rajdhani is a popular Indian dish, typically made with
  potatoes, onions, tomatoes…"), misreads arithmetic ("15 gunas
  in Hinduism are the fundamental principles of the religion"),
  or just echoes the question ("Ek saal me kitne mahine hote
  hain." — no answer at all). The only Hindi fact it gets is
  the CPU expansion, which is phrased in English inside the
  Roman Hindi prompt.
- **Bhojpuri facts are 0/3** (Chhath deity "Lord Shiva",
  correct: Surya; a gibberish "Bihar ke rajdhani ka ha, 1971";
  a question-echo for id 49).
- **The open rule overstates it.** Both non-English open
  prompts "pass" by echoing the question ("Ek achhi aadat
  batao.", "Bhojpuri me 'dhanyavad' ke ka kahal jala is
  'Bhojpuri'.") — non-empty and not a refusal, so the scorer
  marks them correct, but neither answers anything. True
  accuracy is therefore 10/20 (50%), not the scored 12/20
  (60%). The same scorer weakness would flatter any model
  that echoes; it is reported here rather than fixed
  mid-measurement, because changing the scorer would break
  comparability with the 30 Nov eval and the other 3.7 runs.
- **Latency is load-dominated, not size-dominated.** The median
  here (52.2 s) is far worse than the 1.5B's 9.4 s and Gemma's
  9.8 s — not because the 0.5B is slow, but because a benchmark
  job was running throughout this run (load average 3.5–7.5)
  and the 0.5B rambles: it generates long outputs (often the
  full 256 tokens) before stopping, so each prompt costs many
  tokens at a contended token rate. The first two prompts, before
  the benchmark ramped up, took 5.1 s and 2.7 s. Do not quote
  52.2 s as the 0.5B's speed on a quiet machine.

Consequence for the selector: the 0.5B stays the fallback for
when nothing else fits — it always loads and always answers —
but it is an **English-only fallback**. For a Hindi/Bhojpuri
user it is barely better than no model at all, which is a reason
to prefer keeping the 1.5B (or Gemma) loaded whenever RAM
allows, rather than degrading early.

### Not measured, and why

| Model | Status | Why |
|---|---|---|
| Qwen2.5-3B Q4_K_M | Not measured | No download was made in this task. It is in the catalogue as an estimate (~1.9 GB, ~3 GB RAM). A future run can download and measure it the same way. |
| Qwen2.5-7B Q4_K_M | Not measured — ruled out | ~4.7 GB file, ~5 GB+ runtime RAM. Does not fit a 6 GB phone; exceeds this VM's free RAM. |
| Qwen3-8B Q4_K_M | Not measured — ruled out | Qwen3's nearest size to the brief's "7B". ~4.9 GB file, ~5 GB+ runtime RAM. Same two reasons as the 2.5-7B. Downloading ~5 GB only to prove it cannot load was not done. |
| Qwen3-3B | Does not exist | Qwen3 ships no 3B size (verified via the HF API, 2 Dec 2026). Evaluated as Qwen3-4B instead — see above. |
| Any cloud model (Gemini / Claude) | Not measured, never called | Cloud models are opt-in only and need the user's own key. This task never calls them and invents no cloud numbers. |
| Qwen3-4B Q4_K_M accuracy + latency | Not measured — two attempts stalled under load | Attempt 1 (~19:36 IST) and attempt 2 (~21:53 IST) both loaded fine but the first prompt produced no output in 10+ / 12+ min of generation while other model jobs ran (load 5–9, ~1.4 GB free RAM). A full run at that rate would be ≥4 h of contention-dominated numbers. Needs a VM with no competing model jobs. See above. |

## Phone guidance (Galaxy A15, 6 GB RAM)

Computed by `phone_fits()` (assumes ~3 GB free at answer time;
verify on the real phone — free RAM varies with what else is
running):

- **Qwen2.5-1.5B — yes. The default.** Needs ~2 GB free. Biggest
  model that still runs comfortably on the phone.
- **Qwen2.5-0.5B — yes.** Needs ~1 GB free. The fallback when RAM
  is short, the battery is low, or the phone is throttled. Measured
  2 Dec 2026: an **English-only** fallback — 9/9 English but 1/6
  Roman Hindi facts and 0/3 Bhojpuri facts; it echoes Hindi /
  Bhojpuri questions instead of answering them. Prefer keeping the
  1.5B or Gemma loaded whenever RAM allows.
- **Qwen2.5-3B — marginal.** Needs ~3 GB free, i.e. nearly all the
  estimated free RAM. Expect slow answers and background apps
  being killed. Use only with headroom, and only if a real phone
  measurement shows a quality gain over the 1.5B.
- **Gemma-2-2B — yes, with caveats.** Needs ~2.2–2.5 GB free.
  Measured 2 Dec 2026 it is the most accurate of the three
  measured models (true 18/20, 90%), driven by Hindi (7/7 true);
  Bhojpuri is weaker than the 1.5B (2/4 vs 3/4). GGUF only —
  MediaPipe in-app use needs a `.task` conversion. A genuine
  alternative to the 1.5B for Hindi-heavy use, not a clear upgrade
  overall.
- **Qwen3-4B — no, in practice.** Needs ~3.5 GB free, more than
  the ~3 GB typically free on a 6 GB phone. It would fit a phone
  with 8 GB+ RAM.
- **Qwen2.5-7B / Qwen3-8B — no. Ruled out.** ~5 GB+ runtime RAM
  each. They do not fit a 6 GB phone, full stop.
- **On-device VLM — not viable on this phone** (unchanged from
  the earlier assessment; no vision model was evaluated here).

Practical rule for the phone: stay on the 1.5B; let the selector
drop to the 0.5B when RAM, battery, or thermal state demands it
(knowing the fallback is English-only in practice); consider
Gemma-2-2B for Hindi-heavy use if its extra ~1.2 GB RAM cost is
affordable; treat the 3B as an experiment that needs a real phone
measurement before it becomes a recommendation.

## Tests

`tests/test_model_selector_hardware.py` (3.7) covers: hardware
detection on the real machine and on fake profiles; selection
rules on fake laptop / A15 / low-RAM / low-battery / one-core /
no-SIMD profiles; fallback behaviour (nothing fits → smallest
model with `fits: False`; no models → `model: None`, never a
crash, never a cloud model); the catalogue schema (including the
measured block); the measured numbers now pinned for Gemma-2-2B
and Qwen2.5-0.5B (scored and true accuracy, median/P95 latency)
so an accidental catalogue edit is caught; phone guidance; the
decision log (including the never-raises guarantee); and the
"best model" tool branch. Full suite, 2 Dec 2026: 3,555 passed,
19 failed, 12 skipped (25 min 27 s). All 19 failures are in
files with no reference to `model_selector` (benchmark prompt
sets, execute permission, offline recogniser, barge-in/Piper,
suggestion/recovery, Sherpa STT, wave6 bare-except) — they are
pre-existing and unrelated to this task; every selector test
passes, and the 77-tool registry is asserted by several tests
and unchanged.
Existing selector tests (`tests/test_phase7_model_selector.py`,
`tests/test_p9_health.py`) still pass unchanged — the new
functions are additive; `recommend_model`,
`select_resource_aware`, `route_for_task` and the stored
selection behaviour are untouched.
