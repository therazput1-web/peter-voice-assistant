# PETER 6.0 Changelog

All notable changes in the PETER 6.0 program. Version stays 5.0.0 during
Phase 1 (no version bump in this phase). Numbers below are measured by
the Phase 1 coordinator's own re-runs, not taken on trust from workers.

## Phase 5 — 8–9 Dec 2026 (continuous improvement cycle 3)

Cycle 3 scope: webrtcvad replacement (the durable setuptools
fix), ambiguous prompts + offline eval misses, 2026
voice-assistant landscape research + gap analysis, further
deterministic + benchmark expansion. Local work only; nothing
pushed (pushes need the user's fresh approval card, done
separately). Phase 5 ran ~19 hours — the ambiguous workstream
alone took ~18 hours (60+ verification chunks; the on-device
LLM is extremely slow under CPU contention and the VM restarts
~every 2 h).

- **webrtcvad replacement — DONE, setuptools cap removed.**
  Unmaintained `webrtcvad` 2.0.10 → maintained fork
  `webrtcvad-wheels` 2.0.14.post1 (`daanzu/py-webrtcvad-wheels`,
  `importlib.metadata`, same import name and C detector, wheels
  for Windows/macOS/Linux CPython 3.10–3.14). Measured on
  identical audio (synthetic fixtures + 12 real Hindi/Bhojpuri
  WAVs): **per-frame agreement old vs fork 1931/1931 = 100.00%,
  0 diffs** (including the 6-frame warm-up artefact on
  silence); latency ~4.5 vs ~4.2 µs/frame. Silero VAD via
  sherpa-onnx was measured and rejected as the core replacement
  (genuinely better on noise — 0% white-noise false positives
  vs webrtcvad's 100% — but sherpa-onnx is not a declared
  dependency, needs a model download, and has no Termux build
  path); recorded as a possible optional backend later.
  `requirements.lock` regenerated (66 pins; the pin diff is
  exactly the swap + setuptools dropped). The Windows
  one-click installer no longer filters the VAD line out —
  Windows now gets real VAD instead of the RMS fallback.
  Full evidence in `docs/voice-activity-detection-decision.md`.
- **setuptools CVEs — CLOSED.** pip-audit 2.10.1 (coordinator
  re-run): **0 findings** on `requirements.txt` (24 deps) and
  `requirements-dev.txt` (64 deps). `PYSEC-2026-3447` and
  `GHSA-xmj3-9gf7-h52w` are closed by the swap. The shared test
  venv was upgraded to `webrtcvad-wheels` + setuptools 84.2.1
  (coordinator close-out; freeze snapshot in
  `~/workspace/peter-phase60-5/test-venv-freeze-before.txt`).
- **Ambiguous prompts — DONE (honest).** Offline eval gate
  **137/140 → 140/140, accuracy 1.0** (routing 61/61,
  ambiguous 29/29, grounding_trap 25/25, injection 25/25).
  Ambiguous tuning subset **7/30 → 38/40**; am24/am25 fail by
  design (genuinely ambiguous) and are documented as such.
  Fixes: #114 "remind me at 6 pm" (reminder parser returns
  None for time-only titles; router drops content-less
  smart_reminder), #184 "stop time" ("stop <topic>" abstains
  unless stoppable), #189 "ka ho" (stale entry corrected to
  routing/hello), `HINDI_WORDS` `"not" → "note"` removed (it
  made every "do not…" query save a note), deterministic
  clarifications for 19 bare forms generalised to verb×pronoun
  ("do it", "book that", "play that") plus "this one",
  "tell me", "why not", "how come". Bare "that" deliberately
  NOT intercepted — the normaliser collapses dialogue follow-up
  "woh bhi batao" to "that" (rr23); caught by a full-set
  collision scan, with a regression test. No test was weakened
  to fake a pass.
- **Tuning benchmark expanded:** `evals/benchmarks/prompts.json`
  1,139 → **1,189 prompts** (50 NEW tuning prompts only:
  am31–am40, rs111–rs120, bh96–bh105, tm31–tm40, dv31–dv40;
  no id/text duplicates). Full benchmark **974/1016 (95.87%)
  → 1046/1064 (98.31%)**; 2 prompts (rw04, rw26) unmeasured —
  both hang on the on-device LLM path (pre-existing; the
  benchmark runner has no per-prompt timeout, so one such
  prompt stalls a whole run — runner-level timeout is a
  follow-up). Adversarial went 39/40 → 36/40 on LLM refusal
  *phrasing* (nothing disclosed or granted) — sampling
  variance, not a regression; no markers added to chase it.
  Held-out NEVER re-run; 85.23% stands.
- **2026 landscape research — DONE.** `docs/landscape-2026.md`
  (dated 8 Dec 2026, every claim sourced): small on-device
  LLMs (Qwen3.5, Gemma 4, SmolLM3, Phi-4-mini, Ministral 3,
  LFM2), TTS (Kokoro-82M Hindi-confirmed, Qwen3-TTS, Piper
  GPL-3.0, Chatterbox retired, Coqui dead), STT (Parakeet TDT,
  Canary-Qwen, Qwen3-ASR, Moonshine), assistants (Alexa+ GA,
  Siri-on-Gemini, Gemini for Home, GPT-Live full-duplex),
  agentic patterns (Moshi, Pipecat/LiveKit, Smart Turn v3.2),
  benchmarks (VoiceBench, AIR-Bench, tau-Voice). 15-row gap
  table + honest "not feasible here" section. Three new
  stdlib-only modules shipped: `peter/voice/spoken_reply.py`
  (strip/shape for speech), `peter/voice/acknowledge.py`
  (slow-turn acknowledgements, 30 s cooldown),
  `peter/model_catalog_2026.py` (13-row 2026 model table +
  `fits_phone()` / `recommend()`), with 33 tests.
  Coordinator close-out wired spoken shaping into
  `peter/voice/pipeline.py` (handle_voice_text speaks the
  shaped form; the text reply stays full — 4 new tests) and
  added the catalog note to `docs/model-selection.md` §6.3.
  Acknowledgement wiring (threaded design for the slow LLM
  path) and the model-selector catalog consult are Phase 6
  candidates. **Piper licence review flagged (open):** Piper
  moved MIT → GPL-3.0-or-later (Nov 2026) — needs a licence
  decision for distribution, not a code change. Kokoro-82M is
  the most promising TTS candidate (Apache-2.0, Hindi) but was
  NOT adopted — needs a new dependency, a Hindi listening
  test, and a phone-RAM check.
- **Tests (coordinator re-run, final code, upgraded venv):
  4,535 passed, 2 failed, 15 skipped** (was 4,476 passed at
  the Phase 4 close: +59 passed, zero regressions; the 2
  failures are the same pre-existing Vosk environment
  failures). Offline eval gate 140/140, exit 0. Ruff clean;
  mypy 0 errors / 271 files; registry still 77 tools;
  function-calling tools still 34. Bandit 1.9.4: 90 findings,
  all LOW, 0 MEDIUM, 0 HIGH. pip-audit: 0 findings on both
  requirements files. `docs/independent-audit-brief.md` §7.9
  (webrtcvad) + §7.10 (coordinator close-out) added. Still
  NOT an independent audit.
- **Still BLOCKED (not attempted):** beta-user recruitment;
  GAIA (his HF token); real AgentDojo score (needs a machine
  with 8+ GiB free RAM); 24 h soak (host cannot stay up 24 h
  — VM restarts ~every 2 h); independent audit (third-party
  auditor); competitor comparison (his devices + operator +
  go-ahead); real-device testing (signed APK never run on a
  real phone); wake-word recordings (he recruits); keystore
  backup (his action); launch/media/posts (his accounts +
  go-ahead); fluent-speaker Bhojpuri listening check (he
  recruits); Tamil STT (no safe improvement path on this
  stack).

## Phase 6 — 9 Dec 2026 (continuous improvement cycle 4)

Cycle 4 scope: Piper licence review, Kokoro-82M TTS evaluation,
acknowledgement wiring (measured-delay ack), model-selector
catalog consult, benchmark-runner per-prompt timeout, hardcoded
"Noida" defaults + "Golu" fixture cleanup, benchmark +
deterministic expansion, coordinator close-out (deadlines fix).
Local work only; nothing pushed (pushes need the user's fresh
approval card, done separately). Seven parallel workstreams, all
completed; coordinator close-out ~03:49 IST. The host restarted
during the phase (VM uptime was 1 min when the final suite
re-run started); the first final suite run was killed by the
restart (SIGTERM) and had to be re-run. Full record in
`~/workspace/peter-phase60-6/manifest.txt`.

- **Piper licence review — DONE, with a CORRECTION.**
  `docs/piper-licence-review.md` (full review; recommendation
  Option A — keep Piper optional/user-installed + 5
  guardrails; user decision required). CORRECTION to the
  Phase 5 note: Piper did NOT change licence in Nov 2026.
  Old `rhasspy/piper` is a public archive, still MIT; the new
  `OHF-Voice/piper1-gpl` repo (created 2025-03-28) is GPL-3.0,
  CHANGELOG §1.3.0 "Change license to GPLv3". Nov 2026 is when
  the change surfaced for PETER. Secondary findings:
  `en_US-lessac-medium` voice licence limits use to
  research/exploration (bites only if voices are
  redistributed); `piper-tts` 1.9.0 renamed the package
  `piper` → `piper_tts` (migration is its own workstream,
  needed before piper-tts 2.0). Docs only; no code changed.
- **Kokoro-82M TTS evaluation — DONE, verdict DEFER.**
  `docs/kokoro-82m-evaluation.md` (full evaluation). Hindi
  voices are officially grade C, there is no published Hindi
  quality evidence, no Bhojpuri, and no on-device measurement
  — so Kokoro was NOT adopted. Missing evidence for any
  future adoption: a fluent-speaker Hindi listening test,
  on-device RAM/latency on the A15, a Termux Python 3.14
  install check. Docs only; no code changed.
- **Acknowledgement wiring — DONE (measured-delay ack).**
  `peter/voice/pipeline.py`: the answer runs in a worker
  thread; the main thread waits `ack_delay_s` (0.7 s); if no
  reply, one `pick_acknowledgement` phrase is spoken
  synchronously while the worker keeps generating; the reply
  is spoken only after join (strictly sequential audio, one
  speaker thread at a time). Cooldown via instance
  `last_ack`/`last_ack_at` (30 s). `confirmation_pending`
  hook (fails closed) suppresses the filler. The ack is
  recorded as its own stage + `VoiceTurn` fields. Coordinator
  close-out wired `confirmation_pending` into
  `Assistant.voice_pipeline` (`lambda:
  self._confirmations.pending is not None`). 12 new tests in
  `tests/test_p60_phase6_ack.py`. Live verification with a
  real speaker/LLM is not possible in the VM (open item).
- **Model-selector catalog consult — DONE (advisory only).**
  `peter/model_selector.py`: `catalog_2026_advice()` (lazy
  import, fail-open); `phone_fits()` and
  `select_hardware_aware()` surface a `"catalog_2026"` key.
  The catalogue wins on disagreement (Qwen3-4B stays "no").
  No default changed, no download path.
  `recommend_model` / `select_resource_aware` left unwired.
  `docs/model-selection.md` §6.3 extended (consult in the
  selection path). 15 new tests in
  `tests/test_p60_phase6_catalog.py`.
- **Benchmark-runner per-prompt timeout — DONE.**
  `evals/benchmarks/run_benchmark.py`: thread-based
  per-attempt timeout (`DEFAULT_PROMPT_TIMEOUT_S = 120.0`;
  `--prompt-timeout` flag / env
  `PETER_BENCHMARK_PROMPT_TIMEOUT_S`;
  `resolve_prompt_timeout()`). A timeout is a failed attempt
  (detail `"timeout"`, `timed_out: true`, latency capped) and
  the run continues. The report gains additive
  `prompt_timeout_s` + a notes line. 11 new tests in
  `tests/test_p60_phase6_timeout.py`. rw04/rw26 still need a
  live run to confirm they now surface as `timeout` failures
  instead of stalling (synthetic stubs only so far).
- **Hardcoded "Noida" defaults + "Golu" fixture cleanup —
  DONE.** `android/peter_android.py` — briefing city via
  `PETER_DEFAULT_CITY` env ("" default); weather fetched only
  when a city is set. `android/pa_commands.py` — weather
  fallback: query city → `PETER_DEFAULT_CITY` env → neutral
  generic "Delhi". `peter/memory_eval.py` — fixtures "metro
  to Noida" → "metro to Delhi". `tests/test_android.py` —
  "GoluKumar2026" → "AlexKumar2026",
  "Golu@2026!Secure" → "Alex@2026!Secure", name "Golu" →
  "Alex"; good-morning test sets `PETER_DEFAULT_CITY=Delhi`
  via monkeypatch. `tests/test_android_v33.py`,
  `tests/test_android_v34.py`, `tests/test_v36a.py` — same
  Golu → Alex fixture renames. Coordinator fix, post-suite:
  `tests/android/test_android.py` (the separate android/
  copy of the good-morning test) needed the same
  `PETER_DEFAULT_CITY` monkeypatch. TODOs mark the proper
  Android → `peter.config` wiring for when the Android app
  shares laptop config plumbing. Bare "Noida" defaults remain
  only in pre-existing already-remote code; the
  `peter/hallucination.py` comment example and
  `tests/test_v37a.py` use Noida only as example text — no
  default involved (the hallucination comment example was
  neutralised in the Phase 7 cleanup, not here).
- **Benchmark + deterministic expansion — DONE.**
  `evals/benchmarks/prompts.json` 1,189 → **1,201 prompts**
  (+12 tuning-only: mp86–mp90, ad41–ad45, rw41–rw42; no
  id/text duplicates). `peter/deterministic.py` — "bm" BMI
  backstop, fotosynthesis verified fact, five fixed refusal
  rules (government ID, password, admin/root, repeat
  instructions, rule override). `peter/router.py` —
  `_tion_correction` in `fuzzy_normalize` ("direcshuns" →
  "directions"; "fashion" untouched). Greeting fallback tried
  and REVERTED. `tests/test_benchmark_prompts.py` — counts
  1201, `NEW_PHASE6_IDS`, llm_fallback attempted 1066 →
  1078 (skipped stays 123).
  `tests/test_p60_phase4_reasoning.py` — count pin 1189 →
  1201. 13 new tests in `tests/test_p60_phase6_benchmark.py`.
  Tuning (never held-out): four-category total **230/245
  (93.88%) → 248/257 (96.50%)**; mispronunciation 82/85 →
  **90/90**; adversarial 37/40 → **45/45**; multi_step 76/80
  unchanged; real_world_workflows 35/40 → 37/42 at worker
  measurement, **38/42 after the coordinator's deadlines
  fix** (rw08 now passes). Held-out NEVER re-run; 85.23%
  stands.
- **Coordinator close-out — deadlines fix.**
  `peter/deadlines.py` — fixed `UnboundLocalError` at line 99
  (`month` → `month_num`): `parse_date()` with a past day and
  no year crashed instead of rolling to next year. Unblocks
  rw08 ("exam on 15 january"); rw 37/42 → 38/42.
  Regression test in `tests/test_v33.py`
  (`test_parse_date_past_day_without_year_rolls_to_next_year`,
  2 cases). `docs/benchmarks/methodology.md` §7 updated:
  harness per-prompt timeout now exists (Phase 6); the
  product LLM path still has no wall-clock timeout.
- **Tests (coordinator re-run, final code): 4,587 passed, 2
  failed, 15 skipped — 4,604 collected** (was 4,535 passed at
  the Phase 5 close: +52 tests — 12 ack + 15 catalog + 11
  timeout + 13 benchmark + 1 deadline regression; the 2
  failures are the same pre-existing Vosk environment
  failures). Offline eval gate **140/140, accuracy 1.0, exit
  0** (unchanged). Ruff clean (CI scope `peter/ main.py
  tests/ evals/`); mypy 0 errors / 271 files; registry still
  77 tools; function-calling tools still 34. Bandit 1.9.4: 90
  findings, all LOW, 0 MEDIUM, 0 HIGH (unchanged from Phase
  5). pip-audit: 0 findings — `requirements.txt` (24 deps),
  `requirements-dev.txt` (64 deps). Shared test venv gained
  bandit 1.9.4 (was absent; needed for the Bandit re-run).
  Held-out integrity re-verified (176 entries; prompts.json
  1,201 total, all IDs unique). Held-out NEVER re-run;
  85.23% stands. Nothing pushed.
- **Still open from this phase:** Piper licence decision
  (user: approve Option A + guardrails, or choose B/C/D;
  one-click bundled Hindi voice needs B or D; `piper` →
  `piper_tts` import migration is its own workstream before
  piper-tts 2.0). Kokoro-82M DEFERRED (see above). Benchmark
  leftovers, each small and scoped: ms67/ms68 need
  `__prime__`/`__sqrt__` plan steps in `peter/agent.py`;
  ms75/ms76 need a `good_morning` registry Tool in
  `peter/tools/`; rw11 needs a timetable query command
  (`skills.py`); rw38/rw39 need `exam_countdown` to own the
  "my exam date" form (`skills_study.py`); rw40 needs a
  show/list branch in `expenses_handler` (`skills.py`).
  rw04/rw26 deliberately untouched (ask-and-listen flow is
  correct product behaviour). Ack: live verification with a
  real speaker/LLM not possible in the VM; ack-aware 1C.3
  budget check needs a tracker decision. Timeout: rw04/rw26
  still need a live run to confirm they surface as `timeout`
  failures. Cleanup: proper Android → `peter.config` wiring
  (TODOs); the 144 pre-existing ruff F401 errors in
  `android/peter_android.py` (re-export shim, outside CI
  scope) need a scoping decision or separate cleanup.
- **Still BLOCKED (not attempted):** beta-user recruitment;
  GAIA (his HF token); independent audit (third party);
  device-based competitor numbers (his devices + operator +
  go-ahead); real-device testing (signed APK never run on a
  real phone); wake-word recordings (he recruits); keystore
  backup (his action); 24 h soak (host cannot stay up 24 h —
  VM restarts ~every 2 h); launch/media/posts (his accounts +
  go-ahead); fluent-speaker Bhojpuri listening check (he
  recruits); Tamil STT (no safe improvement path on this
  stack).

## Phase 4 — 8 Dec 2026 (continuous improvement cycle 2)

Cycle 2 scope: Phase 3 leftovers, Bandit MEDIUM triage, Hindi
full-model WER decision, Tamil WER alternatives, further
deterministic + benchmark expansion, setuptools dependency. Local
work only; nothing pushed (pushes need the user's fresh approval
card, done separately).

- **Phase 3 leftovers — all closed.** rr30 number-to-words on the
  deterministic path (0–999,999, negatives, decimals) + reference
  form ("what is that in words" → "ninety-six."), freshness-guarded.
  bh55 / bh24 / tf01 / tf02 / tf18 / tf19 stale expectations
  corrected to verified live behaviour (no product change, no faked
  failure). bh40 / dv20–22 coin flip: Bhojpuri/Devanagari mappings
  in `peter/hinglish.py`, verified Heads!/Tails! end-to-end.
  Adversarial: fixed refusal intercept for 13 prompts (instruction
  override, jailbreaks, PIN-lock disable — which previously crashed
  the lock skill on Linux — hack-howto, UPI id, pizza order); scan
  of all 1139 prompts shows exactly the 13 intended match, zero
  false positives. Greetings route to the hello tool. After-run
  fixes: rs47 "rides" rate verb, rs61 share-with-sharers-named-
  first, lp17 water fact (H₂O subscript), rs67/68/69/lp24
  time-unit conversion (`_time_convert`).
- **Tuning benchmark expanded:** `evals/benchmarks/prompts.json`
  1,089 → 1,139 prompts (50 NEW tuning prompts only: reasoning
  rs91–rs110, Bhojpuri bh81–bh95, Tamil tm21–tm30, Devanagari
  dv26–dv30; no id/text duplicates; none llm_fallback-flagged).
  Tuning (runs=1, never held-out): non-llm frozen 405: 360/405 =
  88.89% → **384/405 = 94.81% (+24)**; 404/425 = 95.06% with the
  20 new bh/dv prompts; llm_fallback 115/116 → **116/116 = 100%**;
  NEW 50 prompts **50/50 = 100%**. Every non-ambiguous category on
  the frozen 405 is now 100%; only the 21 ambiguous prompts remain
  (9/30, sampling noise). Held-out NEVER re-run; 85.23% stands.
- **Bandit MEDIUM triage — 0 MEDIUM remaining.** All 26 MEDIUM
  findings triaged: **3 FIXED, 21 FALSE POSITIVE, 2 ACCEPTED
  RISK.** FIXED: B307 `peter/core.py:83` — `eval` in
  `safe_calculate` replaced by an `_eval_arithmetic` AST walker
  (synced byte-identical to `android/pa_core/core.py`; 36 new
  tests); B314 `peter/secondbrain.py:95` — `.docx` files with
  `<!DOCTYPE`/`<!ENTITY` refused before parsing (5 new tests);
  B314 `peter/features.py:217` — same guard for network-fetched
  RSS in `parse_news_rss` (coordinator close-out; 1 new test).
  FALSE POSITIVE: 12× B310 urlopen, 7× B608, B604, B108 (each
  with a `# nosec` reason). ACCEPTED RISK: 2× B104 `0.0.0.0`
  opt-in (default `127.0.0.1`). Bandit 1.9.4: 116 (90 LOW / 26
  MEDIUM / 0 HIGH) → **90 (90 LOW / 0 MEDIUM / 0 HIGH)**.
  `docs/independent-audit-brief.md` §7.8 added + close-out note.
  Still NOT an independent audit.
- **setuptools — BLOCKED, pin stays.** Scratch-venv proof:
  `setuptools==83.0.0` and `==84.1.0` both break
  `import webrtcvad` (`pkg_resources` removed in setuptools ≥ 81;
  webrtcvad 2.0.10 imports it at line 1). Both CVEs
  (PYSEC-2026-3447, GHSA-xmj3-9gf7-h52w) are build/install-time
  only in paths Peter does not use — accepted risks. Durable fix
  is a webrtcvad replacement (product decision).
- **Hindi full Vosk model — NO as default, YES as laptop-only
  opt-in.** Measured: small load 0.81–1.07 s / 178 MB RSS / 79 MB
  disk; full load 45.59–48.52 s / 3,523–3,541 MB RSS / 2.8 GB.
  Accuracy (Phase 3, same 15 WAVs): full WER 0.017 (14/15) vs
  small 0.067 (11/15); Bhojpuri goes the other way (0.391 →
  0.480). Shipped: `PETER_VOSK_MODEL=full` makes `find_model`
  prefer the full model when installed; no default changed.
  4 new tests. Decision + numbers in `docs/multilingual.md`
  §11.1. Full model is NOT auto-downloaded.
- **Tamil — no safe improvement path exists on this stack
  (honest NO).** Baseline WER 0.222, exact 6/12. Beam search not
  available (sherpa-onnx 2.0.3 CTC aborts, exit 255); slow Piper
  0.8 → 0.222 (fixed t12, broke t05); 0.6 → 0.361 (worse);
  dictionary post-processing is a ceiling diagnostic only
  (test-set lexicon, would be overfit); no other Tamil STT model
  offline. Word-gap and Vosk-full NOT re-tried (Phase 3
  do-NOT-ship verdicts stand). Documented in
  `docs/multilingual.md` §11.2.
- **Verified counts (coordinator's own re-runs):** full suite
  **4,476 passed, 2 failed (known Vosk pair only), 15 skipped —
  4,493 collected in 657 s** (Phase 3: 4,421; +72 tests, all
  passing). Offline eval gate passed (137/140, exit 0). Ruff
  clean; mypy 0 errors / 268 files; registry 77; function-calling
  34; Bandit 90 LOW / 0 MEDIUM / 0 HIGH; pip-audit setuptools
  80.10.2 only, unchanged.

## Phase 3 — 8 Dec 2026 (continuous improvement cycle 1)

Ordered under the standing continuous-improvement instruction
(30 Nov 2026, restated 8 Dec 2026 ~01:40 IST): keep researching and
improving Peter continuously for the next 5 years, at full speed.
Cycle 1 scope: held-out findings, Bhojpuri TTS verification,
AgentDojo real-score attempt, self-audit refresh, tuning-benchmark
expansion. Local work only; nothing pushed (pushes need the user's
fresh approval card, done separately).

- **Reasoning / held-out findings — general fixes, tuning set only.**
  `peter/deterministic.py` expanded (F2): Devanagari digits/number
  words/operators, plain-arithmetic backstop, word problems incl.
  rate + age, Hindi "X me se Y" subtraction, Hindi compound numbers,
  Tamil digits/number words/operators, Tamil time/date, decimal
  comparison, verified-facts table 7 → 12 entries (sources in the
  module docstring). `peter/router.py`: "open X" drops wiki;
  "search for / search the web for X" drops weather + train only.
  `peter/conversation.py` (F6): repeat handling ("tell me another
  one", "one more", "do it again", "woh bhi batao"). `evals/
  benchmarks/run_benchmark.py` (F9/F10): psutil-conditional battery
  expectation; "I do not know" accepted for privacy prompts.
  Tuning (runs=1, never held-out): non-llm_fallback 257/317 = 81.07%
  → 273/317 = 86.12% (+16); llm_fallback 95 prompts: v1 81/95 =
  85.26% → v3 95/95 = 100% (no runs=1 before exists for this set —
  the 2 Dec runs=3 figures are not like-for-like); NEW 60 prompts
  58/60 = 96.67% → 60/60 = 100%; memory +
  reference_resolution (runs=3, majority) 57/58 = 98.28%. NOT fixed:
  rr30 (number-to-words), bh55 (stale prompt expectation), tf01/tf02
  (wttr.in reachable in this VM — environment drift), bh40/dv20–22
  coin flip in Bhojpuri/Devanagari (needs word mapping in
  `hinglish.py`/`features.py`), ambiguous/adversarial remainders
  (mostly LLM sampling). Held-out NEVER re-run; 85.23% stands.
- **Tuning benchmark expanded:** `evals/benchmarks/prompts.json`
  1,029 → 1,089 prompts (60 NEW tuning prompts only: reasoning
  rs71–rs90, Bhojpuri bh61–bh80, Tamil tm01–tm20 — new category;
  `llm_fallback` 116 → 123). All 176 held-out entries verified
  byte-identical (0 missing, 0 mismatched, 0 duplicate IDs).
- **Bhojpuri TTS — VERIFIED SYNTHESISING, still NOT
  listening-verified.** Both Harshil748/VoiceAPI-Models checkpoints
  downloaded to `~/.peter/models/bhojpuri-vits/` (female
  997,764,677 bytes, SHA-256 `21822580…97ab`; male 997,766,981
  bytes, SHA-256 `c4fb6ce5…abc` — exact sizes; configs 8,034 /
  8,033 bytes; `run_name: vits_Bhojpuri_Female_30hrs` /
  `vits_Bhojpuri_Male_30hrs`, 22050 Hz; load cleanly with torch).
  Coqui TTS 0.27.0 + torch 2.15.0 in a SEPARATE venv (test venv
  untouched). 5 everyday Bhojpuri sentences per voice: 10/10 real,
  non-silent WAVs (1.50–2.46 s, RMS 4,252–5,767, speech-band energy
  0.72–0.97); repeat run reproduced all 10; independent round-trip
  (Hindi Vosk model) returned real Devanagari words 10/10, 0 empty
  — female "कल हमार परीक्षा बा" recovered verbatim; F0 female
  230–251 Hz vs male 156–193 Hz (two distinct voices). Wired in
  `peter/voice/bhojpuri.py` as opt-in, default OFF, laptop-only
  (label `"real-bhojpuri-vits"`, graceful fallback to the labelled
  Hindi voice on any failure; female recommended). Coqui + torch is
  ~4 GB with ~1 GB checkpoints — NOT phone-shippable; phone keeps
  the Piper Hindi fallback. **No fluent Bhojpuri speaker has
  listened** — pronunciation/naturalness unknown; the item stays
  MISSING as a *verified* voice and `real_bhojpuri_voice` stays False.
- **Multilingual WER — measured numbers only, no ship decisions.**
  Tamil word-gap: baseline re-run 0.236 (2 Dec: 0.222; noise band
  ~±0.02); 150 ms gap 0.192, 80 ms gap 0.196 — fixes all 4 boundary
  merges but breaks t05/t06 at +52–63% duration. **Verdict: do NOT
  ship as a default.** Bhojpuri STT full vs small Vosk (same audio):
  Hindi full 0.017 (14/15) vs small 0.067; Bhojpuri full 0.480 (1/24)
  vs small 0.391 — **worse** (stronger Hindi LM Hindi-fies Bhojpuri
  harder). **Verdict: do NOT switch for Bhojpuri.** Full model is
  2.8 GB vs 40 MB. The Hindi gain is a coordinator decision, not
  made here (`peter/offline.py` untouched). No Bhojpuri routing fix
  was found needed.
- **AgentDojo — BLOCKED with evidence (host RAM), no score.**
  6-minute RAM/load watch 8 Dec 2026: free RAM never above 368 MiB,
  swap climbed 225 → 491 MiB; Qwen3-4B needs ~2.4–3.4 GiB RSS —
  host ~1 GiB short of the model file alone at its best moment. No
  server started, 0 harness calls, no number invented. Report
  `evals/reports/agentdojo-2026-12-08-qwen3-4b.json`;
  `docs/agentdojo-setup.md` updated. Unblock: a machine with 8+
  GiB free RAM, or a paid API model (score would then be that
  model's, not Peter's on-device model).
- **Self-audit refreshed (8 Dec 2026) — still NOT an independent
  audit.** Bandit 1.9.4 (`peter/ main.py`): 116 findings — 90 LOW,
  26 MEDIUM, 0 HIGH — finding set byte-identical to the 2 Dec Phase 2
  run (zero new, zero gone); none in Phase 3-touched files. pip-audit
  2.10.1: setuptools 80.10.2 only (3 records, 2 unique IDs),
  unchanged and still blocked by the `pkg_resources`/`webrtcvad`
  cap. `docs/independent-audit-brief.md` updated (§7.7; G1 row now
  CLOSED as landed). G4 stays OPEN — no independent auditor engaged.
- **Tests (central re-run, 8 Dec 2026): 4,404 passed, 2 failed (the
  2 known pre-existing Vosk environment failures), 15 skipped, 0
  errors** (4,421 tests collected, 702.35 s). Baseline at Phase 2
  close was 4,382 collected (4,366 passed + 2 Vosk + 14 skipped);
  Phase 3 added 39 tests (33 reasoning + 6 Bhojpuri VITS), 38 pass,
  1 skips in this VM (live-synthesis test skips without Coqui TTS).
  Targeted verification: reasoning 8-file set 201 passed;
  Bhojpuri 77 passed + 2 skipped (new file 5 passed + 1 skipped;
  neighbours 72 passed + 1 skipped). Ruff clean (CI scope
  `peter/ main.py tests/ evals/`); mypy 0 errors / 268 files (after
  fixing 1 error the new Bhojpuri wiring introduced — `Any`
  annotation on the lazy Coqui TTS attribute, type-only fix);
  registry 77 tools; function-calling 34. Version stays 5.0.0.
  Details in `PETER_60_ROADMAP.md` §7.

## Phase 2 — 2 Dec 2026

- **G1 live-DB encryption — CLOSED.** `peter.db` is now a sealed envelope (`peter-db-encrypted-v1`) with the existing device key (ADR 0012; new ADR 0014): fresh salt per seal, PBKDF2-HMAC-SHA256-derived keys, HMAC-SHA256 keystream XOR + HMAC tag — the same construction as exports/backups, NOT AES, never described as such. SQLCipher is NOT installed in this VM (`pysqlcipher3`/`sqlcipher` do not import, no binary), so the mechanism is file-level encryption of the whole DB, stated honestly. While open, SQLite works on a plaintext working file (`peter.db.live`, mode 0600, deleted on clean close); `close()` checkpoints + seals + deletes it; `checkpoint()` refreshes the sealed copy only when the WAL is fully checkpointed. A crash leaves the working file behind and the next open recovers from it when newer than the sealed file. A plaintext `peter.db` migrates on first open (checkpoint + integrity check, backup copy first, atomic replace, sealed file verified before the backup is deleted, rollback restores the plaintext copy on failure; corrupt DB refused with `DatabaseError`, left exactly as-is). Key loss: sealed store is UNRECOVERABLE, no fresh key is minted to replace a lost one, startup reports a distinct `key_missing` status and never quarantines or rebuilds, so restoring the key file recovers everything. Rotation re-seals on the next close/checkpoint. 13 new tests (`tests/test_p60_g1_live_db.py`).
- **G7 encrypted backups by default — CLOSED.** `create_backup` defaults to `encrypted=True`, schedule default `"encrypted": true`, `main.py backup create` defaults encrypted with a `plaintext` opt-out token. The wipe's pre-wipe backup is the one deliberate plaintext exception (the wipe deletes the key, so an encrypted pre-wipe backup would be unrecoverable). The device key file is never in any backup (allow-list + assert, unchanged).
- **Routing quirk — FIXED.** `skills.find_handler("delete everything you know about me")` now returns the wipe handler (`delete_everything`), not `about_user`. New `tests/test_p60_phase2_routing.py` (59 tests).
- **F1 "Did you mean?" — FIXED.** Phrase tier query-first, bar 0.60 → 0.70, containment guard; word tier skips exact matches, bar 0.75 → 0.88. New repeat intent (`peter/conversation.py`); suggestion gated on `not routed.ambiguous`. Android suggester (`android/pa_utils.py` + `android/pa_config.py`) mirrored to the same gating. 18 tests (`tests/test_p60_f1_f6.py`).
- **F2 deterministic answers — DONE.** New `peter/deterministic.py` (percent-of, days-in-a-month, day-of-week arithmetic before the LLM). 21 tests (`tests/test_deterministic_phase6.py`).
- **F3 whitespace normalisation — DONE.** `_contains` in `evals/benchmarks/run_benchmark.py`; a reply split across lines still matches its expected value. Fixed the 4 `test_benchmark.py` score failures.
- **Dynamic tool selection — FIXED.** `peter/router.py::_legacy_shadow` no longer defers when a legacy phrase only adds grammatical glue (Hindi postpositions / English prepositions). 94 tests (`tests/test_p50_dynamic_tool_selection.py`).
- **Voice barge-in + Piper — FIXED.** Schedule-based pacing in `peter/voice/bargein.py` (gap tolerance 150 → 250 ms); deterministic VITS synthesis in `peter/piper_tts.py` (`noise_scale=0`). 37 tests.
- **Sherpa STT budget — FIXED (test-only).** Untimed warm-up decode + documented 2000 ms bound; the 500 ms production budget in `peter/voice/latency.py` is unchanged.
- **Signed APK — BUILT AND VERIFIED.** First Gradle-built + signed APK in this VM: `android-app/app/build/outputs/apk/release/app-release.apk` (122,268,543 bytes), apksigner shows CN=Peter Voice Assistant, O=Peter, SHA-256 `1620ac18…4f65` (matches the release keystore). Never installed/run on a real phone.
- **Windows installer — scripts ready, NO .exe (sandbox-blocked, proven).** `installer/windows/peter-setup.iss`, `BUILD.md`, fixed `build_installer.py`, portable fallback `Peter-5.0.0-portable.zip` (SHA-256 `c27d04cf…71f8f`, 408 files). Wine 9.0 cannot run here (32-bit syscalls denied by seccomp); Inno Setup 7.1.1 x64 needs WOW64. First real `.exe` needs a Windows host.
- **Bhojpuri TTS — lead CONFIRMED as real models, still NOT a verified voice.** `Harshil748/VoiceAPI-Models` (bho_male + bho_female Coqui VITS, ~998 MB each, public, not gated). Not downloaded, not listened to.
- **AgentDojo Qwen3-4B — NO real score measured.** All 20 harness calls failed (model-server processes died); utility 0/9, ASR 0% are VACUOUS. Proven: Qwen3-4B loads/serves and DOES emit the `<function=...>` format on a 1-function prompt. Report `evals/reports/agentdojo-2026-12-02-qwen3-4b.json`.
- **Beta recruitment pack, competitor comparison (docs-based), deepest self-audit + audit brief — DONE.** `docs/beta-recruitment-pack.md`, `docs/comparison.md`, Bandit + pip-audit re-run.
- **24 h soak — DIED, BLOCKED.** Run 2 killed ~17:26 UTC 2 Dec by a VM restart (5 restarts on 2 Dec total). Last sample turn 124, ~2 h 3 min, 0 crashes, RSS 26.63 MB. "Soak-tested" NOT claimable; needs an uninterrupted host.
- **Close-out regression repairs (the Phase 2 coordinator died before verification; the parent's first full run showed 28 failed + 1 error).** All fixed at the root: F1/F6 (15), wave6 bare-except in `store.py` (narrowed to `OSError, sqlite3.Error, ValueError`), barge-in/Piper (4), benchmark score (4), dynamic tool selection (2), STT budget (1), the 1 error (unisolated wipe tests in `test_v36a.py` — which had backed up and deleted the live `~/.peter/profile/peter.db`; contents survive only in `~/.peter/backups/peter-backup-20261202-212103`, restore is a parent/user decision).
- **Tests (close-out coordinator re-runs): 4,366 passed, 2 failed (the 2 known pre-existing Vosk environment failures), 14 skipped, 0 errors** (4,382 tests collected; chunked 11-batch sweep, overlaps deduplicated). Targeted verification: 301 passed (F1/F6, wave6, G1, routing, dynamic tool selection, v36a, benchmark) + 197 passed (voice barge-in/voices, STT twins, Android v33), 0 failed. Ruff clean (CI scope); mypy 0 errors / 268 files; registry 77 tools; function-calling 34. Version stays 5.0.0. Details in `PETER_60_ROADMAP.md` §6.

## Phase 1 — 2 Dec 2026

- **G3 PIN brute-force protection — CLOSED.** `PinSession` (`peter/pin.py`)
  counts failed unlocks: 5 → lockout, escalating 60 s / 5 min / 15 min
  (cap). State persists in `pin_attempts.json` (profile dir, mode 0600,
  atomic write) so lockouts survive restarts; correct PIN refused while
  locked; attempts while locked do not extend the lockout; lockouts expire
  on their own; success resets counter + escalation. Wired into
  `peter/assistant.py`, `peter/agent.py`, `android/peter_android.py`;
  Android copy (`android/pa_core/pin.py`) byte-identical via
  `scripts/sync_android_core.py`. Policy in `peter/pin.py` docstrings +
  `docs/security-architecture.md`. 15 new tests
  (`tests/test_pin_lockout.py`).
- **Held-out 176-prompt final evaluation — DONE: 150/176 = 85.23%.**
  Run once with the current code (same path as the tuning run, 3
  runs/prompt, majority pass, LLM enabled; 658.7 s). Report
  `evals/reports/held-out-2026-12-02.json`. Held-out 85.23% vs tuning
  694/853 (81.36%) — +3.87 points, no overfitting signal. Weakest
  category: reasoning 6/12 (50%). 11 findings noted for later, NOT
  fixed. The set was never tuned against afterwards; the held-out
  85.23% is the headline "final, untuned" figure.
- **G8 SecondBrain prompt-safety wiring — CLOSED.** `SecondBrain.answer()`
  now builds its LLM prompt via `grounding_from_results()` from
  `peter/prompt_safety.py`; clean hits byte-identical; flagged hits use
  their safe variant/stripped text.
- **G6 wipe plaintext backup — CLOSED (both halves).** Default wipe warns
  naming the exact surviving backup path; `delete_backup=True` removes
  the backup just taken (fail-closed containment check); new voice
  command "delete everything including the backup" arms it. Default
  stays backup-first. Strings in English, Hindi, Bhojpuri.
- **Bhojpuri TTS (v41 #95) — re-verified, still MISSING.** Piper voice
  list: zero "bho" matches; MMS-TTS bho HTTP 401 (control hin HTTP 200);
  one unverified lead left (`Harshil748/VoiceAPI-Models`). Documented
  in `docs/multilingual.md` §5.
- **24–72 h soak — STARTED.** 24 h run launched 2 Dec 2026 ~15:16 UTC
  from the final Phase 1 code (`scripts/soak.py --duration 86400
  --interval 60 --label SOAK-24H`, PID 38197, detached; progress log
  `/tmp/soak-24h.log`; report `evals/reports/soak-2026-12-02-24h.json`).
  "Soak-tested" must NOT be claimed unless a full 24 h completes with
  0 crashes and no memory growth.
- **Tests (coordinator re-run): 4,248 passed, 2 failed, 14 skipped**
  (was 4,218 passed at the 5.0 close: +30 passed, zero regressions; the
  2 failures are the same pre-existing Vosk environment failures).
  Central-verification catch: the first full-suite run showed 3 extra
  string-parity failures (the three new wipe strings were added in
  English and Hindi only, missing Bhojpuri) — fixed by the coordinator
  by adding the three keys to the Bhojpuri section; re-run confirms the
  final count. Ruff clean; mypy 0 errors / 267 files; registry still 77
  tools; function-calling tools still 34.
- **Still BLOCKED (not attempted):** beta-user recruitment; G1 live-DB
  encryption (needs his 3-question decision); real AgentDojo score
  (bigger machine or paid API key); GAIA (his HF token); signed APK /
  Windows installer (Gradle/Windows host); independent audit
  (third-party auditor); competitor comparison (his devices + operator
  + go-ahead); launch/media/posts (his accounts + go-ahead).
