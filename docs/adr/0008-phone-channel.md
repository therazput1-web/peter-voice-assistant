# ADR 0008: Phone features go through the encrypted paired channel

- Status: Accepted (Phase 5, Android Ecosystem)
- Date: 2026-12-01

## Context

Phase 5 added the phone surface (`peter/android/`: pairing,
encrypted sync, clipboard sync, notifications, remote vision,
device health, local calendar) plus the Kotlin app
(`android-app/`), Google Calendar/Drive providers, smart replies,
screen understanding, offline maps, a home-screen widget and a
Quick Settings tile. The phone is the least trusted device in
the system — it leaves the house — so every phone feature needed
the same answer to "which channel, and who approved it?".

## Decision

- One channel: phone features run over the encrypted paired
  channel (pairing + opt-in gates), never over an open local
  endpoint and never through a cloud relay. Notification
  management (dismiss / act-on / reply) runs behind that channel;
  the Kotlin `NotificationListenerService` is three-gate opt-in,
  drops OTP-like content, and nothing leaves the device.
- The Kotlin app stays a thin client over the dashboard server
  (`POST /command`, token-gated). It does not re-implement the
  Termux script — calls, SMS, flashlight, Termux:Widget
  shortcuts and on-device Termux:API access still need the
  script, which stays a first-class runtime (ADR 0004).
- Google providers are real but user-gated: stdlib-only OAuth2,
  read-only Calendar scope, `available()` False until the user
  completes OAuth with their own credentials. No live Google
  call is made, and no fake API call is ever reported as real.
- Fall detection is the exception that proves the rule: it was
  validated on real data (UniMiB SHAR: 0/4,192 falls detected,
  sensitivity 0.0000) and NOT removed, by the parent's decision —
  but it must not be presented as a safety feature. A prototype
  with a published 0% score is honest; a prototype labelled as
  protection would not be.
- Screen understanding reads OCR text + the node tree through
  the existing text brain (NOT pixels — no on-device VLM), and
  form-fill confirms every field (`yes <nonce>`), refusing
  password/payment fields without exception.

## Consequences

- Everything in Phase 5 stays NOT-VERIFIED until a real phone
  runs it (blocked item 128). The code, the tests and the docs
  say that; nothing is marked verified on VM evidence alone.
- Offline maps ship a tile cache (256 MiB cap, LRU, PNG
  validation) with NO offline routing — no routing engine
  exists, and the item stays PARTIAL rather than claiming one.
