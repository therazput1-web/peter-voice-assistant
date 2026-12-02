# Independent security audit — brief for a third-party auditor

**Status: BRIEF READY — AUDIT ITSELF BLOCKED.** This document is the scope,
methodology, and deliverables a third-party auditor would need. No auditor
has been engaged, no audit has happened, and nothing in this brief is an
audit finding. Engaging the auditor is the user's decision and action;
Muse must not hire, contact, or pay an auditor on the user's behalf.

**Repository:** https://github.com/therazput1-web/peter-voice-assistant.git
**Version in scope:** 5.0.0 (`pyproject.toml` version `5.0.0`; public repo)
**Date of this brief:** 2 December 2026
**Roadmap item:** 4.4 (BLOCKED — needs a third-party auditor; user engages)

## 1. Why an independent audit is needed

Everything security-related in this repository so far is a
**self-assessment**. `PETER_50_SECURITY_REPORT.md` says so explicitly:
the architecture doc is a self-assessment, not an audit. The author of
the code also wrote the tests and the security claims about it. An
independent audit is the only way to know whether the controls actually
hold against an adversary who is not the author. Until it happens, every
security statement about PETER must keep the qualifier "self-assessed,
not independently audited".

## 2. What to audit (in scope)

The auditor gets read access to the repository at the pinned version
above (a tagged commit or a recorded commit hash — the user or maintainer
supplies the exact hash when engaging; the audit report must name it).
The auditor may build and run the code locally and in the Android
(Termux) path, and may write tests. The auditor must **not** weaken, skip,
or work around any confirmation gate, PIN gate, or permission check while
testing — bypasses are findings, not test aids.

### 2.1 PIN gate and authentication

- `peter/pin.py` — PIN hashing (Argon2id/scrypt, salted, versioned,
  constant-time compare), `PinSession` (5-minute timeout), unlock/lock
  behaviour. Is the gate actually enforced on every sensitive path, and
  does it fail closed (deny when state is unclear)?
- **Stated open gap G3 (audit target, not hidden):** no PIN
  brute-force protection — no attempt counting, lockout, or delay;
  failed attempts are recorded in the audit trail but nothing blocks
  guessing. The auditor must measure the practical attack cost (PIN
  space, hash cost, guess rate) and recommend a concrete fix.
- Stated closed item to verify, not assume: G2 — the PIN gate is
  ACTIVE and fail-closed since Phase 6. The auditor must confirm the
  gate is really wired in production paths, not only in tests.

### 2.2 Encrypted memory and data at rest

- `peter/store.py` (`memory_encryption.key` device key, 0600, generation
  and rotation files), `peter/backup.py` (backup/restore, key never
  backed up, assert-guarded), encrypted-memory export/import
  (PBKDF2-HMAC-SHA256, 200k iterations, HMAC verified before import).
- **Stated open gap G1 (audit target):** the live database `peter.db`
  is plaintext SQLite; protection is file permissions only, and
  `PeterStore` never sets an explicit mode on `peter.db`. Encrypting
  the live store needs a user-held key + key-loss story. The auditor
  must assess the realistic exposure (lost/stolen device, backup, file
  access by another app) and the key-management options.
- Accuracy check: the export encryption is **HMAC-SHA256 keystream XOR
  + HMAC tag — never AES**, stdlib-only, no AEAD. The auditor must
  verify the construction is described accurately everywhere and
  assess whether the construction is sound for its use.
- Related stated gaps to verify: G5 (no key backup/export command, by
  design per ADR 0012 — if the device key is lost, encrypted exports
  are unrecoverable); G6 (wipe leaves a plaintext backup in sibling
  `backups/`); G7 (backups are plaintext copies — integrity protected
  by SHA-256 manifest, confidentiality not).

### 2.3 Plugin signing and loading

- `peter/plugins/` — `signing.py` (HMAC-SHA256 signing), `manifest.py`
  (manifest validation), `loader.py`, `sandbox.py`, `marketplace.py`
  (refuses incompatible/unsafe packages, install rollback).
- Verify: install does a full signature check and load a manifest
  check; unsigned plugins warn; strict `require_signed` mode works;
  the whole-package scan actually blocks the importlib-helper bypass
  it was added for (loading `socket` unchallenged); manifest
  allow-list permissions, duplicate/wildcard/path guards hold.
- Stated open items: Ed25519 public-key signing is not shipped (needs
  a key-distribution design); sandboxing is cooperative in-process
  only, not OS-level isolation; the marketplace is local-only by
  design. The auditor must say plainly what an attacker who can get a
  malicious plugin installed can and cannot do.

### 2.4 Link safety (SAFE / SHAK / KHATRA)

- The link check that rates a link SAFE, SHAK, or KHATRA without ever
  opening it (rule-based: http/https, IP host, short links, risky
  TLDs, brand spoofing, OTP/password/urgency/prize signals, plus a
  model verdict). Production paths include `android/pa_core/security.py`
  and the assistant paths that call it; the auditor must locate and
  verify the production path for each surface rather than assuming one
  module.
- Verify: the link is never fetched during the check; a check failure
  fails safe (a link that cannot be assessed is not rated SAFE); the
  rating cannot be tricked into SAFE by URL encoding, redirects, or
  look-alike domains in the test corpus the auditor builds.

### 2.5 Prompt safety and the LLM boundary

- `peter/prompt_safety.py` (prompt-safety consumer) and every place an
  LLM prompt is built from retrieved or user-supplied content.
- **Stated open gap G8 (audit target):** `SecondBrain.answer()`
  (`peter/secondbrain.py`) builds its own LLM prompt from hits and
  does **not** use the prompt-safety consumer. The auditor must attempt
  prompt injection through the SecondBrain path and through grounding
  results, and report what executes.
- Injection defence: ~27 regex patterns, 25/25 flagged in the
  self-eval. The auditor must test with fresh injection samples, not
  only the project's own eval set.

### 2.6 Data handling, logging, and privacy

- What personal data is stored, where (`my_info_private.json` is
  local-only and gitignored — verify it is never committed), and what
  leaves the device (Gemini/network calls, telemetry). Verify the log
  scrubbing (no secrets, OTPs, or personal data in logs) and that
  private files are mode 0600.
- Verify the wipe function actually deletes what it claims to
  (`peter.db` included — a past bug left it behind; the fix must be
  confirmed, not assumed).
- Nmap (`peter/devsec/nmap_scan.py`): three-gate defence (nonce
  confirmation, loopback/RFC1918/link-local only, discovery flags
  only, argv never `shell=True`). Verify the gates hold and that a
  scan cannot be triggered without per-use confirmation.

## 3. Out of scope

- The Telegram bot (`@right876_bot`) and WhatsApp Business bot run in
  separate codebases; they are not in this repo and are not in scope
  unless the user explicitly adds them.
- The Gemini / Google / Meta accounts, API keys, and cloud consoles
  the user operates; the auditor does not get credentials and must not
  ask for them.
- Physical device security of the user's phone beyond what the app
  controls; OS-level Android sandboxing (the app's sandbox claims are
  in scope, the OS's are not).
- Availability, performance, and benchmark accuracy (covered by
  `docs/open-benchmark-package.md` and `docs/performance-latency.md`).
- Penetration testing of the GitHub repository hosting itself or of
  any live deployment the user runs (no live deployment exists).

## 4. Methodology the auditor is asked to follow

1. **Read first:** `SECURITY.md`, `docs/security-architecture.md`,
   `PETER_50_SECURITY_REPORT.md` (the self-assessment — treat its
   claims as hypotheses, not findings), `PETER_50_MASTER_AUDIT.md`
   §6 (the G-gap list), and the ADRs in `docs/adr/`.
2. **Static review** of the in-scope modules, with attention to the
   gaps in §2 and to anything the self-assessment did not mention.
3. **Dynamic testing** against a local build: attempt the attacks in
   §2 (PIN guessing, plugin bypass, injection, link-rating evasion,
   unauthorised scan, data exfiltration via logs/exports/backups).
   Record every attempt, successful or not.
4. **No destructive testing** on the user's real data or accounts.
   All testing uses fictional profiles and test data.
5. **Severity rating:** Critical / High / Medium / Low / Informational,
   with a concrete exploit path or a reason why none exists for each
   finding. A finding without a reproduction is marked unconfirmed.
6. **Retest:** after fixes, the auditor retests each finding and
   records fix status (fixed / partially fixed / not fixed / accepted
   risk, with the acceptor named). The audit is not closed until the
   retest is recorded.

## 5. Deliverables

1. **Audit report** (the auditor's own document): scope and pinned
   commit, methodology, findings with severity and reproduction steps,
   fix recommendations, and an explicit statement of what was **not**
   tested.
2. **Retest report** after fixes: per-finding fix status.
3. **A one-page summary** the maintainer can publish: number of
   findings by severity, what was fixed, what remains open and why.
   No finding is hidden from the summary; accepted risks name the
   acceptor.

## 6. Known open gaps the auditor starts from (do not re-discover silently)

| Gap | What it is | Severity (self-assessed) | Owner |
|---|---|---|---|
| G1 | Live database `peter.db` not encrypted at rest (plaintext SQLite, file permissions only) | High | User (key decision) |
| G3 | No PIN brute-force protection (no attempt counting, lockout, or delay; unlimited guesses) | High | Maintainer |
| G4 | No independent security audit — this brief exists because G4 is open | High | User (engage auditor) |
| G8 | `SecondBrain.answer()` does not use the prompt-safety consumer | Medium | Maintainer |

Other gaps the auditor should confirm rather than assume closed: G5
(no key backup/export, by design), G6 (wipe leaves a plaintext
backup), G7 (plaintext backups), G10 (closed — log scrubbing),
G2 (closed — PIN gate active since Phase 6). G4 closes only when the
audit report and the retest report in §5 both exist.

## 7. Status verdict

**4.4 — BLOCKED.** The brief is ready and the gaps are stated as audit
targets, not hidden. The audit itself needs a third-party auditor, and
only the user engages one. No auditor has been contacted, no date is set,
and no audit finding exists.
