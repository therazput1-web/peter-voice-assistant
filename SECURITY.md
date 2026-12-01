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
- Plugins are **not signed or verified**; the manifest + static
  scan is the whole check. Only install plugins from sources you
  trust, and review the permissions a plugin declares before
  installing it.
