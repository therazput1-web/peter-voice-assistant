# Piper licence review — PETER 6.0 Phase 6

- **Status:** research + recommendation only. No code, licence file, or
  `LICENSE` text was changed.
- **Date:** 9 December 2026
- **Scope:** Piper TTS (`piper-tts`) as used by PETER, a public MIT-licensed
  repo (`github.com/therazput1-web/peter-voice-assistant`), distributed as
  source, a signed Android APK, and a Windows portable ZIP / installer.
- **This is not legal advice.** It is a research summary with sources so the
  user can decide, and a lawyer should be consulted before any bundling or
  relicensing decision.

## TL;DR

- Piper's maintained codebase moved from the archived MIT repo
  `rhasspy/piper` to `OHF-Voice/piper1-gpl`, which is **GPL-3.0-or-later**.
  The licence change is recorded in that repo's own 1.3.0 changelog entry
  ("Change license to GPLv3"). It did **not** happen in November 2026 —
  that is when the change surfaced for PETER; the move itself dates to
  2025 (see §1).
- **PETER does not distribute Piper at all today** (verified, §3): `piper-tts`
  is a commented-out, opt-in line in every requirements file; the import is
  lazy and in-process only when the user has installed Piper themselves;
  no Piper code, binary, or voice model is vendored, bundled in the APK,
  or installed by the Windows installer.
- Because GPL obligations trigger on **conveyance** (distribution), not on
  use, PETER's current distribution is **not** caught by Piper's GPL — but
  the margin is exactly one decision wide: the moment PETER bundles,
  auto-installs, or ships Piper (or a Piper voice) with its own code, the
  FSF's position is that the whole conveyed work must be GPL-licensed.
- **Recommendation: keep Piper as an optional, user-installed dependency
  (Option A, §6)**, with five guardrails, and do **not** bundle Piper or
  any voice model. The user decision needed is in §7.
- Secondary finding: PETER's default English Piper voice,
  `en_US-lessac-medium`, is trained on the Lessac Blizzard 2013 corpus,
  whose licence limits use to "research and exploration of speech
  technologies" and excludes commercial use. That bites only if voices
  are ever redistributed — but it is a second, independent reason never
  to bundle voices.

## 1. What changed, and when

### 1.1 The move, from primary sources

| Event | Evidence |
|---|---|
| Original repo `rhasspy/piper` (created 2023-01-10) is a **public archive**, licence **MIT**, and its README is one line: "Development has moved: https://github.com/OHF-Voice/piper1-gpl" | GitHub repo page for `rhasspy/piper`, read 9 Dec 2026 |
| Successor repo `OHF-Voice/piper1-gpl` (created 2025-03-28) is public, not archived, licence **GNU General Public License v3.0 (GPL-3.0)** | GitHub repo page for `OHF-Voice/piper1-gpl`, read 9 Dec 2026 |
| Its `CHANGELOG.md`, 1.3.0 entry: "Moved development to OHF-Voice org … Embed espeak-ng directly instead of using separate `piper-phonemize` library … **Change license to GPLv3**" | `OHF-Voice/piper1-gpl` `CHANGELOG.md` §1.3.0, read 9 Dec 2026 |
| The PyPI package `piper-tts` 1.8.0 (the version installed in PETER's test venv) declares `License: GPL-3.0-or-later`, home page `http://github.com/OHF-voice/piper1-gpl`, and ships the full GPL-3.0 text as `licenses/COPYING` | `pip show piper-tts` + installed package metadata, verified locally 9 Dec 2026 (see §1.3) |
| `piper-tts` 1.9.0 released 3 December 2026; renames the importable package from `piper` to `piper_tts` (`import piper` still works with a `DeprecationWarning`, removed in 2.0) | `OHF-Voice/piper1-gpl` `CHANGELOG.md` §1.9.0 (primary) + release date from secondary guides (see Sources) |

### 1.2 Correction to the task brief

The brief said Piper "moved MIT → GPL-3.0-or-later (Nov 2026)". That
date is wrong as a description of the licence change:

- The old MIT code was **not relicensed**. It stays MIT, archived and
  read-only. A new maintained codebase under the Open Home Foundation is
  GPL-3.0, because it embeds espeak-ng (itself GPL) directly.
- The successor repo was created 2025-03-28 and the old repo was archived
  in October 2025. November 2026 is when secondary guides and PETER's
  own review caught up with the change — not when the licence changed.
- Practical consequence: anyone installing `piper-tts` today gets the
  GPL-3.0-or-later code. There is no maintained MIT Piper to fall back
  to; the only MIT Piper is the frozen, archived `rhasspy/piper`.

### 1.3 What the installed package actually contains (verified locally)

Test venv `/home/hatch/workspace/peter-test-venv`, 9 Dec 2026:

- `piper-tts` **1.8.0**, `License: GPL-3.0-or-later`, `Requires:
  onnxruntime, pathvalidate`.
- It **bundles espeak-ng**: `piper/espeakbridge.so` (540,616 bytes) and
  `piper/espeak-ng-data/` (~20 MB). This is why the package is GPL: the
  README says Piper "embeds espeak-ng for phonemization".
- It ships the GPL-3.0 text (`piper_tts-1.8.0.dist-info/licenses/COPYING`,
  verified to start "GNU GENERAL PUBLIC LICENSE / Version 3, 29 June
  2007") and a second licence file
  `licenses/LICENSE.g2pW-Apache-2.0` (for the Chinese g2pW component).
- The `piper` package directory is the code PETER imports
  (`from piper import PiperVoice`).

## 2. What GPL-3.0-or-later requires

Quotations below are from the GPL-3.0 text (Version 3, 29 June 2007),
via the openSUSE mirror of the licence text, read 9 Dec 2026. Section
numbers are the licence's own.

### 2.1 Use without distribution is free

- §2: "You may make, run and propagate covered works **that you do not
  convey, without conditions** so long as your license otherwise remains
  in force." Running Piper on your own machine needs nothing from anyone.
- §0: "Mere interaction with a user through a computer network, with no
  transfer of a copy, is not conveying."
- §2: "This License explicitly affirms your unlimited permission to run
  the unmodified Program. The output from running a covered work is
  covered by this License only if the output, given its content,
  constitutes a covered work." (Spoken audio output is not a covered
  work.)

### 2.2 Conveying verbatim copies (§4)

You may convey verbatim copies provided you "conspicuously and
appropriately publish on each copy an appropriate copyright notice;
keep intact all notices stating that this License … [applies]; keep
intact all notices of the absence of any warranty; and give all
recipients a copy of this License along with the Program."

### 2.3 Conveying modified versions / combined works (§5)

- §5(c): "**You must license the entire work, as a whole, under this
  License** to anyone who comes into possession of a copy. This License
  will therefore apply, along with any applicable section 7 additional
  terms, to the whole of the work, and all its parts, regardless of how
  they are packaged."
- §5, last paragraph (the "aggregate" exception): "A compilation of a
  covered work with other separate and independent works, which are not
  by their nature extensions of the covered work, and which are not
  combined with it such as to form a larger program … is called an
  'aggregate' … **Inclusion of a covered work in an aggregate does not
  cause this License to apply to the other parts of the aggregate.**"
  Whether two programs form "a larger program" or a mere aggregate is
  the contested question in §2.4.

### 2.4 Conveying non-source forms (§6) — the binary-distribution rules

If you convey a covered work in object-code form, you must also convey
the machine-readable **Corresponding Source** under the GPL, in one of
the ways §6(a)–(e) allow — e.g. §6(d): "offering access from a
designated place (gratis or for a charge), and offer equivalent access
to the Corresponding Source in the same way through the same place at
no further charge", with clear directions next to the object code
saying where to find it. §6 also contains the "User Product" /
Installation Information requirement (anti-tivoisation): for a consumer
product, recipients must get the information needed to install and run
modified versions. That clause matters for a **signed APK on a phone**
(see §4.2).

"Corresponding Source" (§1) is "all the source code needed to generate,
install, and (for an executable work) run the object code and to modify
the work", and it expressly "**includes … the source code for shared
libraries and dynamically linked subprograms that the work is
specifically designed to require, such as by intimate data communication
or control flow between those subprograms and other parts of the work.**"

### 2.5 The FSF's position on linking (and its limits)

- The FSF GPL FAQ states that if a program uses GPL-covered facilities
  through bindings, "the interpreted program that uses them must be
  released in a GPL-compatible way", and that "if you choose to use
  GPL'd Perl modules or Java classes in your program, you must release
  the program in a GPL-compatible way, regardless of the license used
  in the Perl or Java interpreter". The FSF's position is that linking
  (static or dynamic) to a GPL library makes the combination a single
  work that must be GPL when distributed.
- **Uncertainty, stated plainly:** the FSF FAQ is the licensor's
  interpretation, not a court ruling. Whether dynamic linking creates a
  derivative work has never been settled by a US court, and respected
  lawyers disagree. Companies generally treat the FSF reading as the
  risk to avoid rather than as decided law. This review follows that
  cautious approach: it assumes the FSF reading for any distribution
  decision, and marks where that assumption drives the conclusion.

### 2.6 "GPL-3.0-or-later" vs "GPL-3.0"

The package declares **GPL-3.0-or-later**: recipients may use it under
GPL-3.0 or any later version the FSF publishes. That is strictly more
permissive than GPL-3.0-only for downstream users, and it means a
future GPL-4.0 (if one ever appears) could apply at a recipient's
option. It does not change anything PETER must do today.

## 3. How PETER actually uses Piper (verified in the working copy)

Working copy: `~/workspace/github-projects/jarvis-voice-assistant/`
(NOT a git repo). All findings below were verified by reading the
files, not assumed.

### 3.1 Piper is an optional, user-installed, opt-in dependency — nothing more

| Fact | Evidence |
|---|---|
| `piper-tts` is **commented out** in every requirements file | `requirements.txt:52-54`: `# Optional: natural Hindi voice (v3.3.0, --tts piper). Needs the one-time` / `# voice download (~63 MB, see README) + espeak-ng for phonemes:` / `# piper-tts`. Identical commented-out lines at `android/requirements.txt:38-40` and `installer/windows/staging/requirements.txt:41-43`. |
| Piper is **not** a dependency in `pyproject.toml` (no match) and not in the `Dockerfile` / `docker-compose.yml` (no match). | Grep over both files, 9 Dec 2026. |
| The default TTS engine is **not** Piper | `peter/config.py:109-111`: `# TTS engine preference: "auto" (pyttsx3, then fallbacks) or "piper"` / `tts_engine: str = "auto"`. Piper speaks only when the user picks `--tts piper` or says "piper voice". |
| The import is **lazy, inside a function, and guarded** — PETER runs fine without Piper installed | `peter/piper_tts.py`: `_import_piper_classes()` tries `from piper_tts import PiperVoice, SynthesisConfig` (1.9.x) first, falling back to `from piper import …` (1.8.x); used inside `PiperSpeaker.__init__` and `_synth_config` (migrated 9 Dec 2026, PETER 6.0 Phase 7). `evals/latency/measure_latency.py` uses the same try-`piper_tts`-then-`piper` pattern. `peter/speech.py:410`: `from .piper_tts import PiperSpeaker` (inside `_piper_speaker`); `peter/voice/tts.py:89`: same lazy pattern. `android/peter_android.py:1431-1436`: the Android mirror's `PiperSpeaker.__init__` uses the same try-`piper_tts`-then-`piper` pattern (migrated 9 Dec 2026, PETER 6.0 Phase 7) — `from piper_tts import PiperVoice` first, falling back to `from piper import PiperVoice` for older installs. There is **no** top-level `import piper` anywhere in `peter/`, `android/`, `main.py`, `peter.py`, or `scripts/`. |
| Missing Piper degrades gracefully, with a warning, to the normal voice | `peter/speech.py:425-443` (`_speak_piper`: returns False, logs "Piper voice is not available (no package or model)", caller falls back); `peter/speech.py:565-569` (Piper-first branch, falls back on failure); `peter/voice/tts.py:104-111` (returns engine `"none"` when Piper is absent). |
| Tests **skip honestly** when Piper is absent | `tests/voice/test_p4_voices.py:34-38`: `_needs_piper()` skips with `"piper-tts not installed; cannot synthesise"` / `"Piper Hindi voice not present"`. |
| Voice models are **downloaded by the user, never in the repo** | `peter/piper_tts.py` module docstring: "The model file is never in the repo — the user downloads it once (see README)"; search order `PETER_PIPER_VOICE` env var → `~/.peter/piper/` → `models/piper/` in the project. `models/piper/` **does not exist** in the working copy; `models/` contains only `hey-peter.onnx` (hotword model) and `hey-peter.onnx.b64`. `docs/getting-started.md:274`: "Natural Hindi voice (Piper) | `pip install piper-tts`, `pkg install espeak-ng`; download `hi_IN-pratham-medium` voice (~63 MB) to `~/.peter/piper/` | Run with `--tts piper` …". |

### 3.2 Nothing of Piper's is vendored, bundled, or shipped

| Check | Result |
|---|---|
| Piper voice models (`.onnx`) in the repo | **None.** The only `.onnx` files are hotword/embedding models (`models/hey-peter.onnx`, `android-app/app/src/main/assets/*.onnx`) — not Piper voices. |
| Piper code/binary in the repo | **None.** The only files matching `*piper*` are PETER's own wrapper `peter/piper_tts.py` (plus its copies in `build/lib/` and `installer/windows/staging/`, which are PETER's code, not Piper's). |
| Piper in the Android Gradle app | **None.** Grep for `piper` across `android-app/` (excluding `build/` and `.gradle`) returns nothing — no Gradle dependency, no bundled library, no voice asset. |
| Piper in the Windows installer | **Not installed by it.** `installer/windows/build_installer.py:94-155` stages `requirements-install.txt` as a filtered copy of `requirements.txt` and runs `pip install -r requirements-install.txt`; since `piper-tts` is commented out there, the installer never installs it. No `piper` match in `build_installer.py`, `peter-setup.iss`, `peter.iss`, or the installer README/BUILD.md. |
| Piper in the portable ZIP | **Only PETER's wrapper.** `unzip -l installer/windows/Peter-5.0.0-portable.zip` matches `piper` only at `peter/piper_tts.py`. |
| PETER's own licence | `LICENSE`: **MIT License, Copyright (c) 2026 Golu Kumar**. No Piper licence notice or third-party attribution for Piper exists anywhere in the repo (README/docs grep, 9 Dec 2026). |

### 3.3 The one tight-coupling fact that matters

When Piper *is* installed and selected, PETER calls it **in-process**:
`PiperSpeaker` holds a `PiperVoice` object and calls
`self._voice.synthesize(text, syn_config=...)` in the same Python
process (`peter/piper_tts.py`, `_synthesize_plain` / `synthesize_ssml`).
That is intimate data communication and control flow with a GPL
library — exactly the coupling §1 of the GPL names in its
"Corresponding Source" definition. It does **not** matter while PETER
does not convey Piper (see §4), but it is the reason the "keep as-is"
option must never silently become "bundle Piper".

## 4. Implications for each PETER distribution channel

### 4.1 (a) Public GitHub repo (source distribution)

- **Current state: no GPL trigger.** The repo contains no Piper code,
  binary, or voice model, and does not install Piper. Publishing MIT
  source that *can* import an optional GPL library the user installs
  separately is not conveying the GPL work. The repo's docs telling
  users to run `pip install piper-tts` themselves is a direction to a
  third party, not conveyance of Piper by PETER.
- **What would change it:** uncommenting `piper-tts` in
  `requirements.txt` (so a clone's normal setup installs GPL code as
  part of PETER), vendoring Piper source, or committing a voice model.
  Any of those would mean PETER is conveying GPL-covered code alongside
  its own MIT code, and on the FSF reading (§2.5) the conveyed
  combination would have to be licensed GPL-compatible as a whole
  (§5(c)) — i.e. PETER's MIT licence could not stand for that
  distribution as-is.
- **Uncertainty:** whether a court would treat "PETER's source, which
  is specifically designed to import Piper" as a derivative work even
  without conveying Piper. The FSF says the combination is a combined
  work; no US court has settled dynamic linking. The conservative
  reading adopted here is: no conveyance, no obligation — but do not
  test the boundary by adding any step that hands the user Piper.

### 4.2 (b) Signed APK (~117 MB, Gradle-built)

- **Current state: no GPL exposure at all.** The APK contains no Piper
  code, library, or voice (verified §3.2). The Android Python layer
  mirrors the same lazy, user-installed pattern
  (`android/peter_android.py:1420-1436`).
- **If Piper were ever added to the APK:** this is the highest-risk
  channel. Conveying GPL object code in an APK triggers §6
  (Corresponding Source must be offered alongside the APK) **and** the
  §6 "User Product" Installation Information duty: recipients must be
  able to install and run modified versions of the GPL code on the
  device. A signed, locked-down APK distribution would have to solve
  that, not just ship source. Do not add Piper to the APK without a
  separate compliance plan and legal advice.

### 4.3 (c) Portable ZIP / Windows installer

- **Current state: no GPL trigger.** The installer only runs `pip
  install -r requirements-install.txt`, a copy of `requirements.txt`
  where `piper-tts` is commented out, so it never fetches or ships
  Piper. The portable ZIP ships only PETER's own wrapper
  (`peter/piper_tts.py`).
- **If the installer auto-installed `piper-tts`:** that would be PETER's
  installer fetching and installing GPL code for the user as part of
  PETER's own setup. The cautious reading is that this counts as
  conveying Piper (§6 duties: ship the GPL text, offer Corresponding
  Source, keep notices). **Uncertain:** some would argue the user is
  downloading it from PyPI themselves via pip. Do not rely on that
  argument — if Piper is ever wanted in the installer, treat it as
  conveyance and do the §4/§6 compliance steps, or keep it a manual
  user step as it is today.

### 4.4 (d) Does the copyleft reach PETER's own code?

- **Today: no**, because PETER does not convey Piper. GPL obligations
  attach to conveying a covered work, and to works "based on" it that
  you convey. PETER's MIT code, distributed alone, is not a work based
  on Piper — Piper is an optional runtime peer the user may or may not
  install.
- **If PETER conveyed Piper with its code (bundled binary, uncommented
  requirement, shipped wheel): yes, on the FSF reading.** The in-process
  import (§3.3) is the strongest form of coupling: PETER is "specifically
  designed to require" the Piper library, with intimate data
  communication. §5(c) would then require licensing "the entire work,
  as a whole" under the GPL. The "aggregate" exception would not save
  it, because the two are combined "such as to form a larger program",
  not merely shipped on the same medium.
- **The clean escape hatch is architectural, not legal:** if Piper ran
  as a **separate process** (e.g. Piper's own `http_server`, which
  `piper1-gpl` ships, spoken to over HTTP), the two programs
  communicate at arm's length like separate programs. The FSF treats
  separate programs communicating through pipes/sockets/CLI as
  separate works, not a combined program. That is Option B (§6).
  It is not needed today, but it is the correct design if Piper ever
  has to be shipped with PETER.
- **What is known vs uncertain:** Known — no conveyance today, so no
  obligation today; the FSF's stated position on in-process linking;
  the §6 duties if object code is ever conveyed. Uncertain — whether a
  court would agree with the FSF on dynamic linking; whether an
  installer that runs `pip install piper-tts` counts as conveying;
  whether the "aggregate" exception could cover a ZIP containing both.
  All three uncertainties point the same way: don't bundle, don't
  auto-install.

## 5. Voice models are a separate licensing layer

Piper's engine licence and its voice-model licences are different
things. From `OHF-Voice/piper1-gpl` `docs/LICENSING.md` (read
9 Dec 2026):

- "The Piper **engine** is GPL-3.0-or-later."
- "The Piper project makes **no license grant of its own over voice
  models** … Whatever rights you have in a voice come from that voice's
  training data and from the person who trained it."
- "Each voice ships a `MODEL_CARD`. The `License` line on it names the
  license of **that voice's own dataset only** — not the datasets of
  any voice it was fine-tuned from." Most voices are fine-tuned from
  another voice, so "you have to walk the chain" to see every dataset
  licence in it.
- "Shipping `.onnx` files to end users is redistribution, not just
  use … If you repackage Piper voices … carry the `MODEL_CARD` with
  each voice."
- "**The lessac base voice:** `en_US-lessac-medium` was trained on the
  Lessac Blizzard 2013 corpus, whose license limits use to 'research
  and exploration of speech technologies' and excludes commercial use
  of the resulting synthesis."

Consequences for PETER:

- PETER's default English Piper voice is `en_US-lessac-medium`
  (`peter/piper_tts.py` `VOICE_NAMES["en"]`). Its dataset licence
  excludes commercial use. PETER is a non-commercial personal project
  and does not redistribute the voice, so this does not bite today —
  but it is a second, independent reason never to bundle or ship that
  voice file.
- The Hindi voice `hi_IN-pratham-medium` and the Marathi / Bengali /
  Tamil voices PETER names were **not** individually checked in this
  review: each has its own `MODEL_CARD` and fine-tuning chain, and
  retrained voices keep their old names, so "check the `MODEL_CARD` of
  the copy you actually have" (LICENSING.md). Before any voice is ever
  redistributed, its chain must be walked. This is an open check, not
  a finding.
- Replacement base voices exist (`nl_BE-rdh-medium`, CC0;
  `en_US-hifi_tts_92-medium`, CC BY 4.0, which "carries an attribution
  requirement into every voice fine-tuned from it"). If a voice is ever
  needed for redistribution, prefer a voice whose whole chain is
  permissive — the project's "Commercial use" page lists those.

## 6. Options

| # | Option | What it means | Pros | Cons |
|---|---|---|---|---|
| **A** | **Keep as-is: Piper stays an optional, user-installed dependency** (recommended) | Nothing changes in distribution. `piper-tts` stays commented out; users who want the Hindi voice install it themselves; docs gain a short licence note. | Zero GPL exposure in any current channel; no code change; keeps the natural Hindi voice available. | Users must install Piper manually (already true today); the in-process coupling stays, so bundling later is still off-limits without re-review. |
| B | Isolate Piper behind its own process (HTTP server) | PETER talks to `piper.http_server` over HTTP instead of importing `piper` in-process; the server can be user-installed or shipped separately. | Weakest copyleft coupling (arm's-length IPC); could later ship a Piper server alongside PETER with far less risk. | Real engineering work (new transport, latency, lifecycle, phone support); still needs a compliance note if the server is ever shipped with PETER. Only worth doing if bundling becomes a goal. |
| C | Replace Piper with a permissively licensed TTS | e.g. evaluate another offline engine under MIT/Apache-2.0. | Removes the GPL question entirely. | No evaluated replacement exists in this review; Hindi voice quality is the reason Piper was chosen, and replacements may be worse, heavier (phone: 6 GB RAM), or carry their own voice-licence problems. Do not pick one without an eval. |
| D | Relicence PETER to GPL-3.0-or-later | Change PETER's own `LICENSE` from MIT to GPL-3.0-or-later, then Piper may be bundled. | Allows bundling Piper and shipping a one-click voice experience. | Irreversible in spirit (existing MIT copies stay MIT; the project would fork its licence); kills permissive reuse; needs the copyright holder's (the user's) explicit decision; still needs §6 compliance (Corresponding Source, notices) for binaries. |
| E | Vendor the old MIT `rhasspy/piper` code | Use the frozen archived MIT codebase instead of `piper-tts`. | Keeps an MIT engine. | Archived, unmaintained since 2025, no security or voice updates, no `piper_tts` fixes, and the old code does not embed espeak-ng the same way — a dead end. Not recommended. |

## 7. Recommendation and the decision the user must make

**Recommended: Option A — keep Piper as an optional, user-installed
dependency, with these five guardrails:**

1. **Keep `piper-tts` commented out** in `requirements.txt`,
   `android/requirements.txt`, and the installer staging copy. Never
   uncomment it, vendor the wheel, or ship a voice `.onnx` without a
   fresh licence review.
2. **Keep the lazy import.** PETER must keep working with Piper
   absent, and must never auto-install it.
3. **Add a short licence note** (docs-only, no code change): in the
   README / `docs/getting-started.md` next to the Piper install
   instructions, state that `piper-tts` is GPL-3.0-or-later, that
   PETER does not ship it, and that each voice model has its own
   dataset licence (link the Piper `LICENSING.md`). Also note the
   lessac restriction on the default English voice.
4. **Migrate the import before Piper 2.0** (separate code workstream,
   not this review): `piper-tts` 1.9.0 renamed the package to
   `piper_tts`; `from piper import PiperVoice` raises a
   `DeprecationWarning` and "will be removed in 2.0"
   (`CHANGELOG.md` §1.9.0). Before the migration PETER imported
   `piper` at `peter/piper_tts.py:705,734` and
   `android/peter_android.py:1479` (line numbers as of the review).
   Move to `from piper_tts import …` with a fallback while 1.8.0 is
   still in use. This is a compatibility fix, not a licence fix — but
   it is on the same release stream and will break PETER if missed.
   **DONE 9 Dec 2026 (PETER 6.0 Phase 7, Piper workstream):**
   `peter/piper_tts.py` gained `_import_piper_classes()` (tries
   `piper_tts` first, falls back to legacy `piper`), used by
   `PiperSpeaker.__init__` and `_synth_config`;
   `evals/latency/measure_latency.py` uses the same pattern.
   Verified with `piper-tts` 1.9.0 installed in the test venv
   (123 passed + 1 honest skip across the Piper test files, same as
   on 1.8.0) and the 1.8.x fallback verified by the pre-upgrade run
   plus a stub-module check. `android/peter_android.py:1431-1436` is
   migrated too (PETER 6.0 Phase 7, same try-`piper_tts`-then-`piper`
   pattern in the Android mirror's `PiperSpeaker.__init__`); verified
   9 Dec 2026 — the migration is now complete on both sides.
5. **Before any voice is ever redistributed**, walk its `MODEL_CARD`
   chain and confirm the whole chain permits the intended use
   (especially `en_US-lessac-medium`: research-only, no commercial use).

**The exact decision the user must make:**

> Approve **Option A + the five guardrails** (no code or licence change
> to PETER; only the short docs note in guardrail 3), **or** choose
> Option B, C, or D instead. If the user ever wants a one-click Hindi
> voice (Piper bundled in the installer/APK), that is Option D
> (relicence PETER to GPL-3.0-or-later) or Option B (separate-process
> server) — both need a fresh decision and, for D, legal advice.
> Also decide whether the `piper` → `piper_tts` import migration
> (guardrail 4) should be scheduled as its own workstream.

## 8. Uncertainties (kept open deliberately)

- Whether a court would accept the FSF's position that in-process
  dynamic linking makes a combined work (never settled in the US).
- Whether an installer running `pip install piper-tts` counts as
  conveying Piper.
- Whether the "aggregate" exception could cover a ZIP/installer
  containing both PETER and Piper.
- The licence chains of `hi_IN-pratham-medium`, `mr_IN-google-medium`,
  `bn_BD-google-medium`, and `ta_IN-rasa_female-medium` (not checked;
  only `en_US-lessac-medium` is documented in §5).
- The exact release date of `piper-tts` 1.3.0 (the changelog entry
  carries no date); the 1.9.0 release date (3 Dec 2026) and the 1.8.0
  date (4 Sep 2026) come from secondary guides, not from a primary
  release page read in this review.

## Sources (all accessed 9 Dec 2026)

Primary (read directly):

1. `OHF-Voice/piper1-gpl` GitHub repo page — licence: GNU General
   Public License v3.0 (GPL-3.0); created 2025-03-28; 10 releases.
   <https://github.com/OHF-Voice/piper1-gpl>
2. `rhasspy/piper` GitHub repo page — public archive, licence MIT,
   README: "Development has moved:
   https://github.com/OHF-Voice/piper1-gpl".
   <https://github.com/rhasspy/piper>
3. `OHF-Voice/piper1-gpl` `CHANGELOG.md` — §1.3.0 ("Change license to
   GPLv3", "Embed espeak-ng directly…") and §1.9.0 (package renamed
   `piper` → `piper_tts`, `import piper` deprecated, removed in 2.0).
   <https://github.com/OHF-Voice/piper1-gpl/blob/main/CHANGELOG.md>
4. `OHF-Voice/piper1-gpl` `docs/LICENSING.md` — engine GPL-3.0-or-later;
   no project grant over voice models; `MODEL_CARD` rules; lessac
   restriction; redistribution guidance.
   <https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/LICENSING.md>
5. GNU General Public License v3, 29 June 2007 — §§0, 1, 2, 4, 5, 6
   (openSUSE mirror of the licence text).
   <https://en.opensuse.org/GPLv3>
6. Installed `piper-tts` 1.8.0 package metadata in
   `/home/hatch/workspace/peter-test-venv` — `License:
   GPL-3.0-or-later`; bundled `espeakbridge.so` + `espeak-ng-data/`;
   shipped `licenses/COPYING` (GPL-3.0 text, verified) and
   `licenses/LICENSE.g2pW-Apache-2.0`.

Secondary (used only for dates and the FSF FAQ wording):

7. FSF, "Frequently Asked Questions about the GNU GPL" — interpreted
   programs using GPL facilities through bindings "must be released in
   a GPL-compatible way".
   <https://ftp.gwdg.de/pub/gnu/www/savannah-checkouts/gnu/www/licenses/gpl-faq.html>
8. AssemblyAI, "Best free TTS APIs and open-source text-to-speech
   models (2026)" — Piper moved to a GPL-3.0 codebase; `piper-tts`
   1.8.0; repo moved to `OHF-Voice/piper1-gpl`.
   <https://www.assemblyai.com/blog/free-open-source-text-to-speech>
9. DIY Lab Hub, "Piper TTS: Local Text-to-Speech on Raspberry Pi and
   PC" — old repo archived October 2025; `piper-tts` 1.9.0 released
   3 December 2026.
   <https://diylabhub.com/piper-tts/>
10. Cyberax, "Piper: text-to-speech (TTS)" — licence corrected from MIT
    to GPL-3.0; v1.8.0 (2026-09-04) latest release at time of writing.
    <https://cyberax.com/ai-playbook/models/piper>

PETER working-copy sources (all verified by reading the files,
9 Dec 2026): `requirements.txt:52-54`,
`android/requirements.txt:38-40`,
`installer/windows/staging/requirements.txt:41-43`,
`peter/piper_tts.py` (module docstring; `:41, 43`),
`peter/speech.py:394-443, 565-569`, `peter/voice/tts.py:82-111`,
`peter/config.py:59-60, 109-111`, `android/peter_android.py:1420-1436`,
`tests/voice/test_p4_voices.py:34-38`, `docs/getting-started.md:274`,
`installer/windows/build_installer.py:94-155`, `LICENSE` (MIT).
