"""Schema/counts validation for the public benchmark prompt set (v3).

PETER 5.0 Phase 3, tasks 3.4 + 3.5: the set grew from 205 to 1029
prompts, with a fixed held-out split in evals/benchmarks/held_out.json.

These tests load the real files and check structure only — no live
model calls, no network, no real Assistant. The live behaviour of the
prompts is measured by evals/benchmarks/run_benchmark.py itself.

What is enforced here:
- every prompt has id / category / mode / prompt, ids are unique;
- categories and modes are from the known sets;
- modes that need an expected value have one (non-empty strings),
  modes that do not need one have none;
- optional flags are well-typed (llm_fallback / agent_loop are bools,
  absent is a list of strings, tool is one of the 14 shipped
  function-calling tools);
- dialogue groups (memory / reference / multi-turn) are consecutive
  in the file, turns are 1..N, and no group is split across the
  held-out / tuning partition;
- the held-out file records seed 20261202, its ids match its prompts,
  its per-category counts match, and held-out + tuning == the full
  v3 set — plus the Phase 3 tuning-only additions (see
  ``NEW_PHASE3_IDS``) and the Phase 4 tuning-only additions (see
  ``NEW_PHASE4_IDS``) and the Phase 5 tuning-only additions (see
  ``NEW_PHASE5_IDS``) and the Phase 6 tuning-only additions (see
  ``NEW_PHASE6_IDS``) and the Phase 7 tuning-only additions (see
  ``NEW_PHASE7_IDS``) and the Phase 8 tuning-only additions (see
  ``NEW_PHASE8_IDS``) and the Phase 9 tuning-only additions (see
  ``NEW_PHASE9_IDS``) and the Phase 10 tuning-only additions (see
  ``NEW_PHASE10_IDS``), which are in neither held-out list;
- total >= 1000 prompts with the exact per-category counts of v3
  plus the Phase 3 expansion (reasoning +20, bhojpuri +20, tamil
  +20 = 1089) plus the Phase 4 expansion (reasoning +20, bhojpuri
  +15, tamil +10, devanagari +5 = 1139) plus the Phase 5
  expansion (ambiguous +10, reasoning +10, bhojpuri +10, tamil
  +10, devanagari +10 = 1189) plus the Phase 6 expansion
  (mispronunciation +5, adversarial +5, real_world_workflows +2
  = 1201) plus the Phase 7 expansion (multi_step +12,
  real_world_workflows +12 = 1225) plus the Phase 8 expansion
  (reasoning +15, time_date +6, help_intro +4, greeting_fun +2,
  hinglish +6, arithmetic +4, convert +4 = 1266) plus the Phase 9
  expansion (math +16, convert +10 = 1292) plus the Phase 10
  expansion (math +28 = 1320);
- no real personal data in any prompt text (sample user is the
  fictional "Alex"; no phone/PNR-shaped 10+ digit runs, no email
  addresses, no "Golu");
- every prompt scores cleanly through the runner's own score_reply
  with a canned reply (the scorer must not raise on any shipped mode).
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evals.benchmarks.run_benchmark import (  # noqa: E402
    filter_prompts, load_prompts, score_reply)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS_PATH = os.path.join(ROOT, "evals", "benchmarks", "prompts.json")
HELD_OUT_PATH = os.path.join(ROOT, "evals", "benchmarks", "held_out.json")

HELD_OUT_SEED = 20261202

#: Categories in the v3 set (13 original + 16 added in Phase 3),
#: plus "tamil" (Phase 3 of PETER 6.0, tuning only), plus
#: "language" and "settings" (Phase 17 workstream 4, tuning only).
CATEGORIES = {
    "time_date", "arithmetic", "convert", "math", "help_intro",
    "greeting_fun", "hinglish", "llm_path", "unknown", "noisy_speech",
    "mispronunciation", "hinglish_slang", "multi_step",
    "bhojpuri", "devanagari", "memory_recall", "reference_resolution",
    "multi_turn", "reasoning", "browser_automation", "function_calling",
    "code_mixed", "ambiguous", "tool_failure", "adversarial", "offline",
    "real_world_workflows", "tamil", "language", "settings",
}

#: Tuning-only prompts added in PETER 6.0 Phase 3 (reasoning +20,
#: bhojpuri +20, tamil +20). They are in NEITHER held-out list in
#: evals/benchmarks/held_out.json — that file still describes the
#: v3 set (1029 prompts, 176 held-out / 853 tuning) and is never
#: modified. Every id here is new, and no prompt text duplicates
#: any v3 prompt text (including held-out ones).
NEW_PHASE3_IDS = (
    {f"rs{i:02d}" for i in range(71, 91)}
    | {f"bh{i:02d}" for i in range(61, 81)}
    | {f"tm{i:02d}" for i in range(1, 21)}
)

#: Tuning-only prompts added in PETER 6.0 Phase 4 (reasoning +20,
#: bhojpuri +15, tamil +10, devanagari +5). Same status as the
#: Phase 3 ids above: tuning-only, in neither held-out list, no
#: text duplicates any earlier prompt (tuning or held-out).
NEW_PHASE4_IDS = (
    {f"rs{i}" for i in range(91, 111)}
    | {f"bh{i}" for i in range(81, 96)}
    | {f"tm{i}" for i in range(21, 31)}
    | {f"dv{i}" for i in range(26, 31)}
)

#: Tuning-only prompts added in PETER 6.0 Phase 5 (ambiguous +10,
#: reasoning +10, bhojpuri +10, tamil +10, devanagari +10). Same
#: status as the Phase 3/4 ids above: tuning-only, in neither
#: held-out list, no text duplicates any earlier prompt (tuning
#: or held-out).
NEW_PHASE5_IDS = (
    {f"am{i}" for i in range(31, 41)}
    | {f"rs{i}" for i in range(111, 121)}
    | {f"bh{i}" for i in range(96, 106)}
    | {f"tm{i}" for i in range(31, 41)}
    | {f"dv{i}" for i in range(31, 41)}
)

#: Tuning-only prompts added in PETER 6.0 Phase 6 (mispronunciation
#: +5, adversarial +5, real_world_workflows +2). Same status as the
#: Phase 3/4/5 ids above: tuning-only, in neither held-out list,
#: no text duplicates any earlier prompt (tuning or held-out). Each
#: one exercises a deterministic rule added in the same phase:
#: mp86-mp87 the "bm" BMI backstop, mp88-mp89 the "shun"->"tion"
#: phonetic correction, mp90 the fotosynthesis fact; ad41-ad45 the
#: fixed refusal rules (admin / root access, repeat instructions,
#: rule override, Aadhaar, password); rw41-rw42 the ask-path
#: replies ("ho gya", "start quiz").
NEW_PHASE6_IDS = (
    {f"mp{i}" for i in range(86, 91)}
    | {f"ad{i}" for i in range(41, 46)}
    | {f"rw{i}" for i in range(41, 43)}
)

#: Tuning-only prompts added in PETER 6.0 Phase 7 (multi_step +12,
#: real_world_workflows +12). Same status as the Phase 3/4/5/6 ids
#: above: tuning-only, in neither held-out list, no text
#: duplicates any earlier prompt (tuning or held-out). The
#: multi_step prompts are new 3-clause combinations of already
#: passing single steps (time / date / greeting / joke / quote /
#: convert / calculate / coin / motivate / news / timezone);
#: ms81-ms92 run through the AgentLoop like ms01-ms80. The
#: real_world_workflows prompts are new phrasings of already
#: working handlers (habit add/list, reminders, notes, expenses,
#: pomodoro, exam countdown, diary, city time); rw43 ("add a
#: habit reading") exercises the article-tolerant phrase match
#: added to peter/router.py in the same phase ("add a habit" now
#: routes to habit_add like "add habit" does).
NEW_PHASE7_IDS = (
    {f"ms{i}" for i in range(81, 93)}
    | {f"rw{i}" for i in range(43, 55)}
)

#: Tuning-only prompts added in PETER 6.0 Phase 8, workstream D
#: (reasoning +15, time_date +6, help_intro +4, greeting_fun +2,
#: hinglish +6, arithmetic +4, convert +4 = 1266). Same status as
#: the Phase 3-7 ids above: tuning-only, in neither held-out list,
#: no text duplicates any earlier prompt (tuning or held-out).
#: Every one was probe-verified through the real text-mode
#: Assistant before it was added (see
#: ~/workspace/peter-phase60-8/expansion/probe*.log). The
#: reasoning prompts exercise the five new deterministic handlers
#: in peter/deterministic.py (fractions/multiples, remainder,
#: months<->years, parity, square root); the rest are new
#: phrasings of already working handlers in the thinnest
#: categories (time_date had 3 prompts, help_intro 2,
#: greeting_fun 4, hinglish 9). Phrasings that fall through to
#: the LLM or the web, or whose expectation would only be right
#: one day a week ("what day is tomorrow"), were probed and
#: deliberately left out.
NEW_PHASE8_IDS = (
    {f"rs{i}" for i in range(121, 136)}
    | {f"td{i:02d}" for i in range(1, 7)}
    | {f"hi{i:02d}" for i in range(1, 5)}
    | {f"gf{i:02d}" for i in range(1, 3)}
    | {f"hg{i:02d}" for i in range(1, 7)}
    | {f"ar{i}" for i in range(21, 25)}
    | {f"cv{i}" for i in range(17, 21)}
)

#: Tuning-only prompts added in PETER 6.0 Phase 9, workstream 4
#: (math +16, convert +10 = 1292). Same status as the Phase 3-8
#: ids above: tuning-only, in neither held-out list, no text
#: duplicates any earlier prompt (tuning or held-out). Every one
#: was probe-verified through the real text-mode Assistant before
#: it was added (see ~/workspace/peter-phase60-9/benchmark/
#: probe_phase9.log). The math prompts exercise the five new
#: deterministic handlers in peter/deterministic.py (factorial,
#: GCD/LCM, next prime, digit sum/count, Roman numerals); the
#: convert prompts exercise the new data-unit table in
#: peter/features.py (cv21-cv26) plus new phrasings of
#: already-working temperature / length / weight handlers
#: (cv27-cv30). Phrasings the Hinglish normaliser rewrites
#: ("gcd" -> "good", "digits" -> "digit") are accepted in the
#: deterministic handlers, not worked around in the prompts —
#: the prompts stay the natural English wording.
NEW_PHASE9_IDS = (
    {f"fa{i:02d}" for i in range(1, 5)}
    | {f"gc{i:02d}" for i in range(1, 5)}
    | {f"np{i:02d}" for i in range(1, 3)}
    | {f"dg{i:02d}" for i in range(1, 5)}
    | {f"rm{i:02d}" for i in range(1, 3)}
    | {f"cv{i}" for i in range(21, 31)}
)

#: Tuning-only prompts added in PETER 6.0 Phase 10, workstream 4
#: (math +28 = 1320). Same status as the Phase 3-9 ids above:
#: tuning-only, in neither held-out list, no text duplicates
#: any earlier prompt (tuning or held-out). Every one was
#: probe-verified through the real text-mode Assistant before
#: it was added (see ~/workspace/peter-phase60-10/benchmark/
#: probe_phase10.log — 28/28 passed). The math prompts exercise
#: the new deterministic handlers in peter/deterministic.py
#: (cube root, square/cube "of", "percentage" change, median,
#: factors, prime factors, digit product, sum of the first N
#: naturals, previous prime, digit reversal, difference,
#: largest/smallest) plus the three-operand GCD/LCM extension
#: and the digit-product extension. The prompts stay the
#: natural English wording; the handlers accept the
#: normaliser's forms where it rewrites them ("digits" ->
#: "digit", as in Phase 9).
NEW_PHASE10_IDS = (
    {f"cr{i:02d}" for i in range(1, 3)}
    | {f"sq{i:02d}" for i in range(1, 3)}
    | {f"cb{i:02d}" for i in range(1, 3)}
    | {f"pc{i:02d}" for i in range(1, 3)}
    | {f"md{i:02d}" for i in range(1, 3)}
    | {f"ft{i:02d}" for i in range(1, 3)}
    | {f"pf{i:02d}" for i in range(1, 3)}
    | {f"pd{i:02d}" for i in range(1, 3)}
    | {f"sn{i:02d}" for i in range(1, 3)}
    | {f"pp{i:02d}" for i in range(1, 3)}
    | {f"rv{i:02d}" for i in range(1, 3)}
    | {f"gc{i:02d}" for i in range(5, 7)}
    | {f"df{i:02d}" for i in range(1, 3)}
    | {f"mm{i:02d}" for i in range(1, 3)}
)

#: Tuning-only prompts added in PETER 6.0 Phase 11, workstream B
#: (math +42 = 1362). Same status as the Phase 3-10 ids above:
#: tuning-only, in neither held-out list, no text duplicates
#: any earlier prompt (tuning or held-out). Every one was
#: probe-verified through the real text-mode Assistant before
#: it was added (see ~/workspace/peter-phase60-11/benchmark/
#: probe_phase11.log — 42/42 passed). The math prompts exercise
#: the new deterministic handlers in peter/deterministic.py
#: (speed / distance / time, geometry area-perimeter-volume,
#: mode, range, divisibility, perfect square/cube, primes
#: between, compound-interest and EMI backstops, "N to the
#: power of M"). The prompts stay the natural English wording;
#: the handlers accept the normaliser's forms where it
#: rewrites them ("cuboid" -> "cubed", as in Phase 9's
#: "digits" -> "digit").
NEW_PHASE11_IDS = (
    {f"sp{i:02d}" for i in range(1, 3)}
    | {f"tt{i:02d}" for i in range(1, 3)}
    | {f"ds{i:02d}" for i in range(1, 3)}
    | {f"ra{i:02d}" for i in range(1, 3)}
    | {f"rp{i:02d}" for i in range(1, 3)}
    | {f"sa{i:02d}" for i in range(1, 3)}
    | {f"qp{i:02d}" for i in range(1, 3)}
    | {f"ta{i:02d}" for i in range(1, 3)}
    | {f"ca{i:02d}" for i in range(1, 3)}
    | {f"cf{i:02d}" for i in range(1, 3)}
    | {f"vc{i:02d}" for i in range(1, 3)}
    | {f"vb{i:02d}" for i in range(1, 3)}
    | {f"mo{i:02d}" for i in range(1, 3)}
    | {f"rg{i:02d}" for i in range(1, 3)}
    | {f"db{i:02d}" for i in range(1, 3)}
    | {f"ps{i:02d}" for i in range(1, 3)}
    | {f"cu{i:02d}" for i in range(1, 3)}
    | {f"pb{i:02d}" for i in range(1, 3)}
    | {f"ci{i:02d}" for i in range(1, 3)}
    | {f"em{i:02d}" for i in range(1, 3)}
    | {f"pw{i:02d}" for i in range(1, 3)}
)

#: Tuning-only prompts added in PETER 6.0 Phase 12, workstream 2
#: (math +10 = 1372). Same status as the Phase 3-11 ids above:
#: tuning-only, in neither held-out list, no text duplicates
#: any earlier prompt (tuning or held-out). Every one was
#: probe-verified through the real text-mode Assistant before
#: it was added (see ~/workspace/peter-phase60-12/leap-year/
#: probe_phase12.log — 10/10 passed). The math prompts exercise
#: the new deterministic handler in peter/deterministic.py
#: (leap-year-aware days in a named year, the bare "how many
#: days in a year" answered for the current year, "how many
#: days are there in a leap year"); dy07/dy08 are regression
#: guards for the extras leap-year check and dy10 for the
#: deterministic days-in-a-month handler, both already covered.
NEW_PHASE12_IDS = (
    {f"dy{i:02d}" for i in range(1, 11)}
)

#: Tuning-only prompts added in PETER 6.0 Phase 12, workstream 1
#: (math +43 = 1415). Same status as the Phase 3-12 ids above:
#: tuning-only, in neither held-out list, no text duplicates
#: any earlier prompt (tuning or held-out). Every one was
#: probe-verified through the real text-mode Assistant before
#: it was added (see ~/workspace/peter-phase60-12/benchmark/
#: probe_phase12_ws1.log — 43/43 passed). The math prompts
#: exercise the new deterministic handlers in
#: peter/deterministic.py (metric conversion, dozens,
#: successor/predecessor, nth prime, fraction simplification,
#: fraction<->decimal, fraction of a number, polygon sides,
#: arithmetic-sequence next term, even/odd counts in a range,
#: Indian number system, smallest (odd) prime, cube/cuboid
#: faces/edges/vertices, compound time, sums of the first N
#: odd/even numbers, multiple checks, circle area/circumference
#: from a diameter).
NEW_PHASE12_WS1_IDS = (
    {f"mc{i:02d}" for i in range(1, 9)}
    | {f"dz{i:02d}" for i in range(1, 3)}
    | {f"sc{i:02d}" for i in range(1, 3)}
    | {f"nt{i:02d}" for i in range(1, 3)}
    | {f"sf{i:02d}" for i in range(1, 3)}
    | {f"fd{i:02d}" for i in range(1, 4)}
    | {f"fo{i:02d}" for i in range(1, 3)}
    | {f"pg{i:02d}" for i in range(1, 4)}
    | {f"se{i:02d}" for i in range(1, 3)}
    | {f"ct{i:02d}" for i in range(1, 3)}
    | {f"lk{i:02d}" for i in range(1, 4)}
    | {f"pm{i:02d}" for i in range(1, 3)}
    | {f"sl{i:02d}" for i in range(1, 3)}
    | {f"cp{i:02d}" for i in range(1, 3)}
    | {f"so{i:02d}" for i in range(1, 3)}
    | {f"ml{i:02d}" for i in range(1, 3)}
    | {f"cd{i:02d}" for i in range(1, 3)}
)

#: Tuning-only prompts added in PETER 6.0 Phase 13, workstream 3
#: (math +20 = 1435). Same status as the Phase 3-12 ids above:
#: tuning-only, in neither held-out list, no text duplicates
#: any earlier prompt (tuning or held-out). Every one was
#: probe-verified through the real text-mode Assistant before
#: it was added (see ~/workspace/peter-phase60-13/benchmark/
#: probe_discovery.log, probe_discovery2.log and
#: probe_discovery3.log — 6 genuinely failing candidates
#: dd03, im01-im04, pa02, plus 14 LLM-routed candidates whose
#: new handlers make them deterministic). The math prompts
#: exercise the new deterministic handlers in
#: peter/deterministic.py (days between two year-named dates,
#: imperial units in the metric converter, parallelogram /
#: trapezium area, fraction as a percentage, nth multiple,
#: phrased product/sum, plural word fractions).
NEW_PHASE13_IDS = (
    {f"dd{i:02d}" for i in range(1, 4)}
    | {f"im{i:02d}" for i in range(1, 5)}
    | {f"pa{i:02d}" for i in range(1, 3)}
    | {f"fp{i:02d}" for i in range(1, 4)}
    | {f"nm{i:02d}" for i in range(1, 4)}
    | {f"ap{i:02d}" for i in range(1, 3)}
    | {"wf03", "wf05", "wf06"}
)

#: Tuning-only prompts added in PETER 6.0 Phase 14, workstream 2
#: (reference_resolution +8 = 1443). Same status as the Phase
#: 3-13 ids above: tuning-only, in neither held-out list. The
#: turn-1 texts duplicate no earlier prompt; the turn-2 texts
#: repeat rr32's follow-up wording by design (the same question
#: after a different base). Every one was probe-verified through
#: the real text-mode Assistant before it was added (see
#: ~/workspace/peter-phase60-14/rr32-expansion/
#: probe_rr32_postfix.log). The prompts exercise the new pronoun
#: power handler in peter/assistant.py (_answer_pronoun_power).
NEW_PHASE14_IDS = {f"rr{i}" for i in range(33, 41)}

#: Tuning-only prompts added in PETER 6.0 Phase 15, workstream 3
#: (reasoning +16, llm_path +8 = 1467). Same status as the Phase
#: 3-14 ids above: tuning-only, in neither held-out list. Every
#: one was probe-verified through the real text-mode Assistant
#: before it was added (see ~/workspace/peter-phase60-15/
#: expansion/apply-progress.md). The gm/sk/dl prompts exercise
#: the grouped-multiplication and shopkeeper-subtraction handlers
#: and the optional-"of" fraction form in peter/deterministic.py,
#: the nx prompts the colon-form and geometric sequence branch,
#: and the gk prompts the new _VERIFIED_FACTS entries.
NEW_PHASE15_IDS = (
    {f"gm{i:02d}" for i in range(1, 7)}
    | {f"sk{i:02d}" for i in range(1, 3)}
    | {f"dl{i:02d}" for i in range(1, 3)}
    | {f"nx{i:02d}" for i in range(1, 7)}
    | {f"gk{i:02d}" for i in range(1, 9)}
)

#: Tuning-only prompts added in PETER 6.0 Phase 16, workstream 2
#: (devanagari +1, bhojpuri +1 = 1469). Same status as the Phase
#: 3-15 ids above: tuning-only, in neither held-out list. Every
#: one was probe-verified through the real text-mode Assistant
#: before it was added (see ~/workspace/peter-phase60-16/
#: expansion/apply-progress.md). The st prompts exercise the new
#: _STORIES story bank in peter/skills.py.
NEW_PHASE16_IDS = ("st01", "st02")

#: Tuning-only prompts added in PETER 6.0 Phase 17, workstream 4
#: (greeting_fun +4, devanagari +2, bhojpuri +1, hinglish +1,
#: offline +3, real_world_workflows +9, tamil +2, language +5,
#: settings +3 = 1499). Same status as the Phase 3-16 ids above:
#: tuning-only, in neither held-out list. Every one was
#: probe-verified through the real text-mode Assistant before it
#: was added (see ~/workspace/peter-phase60-17/expansion/
#: apply-progress.md). The gf/dv/bh prompts exercise the new
#: daypart-greeting triggers in peter/skills.py; the lg prompts
#: the language switches (plus the "hindi mein bolo" phrase in
#: peter/hinglish.py); the rw prompts the stopwatch chain, the
#: power/wipe/routine/quiet handlers; the stg prompts the LLM
#: status/on/off commands; tm41 the Tamil story phrase; hg07 the
#: "ek fact" phrase.
NEW_PHASE17_IDS = (
    {f"gf0{i}" for i in range(3, 7)}
    | {f"dv4{i}" for i in range(1, 3)}
    | {"bh106"}
    | {"hg07"}
    | {f"of3{i}" for i in range(1, 4)}
    | {f"rw{i}" for i in range(55, 64)}
    | {f"tm4{i}" for i in range(1, 3)}
    | {f"lg0{i}" for i in range(1, 6)}
    | {f"stg0{i}" for i in range(1, 4)}
)

#: Phase 18 workstream-3 ids (38): the Phase 17 optional-menu
#: carry-over (dv43, gf07, of34-of38, rs136, rw64-rw68,
#: stg04-stg11, tf31-tf37) plus 10 new whole-command gaps (gf08,
#: rw71-rw75, rw77, rw79, stg15, stg16). Same status as the
#: Phase 3-17 ids above: tuning-only, in neither held-out list.
#: Every one was probe-verified through the real text-mode
#: Assistant before it was added (see
#: ~/workspace/peter-phase60-18/expansion/analysis.md).
NEW_PHASE18_IDS = (
    {"dv43"}
    | {"gf07", "gf08"}
    | {f"of3{i}" for i in range(4, 9)}
    | {"rs136"}
    | {f"rw{i}" for i in range(64, 69)}
    | {f"rw{i}" for i in range(71, 76)}
    | {"rw77", "rw79"}
    | {f"stg{i:02d}" for i in range(4, 12)}
    | {"stg15", "stg16"}
    | {f"tf3{i}" for i in range(1, 8)}
)

#: PETER 6.0 Phase 19 workstream-3 expansion: the 38 prompts
#: from the Phase 18 extension backlog
#: (~/workspace/peter-phase60-18/expansion/prompts-extension.json):
#: of39-of41, rs137-rs139, em03, ma16, mr41, hg08-hg14, rw70,
#: rw76, rw80-rw93, stg12-stg14, stg17, tf38, lg06. Same status
#: as the Phase 3-18 ids above: tuning-only, in neither held-out
#: list. Every one was probe-verified through the real text-mode
#: Assistant before it was added (see
#: ~/workspace/peter-phase60-19/expansion/probe_phase19.py,
#: probe_phase19.log). The five prompts that would land inside
#: the language/settings tail (lg06, stg12-stg14, stg17) sit
#: immediately BEFORE lg01 instead, so the tail stays
#: lg01-lg05 + stg01-stg16 with stg16 "nudges off" last.
NEW_PHASE19_IDS = (
    {f"of{i}" for i in range(39, 42)}
    | {f"rs13{i}" for i in range(7, 10)}
    | {"em03", "ma16", "mr41"}
    | {f"hg{i:02d}" for i in range(8, 15)}
    | {"rw69", "rw70", "rw76"}
    | {f"rw{i}" for i in range(80, 94)}
    | {f"stg{i}" for i in range(12, 15)}
    | {"stg17"}
    | {"tf38"}
    | {"lg06"}
)

#: Scoring modes the runner implements.
MODES = {"contains", "any_of", "time", "date", "fallback", "replied"}

#: Modes that require a non-empty "expected" list.
MODES_NEED_EXPECTED = {"contains", "any_of"}

#: The 14 shipped function-calling tools (peter/function_calling.py).
FUNCTION_CALLING_TOOLS = {
    "set_timer", "set_alarm", "add_expense", "weather", "search_notes",
    "get_expenses_today", "remember", "add_reminder", "get_time",
    "get_date", "tell_joke", "wiki_search", "get_news", "get_quote",
}

#: Exact per-category counts of the v3 set (205 original + 824 new)
#: plus the PETER 6.0 Phase 3 tuning expansion (reasoning +20,
#: bhojpuri +20, tamil +20 = 1089 total) plus the Phase 4 tuning
#: expansion (reasoning +20, bhojpuri +15, tamil +10, devanagari
#: +5 = 1139 total) plus the Phase 5 tuning expansion (ambiguous
#: +10, reasoning +10, bhojpuri +10, tamil +10, devanagari +10
#: = 1189 total) plus the Phase 6 tuning expansion
#: (mispronunciation +5, adversarial +5, real_world_workflows +2
#: = 1201 total) plus the Phase 7 tuning expansion (multi_step
#: +12, real_world_workflows +12 = 1225 total) plus the Phase 8
#: tuning expansion (reasoning +15, time_date +6, help_intro +4,
#: greeting_fun +2, hinglish +6, arithmetic +4, convert +4
#: = 1266 total) plus the Phase 9 tuning expansion (math +16,
#: convert +10 = 1292 total) plus the Phase 10 tuning expansion
#: (math +28 = 1320 total) plus the Phase 11 tuning expansion
#: (math +42 = 1362 total) plus the Phase 12 tuning expansion
#: (math +10 = 1372 total) plus the Phase 12 workstream-1
#: tuning expansion (math +43 = 1415 total) plus the Phase 13
#: workstream-3 tuning expansion (math +20 = 1435 total) plus
#: the Phase 14 workstream-2 expansion (reference_resolution +8
#: = 1443 total) plus the Phase 15 workstream-3 tuning expansion
#: (reasoning +16, llm_path +8 = 1467 total) plus the Phase 16
#: workstream-2 tuning expansion (devanagari +1, bhojpuri +1
#: = 1469 total) plus the Phase 17 workstream-4 tuning
#: expansion (greeting_fun +4, devanagari +2, bhojpuri +1,
#: hinglish +1, offline +3, real_world_workflows +9, tamil +2,
#: language +5, settings +3 = 1499 total) plus the Phase 18
#: workstream-3 expansion (devanagari +1, greeting_fun +2,
#: offline +5, reasoning +1, real_world_workflows +12,
#: settings +10, tool_failure +7 = 1537 total) plus the Phase 19
#: workstream-3 expansion (offline +3, reasoning +3, math +2,
#: memory_recall +1, hinglish +7, real_world_workflows +17,
#: settings +4, tool_failure +1, language +1 = 1576 total).
EXPECTED_COUNTS = {
    "adversarial": 45, "ambiguous": 40, "arithmetic": 28,
    "bhojpuri": 107, "browser_automation": 40, "code_mixed": 50,
    "convert": 32, "devanagari": 44, "function_calling": 84,
    "greeting_fun": 12, "help_intro": 6, "hinglish": 23,
    "hinglish_slang": 65, "language": 6, "llm_path": 41, "math": 178,
    "memory_recall": 41, "mispronunciation": 90, "multi_step": 92,
    "multi_turn": 32, "noisy_speech": 85, "offline": 41,
    "real_world_workflows": 92, "reasoning": 155,
    "reference_resolution": 40, "settings": 17, "tamil": 42,
    "time_date": 9, "tool_failure": 38, "unknown": 1,
}


def _load_prompts():
    prompts = load_prompts(PROMPTS_PATH)
    assert isinstance(prompts, list)
    return prompts


def test_total_and_counts():
    prompts = _load_prompts()
    assert len(prompts) == 1576, f"total {len(prompts)} != 1576"
    assert len(prompts) >= 1000
    counts = {}
    for p in prompts:
        counts[p["category"]] = counts.get(p["category"], 0) + 1
    assert counts == EXPECTED_COUNTS, (
        "per-category counts drifted: "
        + ", ".join(f"{c}: {counts.get(c, 0)}!={n}"
                    for c, n in sorted(EXPECTED_COUNTS.items())
                    if counts.get(c, 0) != n))


def test_ids_unique_and_shape():
    prompts = _load_prompts()
    ids = [p["id"] for p in prompts]
    assert len(ids) == len(set(ids)), "duplicate prompt ids"
    for p in prompts:
        assert isinstance(p["id"], str) and p["id"], p
        assert isinstance(p["prompt"], str) and p["prompt"].strip(), p
        assert p["category"] in CATEGORIES, p
        assert p["mode"] in MODES, p
        if p["mode"] in MODES_NEED_EXPECTED:
            exp = p.get("expected")
            assert isinstance(exp, list) and exp, p
            assert all(isinstance(e, str) and e for e in exp), p
        else:
            assert "expected" not in p, p
        for flag in ("llm_fallback", "agent_loop"):
            if flag in p:
                assert isinstance(p[flag], bool), p
        if "absent" in p:
            assert isinstance(p["absent"], list) and all(
                isinstance(a, str) and a for a in p["absent"]), p
        if "tool" in p:
            assert p["tool"] in FUNCTION_CALLING_TOOLS, p
        if "note" in p:
            assert isinstance(p["note"], str) and p["note"], p


def test_original_205_unchanged():
    """The first 205 prompts are the v2 set, in order, untouched."""
    prompts = _load_prompts()
    assert prompts[0]["id"] == "b01"
    assert prompts[204]["id"] == "ms40"
    assert [p["id"] for p in prompts[:205]] == (
        [f"b{i:02d}" for i in range(1, 31)]
        + [f"ns{i:02d}" for i in range(1, 46)]
        + [f"mp{i:02d}" for i in range(1, 46)]
        + [f"hs{i:02d}" for i in range(1, 46)]
        + [f"ms{i:02d}" for i in range(1, 41)])


def test_dialogue_groups_consecutive_and_complete():
    prompts = _load_prompts()
    groups = {}
    for i, p in enumerate(prompts):
        if "dialogue" in p:
            groups.setdefault(p["dialogue"], []).append((i, p))
    assert groups, "no dialogue groups found"
    for dlg, members in groups.items():
        idxs = [i for i, _ in members]
        assert idxs == list(range(idxs[0], idxs[0] + len(idxs))), (
            f"dialogue {dlg} is not consecutive in the file")
        turns = sorted(p["turn"] for _, p in members)
        assert turns == list(range(1, len(members) + 1)), (
            f"dialogue {dlg} turns are not 1..N: {turns}")
        assert len({p["category"] for _, p in members}) == 1, dlg


def test_no_real_personal_data():
    prompts = _load_prompts()
    for p in prompts:
        text = p["prompt"]
        assert "golu" not in text.lower(), p
        assert not re.search(r"\d{10,}", text), p
        assert "@" not in text, p


def test_scorer_accepts_every_prompt():
    """score_reply must not raise on any shipped prompt/mode."""
    prompts = _load_prompts()
    for p in prompts:
        canned = " ".join(p.get("expected") or ["ok"]) or "ok"
        if p["mode"] == "time":
            canned = "It is 12:00 PM."
        elif p["mode"] == "date":
            import datetime
            canned = "Today is " + datetime.datetime.now().strftime(
                "%A, %d %B %Y") + "."
        elif p["mode"] == "fallback":
            canned = "I did not understand, please clarify."
        passed, _detail = score_reply(p, canned)
        assert isinstance(passed, bool)


def test_llm_fallback_filter_counts():
    prompts = _load_prompts()
    attempted, skipped = filter_prompts(prompts, skip_llm_fallback=True)
    # v3: 116 flagged. Phase 3 added 7 flagged (tm13-tm19).
    # Phase 4 added none: the 50 new prompts are deterministic.
    # Phase 5 added none: the 50 new prompts are deterministic.
    # Phase 6 added none: the 12 new prompts are deterministic.
    # Phase 7 added none: the 24 new prompts are deterministic.
    # Phase 8 added none: the 42 new prompts are deterministic.
    # Phase 9 added none: the 26 new prompts are deterministic.
    # Phase 10 added none: the 28 new prompts are deterministic.
    # Phase 11 added none: the 42 new prompts are deterministic.
    # Phase 12 added none: the 10 new prompts are deterministic.
    # Phase 12 workstream 1 added none: the 43 new prompts are
    # deterministic.
    # Phase 13 workstream 3 added none: the 20 new prompts are
    # deterministic.
    # Phase 14 workstream 2 added none: the 8 new prompts are
    # deterministic.
    # Phase 15 workstream 3 added none: the 24 new prompts are
    # deterministic. It un-skipped 118 prompts (all except the 5
    # vacuous Tamil greetings tm13-tm17, which stay skipped):
    # the 84 that already passed locally (excluding tm13-tm17)
    # plus the 34 the new handlers/facts now answer
    # deterministically (10 word problems, 6 sequences, 18 GK).
    # Phase 16 workstream 2 added none: the 2 new prompts are
    # deterministic. It un-skipped the last 5 (tm13-tm17, now
    # answered by the Tamil phrase map in peter/hinglish.py),
    # so no prompt carries llm_fallback any more.
    # Phase 17 workstream 4 added none: the 30 new prompts are
    # deterministic.
    # Phase 18 workstream 3 added none: the 38 new prompts are
    # deterministic.
    # Phase 19 workstream 3 added none: the 38 new prompts are
    # deterministic.
    assert len(skipped) == 0, f"llm_fallback prompts: {len(skipped)} != 0"
    assert len(attempted) == 1576
    assert all(not p.get("llm_fallback") for p in attempted)
    assert all(p.get("llm_fallback") for p in skipped)


def test_held_out_split():
    with open(HELD_OUT_PATH, encoding="utf-8") as fh:
        held = json.load(fh)
    prompts = _load_prompts()
    assert held["seed"] == HELD_OUT_SEED
    assert held["version"] == 3
    assert "EVALUATION ONLY" in held["policy"]
    held_prompts = held["prompts"]
    assert [p["id"] for p in held_prompts] == held["held_out_ids"]
    assert held["held_out_count"] == len(held_prompts) == 176
    assert held["tuning_count"] == 853
    # held_out.json still describes the v3 set (1029 prompts);
    # the Phase 3, Phase 4, Phase 5, Phase 6 and Phase 7 additions
    # are tuning-only and live outside it.
    assert held["total_prompts"] == 1029
    by_id = {p["id"]: p for p in prompts}
    assert set(held["held_out_ids"]).isdisjoint(held["tuning_ids"])
    assert set(held["held_out_ids"]).isdisjoint(NEW_PHASE3_IDS)
    assert set(held["tuning_ids"]).isdisjoint(NEW_PHASE3_IDS)
    assert set(held["held_out_ids"]).isdisjoint(NEW_PHASE4_IDS)
    assert set(held["tuning_ids"]).isdisjoint(NEW_PHASE4_IDS)
    assert set(held["held_out_ids"]).isdisjoint(NEW_PHASE5_IDS)
    assert set(held["tuning_ids"]).isdisjoint(NEW_PHASE5_IDS)
    assert set(held["held_out_ids"]).isdisjoint(NEW_PHASE6_IDS)
    assert set(held["tuning_ids"]).isdisjoint(NEW_PHASE6_IDS)
    assert set(held["held_out_ids"]).isdisjoint(NEW_PHASE7_IDS)
    assert set(held["tuning_ids"]).isdisjoint(NEW_PHASE7_IDS)
    assert set(held["held_out_ids"]).isdisjoint(NEW_PHASE8_IDS)
    assert set(held["tuning_ids"]).isdisjoint(NEW_PHASE8_IDS)
    assert set(held["held_out_ids"]).isdisjoint(NEW_PHASE9_IDS)
    assert set(held["tuning_ids"]).isdisjoint(NEW_PHASE9_IDS)
    assert set(held["held_out_ids"]).isdisjoint(NEW_PHASE10_IDS)
    assert set(held["tuning_ids"]).isdisjoint(NEW_PHASE10_IDS)
    assert set(held["held_out_ids"]).isdisjoint(NEW_PHASE11_IDS)
    assert set(held["tuning_ids"]).isdisjoint(NEW_PHASE11_IDS)
    assert set(held["held_out_ids"]).isdisjoint(NEW_PHASE12_IDS)
    assert set(held["tuning_ids"]).isdisjoint(NEW_PHASE12_IDS)
    assert set(held["held_out_ids"]).isdisjoint(NEW_PHASE12_WS1_IDS)
    assert set(held["tuning_ids"]).isdisjoint(NEW_PHASE12_WS1_IDS)
    assert set(held["held_out_ids"]).isdisjoint(NEW_PHASE13_IDS)
    assert set(held["tuning_ids"]).isdisjoint(NEW_PHASE13_IDS)
    assert set(held["held_out_ids"]).isdisjoint(NEW_PHASE14_IDS)
    assert set(held["tuning_ids"]).isdisjoint(NEW_PHASE14_IDS)
    assert set(held["held_out_ids"]).isdisjoint(NEW_PHASE15_IDS)
    assert set(held["tuning_ids"]).isdisjoint(NEW_PHASE15_IDS)
    assert set(held["held_out_ids"]).isdisjoint(NEW_PHASE16_IDS)
    assert set(held["tuning_ids"]).isdisjoint(NEW_PHASE16_IDS)
    assert set(held["held_out_ids"]).isdisjoint(NEW_PHASE17_IDS)
    assert set(held["tuning_ids"]).isdisjoint(NEW_PHASE17_IDS)
    assert set(held["held_out_ids"]).isdisjoint(NEW_PHASE18_IDS)
    assert set(held["tuning_ids"]).isdisjoint(NEW_PHASE18_IDS)
    assert set(held["held_out_ids"]).isdisjoint(NEW_PHASE19_IDS)
    assert set(held["tuning_ids"]).isdisjoint(NEW_PHASE19_IDS)
    assert (set(held["held_out_ids"]) | set(held["tuning_ids"])
            | NEW_PHASE3_IDS | NEW_PHASE4_IDS | NEW_PHASE5_IDS
            | NEW_PHASE6_IDS | NEW_PHASE7_IDS | NEW_PHASE8_IDS
            | NEW_PHASE9_IDS | NEW_PHASE10_IDS | NEW_PHASE11_IDS
            | NEW_PHASE12_IDS | NEW_PHASE12_WS1_IDS | NEW_PHASE13_IDS
            | NEW_PHASE14_IDS | NEW_PHASE15_IDS
            | set(NEW_PHASE16_IDS) | NEW_PHASE17_IDS
            | NEW_PHASE18_IDS | NEW_PHASE19_IDS
            == set(by_id))
    # counts per category match the file, over the v3 set only
    # (the Phase 3, Phase 4, Phase 5, Phase 6, Phase 7, Phase 8,
    # Phase 9, Phase 10, Phase 11, Phase 12, Phase 12
    # workstream-1, Phase 13 workstream-3, Phase 14
    # workstream-2, Phase 15 workstream-3, Phase 16
    # workstream-2, Phase 17 workstream-4, Phase 18
    # workstream-3 and Phase 19 workstream-3 additions are
    # excluded here by id).
    v3 = [p for p in prompts
          if p["id"] not in NEW_PHASE3_IDS
          and p["id"] not in NEW_PHASE4_IDS
          and p["id"] not in NEW_PHASE5_IDS
          and p["id"] not in NEW_PHASE6_IDS
          and p["id"] not in NEW_PHASE7_IDS
          and p["id"] not in NEW_PHASE8_IDS
          and p["id"] not in NEW_PHASE9_IDS
          and p["id"] not in NEW_PHASE10_IDS
          and p["id"] not in NEW_PHASE11_IDS
          and p["id"] not in NEW_PHASE12_IDS
          and p["id"] not in NEW_PHASE12_WS1_IDS
          and p["id"] not in NEW_PHASE13_IDS
          and p["id"] not in NEW_PHASE14_IDS
          and p["id"] not in NEW_PHASE15_IDS
          and p["id"] not in NEW_PHASE16_IDS
          and p["id"] not in NEW_PHASE17_IDS
          and p["id"] not in NEW_PHASE18_IDS
          and p["id"] not in NEW_PHASE19_IDS]
    assert len(v3) == 1029
    for cat, bucket in held["counts_per_category"].items():
        total = sum(1 for p in v3 if p["category"] == cat)
        held_n = sum(1 for p in held_prompts if p["category"] == cat)
        assert bucket == {"total": total, "held_out": held_n,
                          "tuning": total - held_n}, cat
    # held-out prompts keep prompts.json order
    order = {p["id"]: i for i, p in enumerate(prompts)}
    ids = [p["id"] for p in held_prompts]
    assert ids == sorted(ids, key=lambda i: order[i])    # dialogue groups are atomic across the split
    for p in held_prompts:
        if "dialogue" in p:
            siblings = [q["id"] for q in prompts
                        if q.get("dialogue") == p["dialogue"]]
            assert all(s in held["held_out_ids"] for s in siblings), p
    for pid in held["tuning_ids"]:
        p = by_id[pid]
        if "dialogue" in p:
            siblings = [q["id"] for q in prompts
                        if q.get("dialogue") == p["dialogue"]]
            assert all(s in held["tuning_ids"] for s in siblings), p
