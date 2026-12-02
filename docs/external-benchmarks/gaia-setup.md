# GAIA setup — PETER 5.0 Section 11, item 11.1

Status on 2026-12-02: **BLOCKED on dataset access — no run has
happened, no score exists.** The adapter in
`peter/external_benchmarks/gaia.py`, the runner in
`evals/benchmarks/run_gaia.py`, and 37 unit tests in
`tests/test_section11_gaia.py` (all passing) are ready; the
dataset is not downloadable on this VM. This doc is the complete
record of what the benchmark needs, what this VM has, and exactly
what unblocks a run.

## 1. Benchmark identity (pinned)

| Field | Value |
|---|---|
| Dataset | https://huggingface.co/datasets/gaia-benchmark/GAIA |
| Config / file | `2023_level1` / `2023/validation/metadata.level1.parquet` |
| Revision checked | `682dd723ee1e1697e00360edccf2366dc8418dd9` (Hugging Face API, 2026-12-02) |
| Paper | https://arxiv.org/abs/2311.12983 (Mialon et al., ICLR 2024) |
| Questions | 466 total; 166 public validation, 300 hidden test (leaderboard-only) |
| Levels | 1: no tool or one tool, ≤ ~5 steps; 2: ~5–10 steps, several tools; 3: arbitrarily long |
| Score | Quasi-exact match on the final answer only (trace not graded) |
| Paper baselines | Humans 92% overall; GPT-4 + plugins 15% overall (30.3% / 9.7% / 0% by level) |

The official scorer has no single public reference
implementation; the adapter implements quasi-exact match from the
paper's description and lists every normalisation step in
`normalize_answer`'s docstring, so the comparison is auditable.
List answers are compared as multisets (order-insensitive) — a
documented interpretation, flagged in the adapter.

## 2. What a run needs

- A Hugging Face account that has **accepted the GAIA gating
  terms** on the dataset page (the dataset is `gated: auto` — the
  terms ask you not to reshare the validation/test set outside a
  gated or private repository).
- A Hugging Face **read token** for that account (`HF_TOKEN`).
- `huggingface_hub` (download) + `pyarrow` (read the parquet).
  Both live in an **isolated trial venv, never the shared test
  venv** — the test venv (`/home/hatch/workspace/peter-test-venv`)
  must not gain new packages.
- Peter's default local model in `~/.peter/models/` (the 2026-12-02
  run will use `qwen2.5-1.5b-instruct-q4_k_m.gguf`; `--model` picks
  another file already in that directory — the runner never
  downloads a model).
- Time: 20 Level 1 questions through the AgentLoop + on-device LLM
  on this VM's 1.5 CPUs. Budget hours, not minutes — a single LLM
  call has taken 45+ minutes on a loaded VM before, so the runner
  enforces a per-question timeout (default 600 s, `--timeout-s`).

## 3. Environment check on THIS VM (2026-12-02, verified)

| Check | Result | Evidence |
|---|---|---|
| Internet (HF + PyPI via proxy) | OK | `huggingface_hub` listed the dataset repo; API returned dataset info |
| Dataset file, anonymous | **HTTP 401** | `curl https://huggingface.co/datasets/gaia-benchmark/GAIA/resolve/main/2023/validation/metadata.level1.parquet` → `401` |
| Dataset file, `huggingface_hub` | **401 Client Error** | `hf_hub_download(...)` → `GaiaDownloadError, status=401` ("Access to dataset gaia-benchmark/GAIA is restricted…") |
| `HF_TOKEN` env var | Unset | `echo ${HF_TOKEN:+yes}` → empty |
| HF token file | Absent | No `~/.cache/huggingface/token`, no `~/.huggingface/` |
| `pyarrow` / `datasets` in test venv | Absent | `pip list` in the test venv shows neither (only `huggingface_hub` 2.5.0, `llama_cpp_python` 0.3.38) |
| Trial venv (isolated) | Ready | `~/.cache/gaia-trial-venv` — pyarrow 26.0.1, huggingface_hub 2.5.0 (created 2026-12-02; `/tmp` is a 512 MB tmpfs with ~91 MB free, so the venv lives under `~/.cache`, not `/tmp`) |
| Loader on synthetic parquet | Works | Trial venv: synthetic 2-row parquet → `load_validation_rows` → subset → score → classify all correct |
| Local models | Present | `~/.peter/models/`: Qwen2.5-1.5B / 0.5B, Qwen3-4B, Gemma-2-2B-it (GGUF) |

The 401 is a gating response, not a network failure: the API and
file listing work anonymously, only the file bytes are restricted.

## 4. Adapter — what Peter needs, what exists

- `peter/external_benchmarks/gaia.py` (`ADAPTER_VERSION 1.0.0`):
  quasi-exact-match scorer, `FINAL ANSWER:` extraction, seeded
  subset selection, file-need classification, gated loader
  (lazy `huggingface_hub` / `pyarrow` imports so the pure helpers
  stay stdlib-only and unit-testable).
- `evals/benchmarks/run_gaia.py` (`RUNNER_VERSION 1.0.0`):
  hermetic runner (temp profile seeded with fictional "Alex",
  temp project dir, real `~/.peter` untouched), modes
  `agent-loop` (default) and `assistant`, per-question SIGALRM
  timeout, attachment handling (downloaded → copied into the
  temp project dir and named in the prompt; unavailable → prompt
  says so, question still run and counted as failed when wrong).
- 37 tests in `tests/test_section11_gaia.py`, all passing; `ruff
  check` clean on all new files. The 77 Agent Tools and 34
  function-calling tools are unchanged (verified:
  `peter.tools.registry.all_tools()` = 77, D34 config in
  `evals/reports/tools-2026-12-02.json` = 34).

### Adapter gaps (to close at run time, not faked now)

- Peter has no multi-step web-research loop that reads pages,
  opens PDFs/spreadsheets, or runs code the way GAIA Level 1
  expects: the AgentLoop plans one step per clause and routes
  each to a single tool, and its step replies generally do not
  follow the `FINAL ANSWER:` marker. The runner measures that
  honestly (extraction falls back to the last reply line); do not
  "fix" a low score by hand-editing answers or by switching the
  scorer to fuzzy matching.
- Attachments the runner cannot download (gated) stay
  unavailable; audio/image attachments need tools Peter does not
  have in the loop (OCR exists as a tool, audio transcription
  does not run inside the AgentLoop path). Record per-question
  `file_type` / `attachment_unavailable` in the report; do not
  drop file questions from the subset to flatter the score.
- The subset is Level 1 only. Levels 2–3 need the same runner
  with `--level 2/3 --n …` and will be far slower; report each
  level separately, never blended into one number without saying so.

## 5. Why BLOCKED, and what was NOT done instead

The dataset cannot be downloaded without an accepted-terms HF
account, and this VM has none — no token exists here to use, and
inventing one, scraping a mirror, or copying questions from
elsewhere would break the dataset's gating terms. So no questions
were run and no score was produced. The BLOCKED report at
`evals/reports/gaia-2026-12-02.json` (`status: "blocked"`,
`score: null`, `results: []`) is the honest record.

## 6. Unblock condition

1. The user (or an operator with a Hugging Face account) opens
   https://huggingface.co/datasets/gaia-benchmark/GAIA, accepts
   the gating terms, and creates a **read** token.
2. Export it for the run only: `HF_TOKEN=hf_…` (never commit it,
   never paste it into chat, never store it in the repo).
3. Re-run the runner (it uses the existing trial venv for the
   loader deps — see §7). If the dataset revision has moved from
   `682dd723…`, update `GAIA_REVISION` in the adapter and record
   the change; do not silently run against a different revision.

## 7. Run protocol (when unblocked)

```bash
# Loader deps live in the isolated trial venv (created 2026-12-02).
# If it is gone, recreate it — /tmp is too small (512 MB tmpfs),
# so keep it under ~/.cache:
#   python3 -m venv ~/.cache/gaia-trial-venv
#   TMPDIR=$HOME/.cache/gaia-trial-tmp ~/.cache/gaia-trial-venv/bin/pip install pyarrow huggingface_hub
# The runner itself runs in the TEST venv (Peter + pytest live there):
cd ~/workspace/github-projects/jarvis-voice-assistant
PYTHONPATH=~/.cache/gaia-trial-venv/lib/python3.12/site-packages \
  HF_TOKEN=hf_... \
  /home/hatch/workspace/peter-test-venv/bin/python \
  evals/benchmarks/run_gaia.py --out evals/reports/gaia-<date>.json
# Exit 0 = complete (subset score printed); exit 2 = still blocked.
# Variants: --mode assistant | --model Qwen3-4B-Q4_K_M.gguf |
#   --level 2 --n 20 --seed 20261202 | --timeout-s 900
```

`PYTHONPATH` points at the trial venv's site-packages so the
runner (test venv) can import `pyarrow` without installing
anything into the test venv. Verify the loader first if unsure:

```bash
PYTHONPATH=~/.cache/gaia-trial-venv/lib/python3.12/site-packages \
  HF_TOKEN=hf_... \
  ~/.cache/gaia-trial-venv/bin/python -c "
import sys; sys.path.insert(0, '.')
from peter.external_benchmarks import gaia
rows = gaia.load_validation_rows()
print(len(rows), 'rows; first:', rows[0]['task_id'])"
```

## 8. Report rules

- The report goes to `evals/reports/gaia-<date>.json` with
  `status`, full protocol metadata, the pinned dataset revision
  and file SHA-256, the exact subset definition (split, level, N,
  seed, task IDs), the model file, and per-question
  predicted/expected/pass-fail.
- **Always label the number a SUBSET score** (Level 1, N=20,
  seed 20261202) — never "the GAIA score".
- **Reshare rule:** a completed report contains GAIA validation
  questions and answers. Per the gating terms it must NOT be
  committed to the public repo or reshared in crawlable form —
  keep it as a local measurement record. (The BLOCKED report
  contains no dataset content.)
- Do not edit `evals/reports/tools-2026-12-02.json`, do not push
  anything, and do not change the 77 / 34 tool counts.
```

## 9. Re-checking the verdict

```bash
curl -s -o /dev/null -w "%{http_code}\n" --max-time 25 \
  "https://huggingface.co/datasets/gaia-benchmark/GAIA/resolve/main/2023/validation/metadata.level1.parquet"
# 401 = still gated; 200 = download works (needs HF_TOKEN to stay 200
# for the actual bytes — re-run the loader check in §7 to confirm).
```
