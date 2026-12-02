# Security Policy

## Supported versions

Only the current `4.0.0` line is supported. Older 3.x versions
receive no security fixes — upgrade to the latest release.

## Reporting a vulnerability

**Do not open a public issue for a security vulnerability.**
Instead, open a private report through GitHub's "Report a
vulnerability" button on the repository's Security tab (or email the
maintainer if that is unavailable). Include:

- what the vulnerability is and where it lives (file / endpoint),
- what an attacker would need (local access? a plugin? a network?),
- what it would let them do (read private data? run code? bypass
  the PIN?).

We will acknowledge the report, investigate, and fix it before
disclosing it publicly. Please give us reasonable time to do so and
do not publish details until a fix is released.

## What is in scope

- The PIN gate on sensitive actions (call, SMS send, UPI, expense
  delete) and the confirmation / nonce replay protection.
- The dashboard token gate (`POST /command`, memory management,
  analytics, activity, diagnostics, workflow runs) and the
  fail-closed behaviour when no token is configured.
- The plugin sandbox: a plugin must not be able to read, write or
  fetch anything outside its declared permissions, or register
  tools it did not declare.
- The agent loop's confirmation and idempotency rules for write
  tools, and prompt-injection handling of untrusted text.
- Local data handling: personal data (memory, notes, expenses,
  keys) must stay in local-only files and never be uploaded.

## What is out of scope

- The sandbox is **cooperative, in-process isolation, not OS-level
  isolation**: a plugin runs in Peter's own process. A plugin that
  deliberately abuses Python-level tricks is a known limitation,
  not a vulnerability — see `docs/plugins/developer-guide.md`.
  Do not install plugins from authors you do not trust.
- Social engineering, physical access to an unlocked device, or
  the user choosing to disable the PIN or the confirmation gate.
- Vulnerabilities in third-party dependencies: report those to the
  upstream project, and tell us so we can upgrade the pin.

## Known limitations (honest, by design)

- There has been **no independent security audit** yet (tracker
  1E.4). This policy is the process for getting one arranged.
- Plugins **are signed and verified with HMAC-SHA256** (PETER 4.1,
  Phase 7, item 149; `peter/plugins/signing.py`): a plugin's
  manifest may carry a signature over the manifest plus the SHA-256
  of every plugin file, and a tampered signed plugin is **refused**
  at install time (full check: manifest HMAC + file hashes) and at
  load time (manifest HMAC). The signing key lives in a keyring
  file outside the repo (`~/.peter/plugin-keys.json`, mode 0600),
  created only by the explicit `plugin gen-key` command. What a
  signature does **not** prove: who the author is (`author` is
  free text), or that the plugin is safe — signed plugins go
  through the same manifest, version-range and sandbox checks as
  unsigned ones, and the key is a shared secret (anyone holding
  it can sign), not a public-key identity scheme; Ed25519 is
  future work. An **unsigned** plugin is installable only from
  local, user-curated sources, with a warning — never treated as
  verified — and `plugin install --require-signed` refuses
  unsigned, unverifiable and unknown-key plugins outright. Only
  install plugins from sources you trust, and review the
  permissions a plugin declares before installing it. (An earlier
  version of this policy said plugins were "not signed or
  verified"; that was stale — signing shipped in 4.1 P7 and is
  covered by `tests/test_phase7_plugins.py`.)
