# ADR 0002: On-device model first, cloud only with opt-in

- Status: Accepted (Phase 1, F1.17)
- Date: 2026-11-30

## Context

Peter answers free-form questions through a pipeline: DuckDuckGo, then a
local llama.cpp model, then Gemini (cloud). The local model is the only one
that never sends the user's words anywhere, but it can be slow or missing;
the cloud is faster but needs the user's key and sends data off-device.

## Decision

- The local model is always preferred; Gemini is last, off by default, and
  only runs with the user's key stored on their device.
- All providers are reached through `peter/providers.py`: bounded retries
  with exponential backoff, a circuit breaker after repeated failures, and
  a secondary-provider fallback. `health_status()` reports both providers.
- The GBNF grammar (`peter/gbnf.py`) constrains the local model to tool
  calls Peter knows, generated from the same registry as the router.

## Consequences

- A dead provider never stalls a turn: the breaker skips it for a cooldown
  and the secondary answers.
- No cloud model is ever used without the user's key + opt-in (standing
  project rule).
