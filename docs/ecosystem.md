# Ecosystem evaluation: smart home, wearables, cars, IoT

- Status: **BLOCKED — groundwork only.** No hardware exists, no
  integration code exists, and nothing is built speculatively.
  This document records the permission and safety rules that any
  future integration must satisfy, and what would unblock each
  domain. It is a design record, not a feature.
- Related tracker rows: PETER 5.0 item 6.6; v41 items 165–167
  (smart home, wearables, automotive — all BLOCKED, no code).

## Why groundwork only

Peter is a local-first, single-user assistant. A smart-home,
wearable, car, or IoT integration touches the physical world
(locks, heating, a moving vehicle, health data). Building one
without the hardware to test against would produce untested
claims about physical safety. The v36 study already decided
this explicitly: "Do not build it speculatively" — the
Home Assistant pattern is proven (HA Assist + Peter as a voice
front-end), but there is nothing to control today.

## Rules every future integration must satisfy

These are non-negotiable, in the same way the PIN gate and the
no-unattended-payment rule are non-negotiable for UPI/SMS.

1. **Local only.** The integration talks to a device or hub on
   the local network. No cloud backend, no user accounts, no
   data sent to a vendor cloud. (A cloud backend would
   contradict the privacy story; it was explicitly ruled out.)
2. **Opt-in per device class, per device.** Nothing is enabled
   by discovery alone. The user enables a class (e.g. "lights")
   and then each device, explicitly. Discovery without
   activation must not change any state.
3. **Read-only by default.** Querying state (temperature, lock
   status, battery) is allowed once a device is enabled.
   Changing state requires rule 4.
4. **Explicit confirmation for every physical action.** Any
   action that changes the physical world — unlocking a door,
   opening a garage, changing heating, starting a car, placing
   an emergency call — needs an explicit confirmation in the
   moment (the nonce confirmation flow), plus the PIN gate
   where the action is security-sensitive (unlocking, starting).
   No unattended physical actions, ever.
5. **Voiceprint is never the sole auth.** Voiceprint is a
   layer, not a lock. It never replaces the PIN for a
   security-sensitive physical action, and it never authorises
   one on its own.
6. **Minimum permissions.** The integration requests only the
   permissions its enabled features need, declares them up
   front (same discipline as plugin permission declarations),
   and never asks for location, microphone, or camera access
   beyond the feature that needs it.
7. **Health data stays on the device.** Wearable health data
   (heart rate, fall events, sleep) is processed locally and
   never sent anywhere. No health data in logs, backups, or
   sync payloads.
8. **Fail closed, and say so.** If a device is unreachable, a
   hub is offline, or a confirmation times out, the action is
   refused and Peter says exactly what did not happen. A
   silent failure on a physical action is a safety bug.
9. **No auto-pay, no voice lock.** No integration may move
   money or replace the PIN with a voice check. (Both were
   already ruled out for UPI; the rule extends here.)

## Per-domain notes

### Smart home

- Pattern: local Home Assistant instance; Peter as a voice
  front-end (HA Assist pattern). No vendor cloud account.
- Allowed once enabled: read state; control lights, switches,
  media playback (low-risk, reversible).
- Confirmation + PIN gate: locks, garage doors, alarms,
  heating/cooling set-points, anything that affects physical
  security or safety.
- Never: unlock a door unattended; disarm an alarm without
  confirmation; stream camera or microphone feeds anywhere.
- Unblocks: a real Home Assistant instance + at least one real
  device + the user enabling it.

### Wearables

- No wearable device exists today; phone battery/health
  monitoring is not a wearable integration.
- Allowed once enabled: read on-device health metrics for
  local summaries and nudges; fall detection as a local alert
  (Peter asks before calling anyone — except the existing SOS
  behaviour, which is a real SMS and is not PIN-gated by
  design; a wearable SOS must follow the same explicit rule
  and be documented as such).
- Never: send health data to any cloud or third party; share
  health data with a contact without explicit consent;
  auto-dial emergency services on a fall without the user
  having configured that exact behaviour.
- Unblocks: a real wearable + its local data path + user opt-in.

### Cars (Android Auto / CarPlay)

- No car, platform, or integration exists today (zero hits for
  CarPlay / Android Auto / automotive in the codebase).
- Allowed once enabled: read-only trip information, navigation
  queries, media control while parked or via the car system.
- Confirmation + PIN gate: unlocking, starting, or any remote
  vehicle action.
- Never: complex multi-step tasks while driving (driving mode
  limits Peter to short voice answers); location tracking
  beyond the current trip; remote start/unlock without
  explicit confirmation and device auth.
- Unblocks: a supported car platform + a real vehicle +
  user opt-in.

### IoT (general)

- Same rules as smart home: local network only, per-device
  opt-in, read-only by default, confirmation for state
  changes, minimum permissions.
- Every IoT device is treated like a plugin: it declares its
  permissions, and unknown or over-broad permission requests
  are refused.
- Unblocks: real hardware + a local control path + user opt-in.

## What would unblock each domain

| Domain | Unblocked by |
|---|---|
| Smart home | Real Home Assistant instance + ≥1 real device + user opt-in |
| Wearables | Real wearable + local data path + user opt-in |
| Cars | Supported car platform + real vehicle + user opt-in |
| IoT | Real hardware + local control path + user opt-in |

Until then, items v41 #165–167 and PETER 5.0 item 6.6 stay
BLOCKED. No code, no mock "integration", no claimed device
support.
