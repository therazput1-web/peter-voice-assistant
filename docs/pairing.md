# Pairing & Cross-Device Sync — PETER 4.0, Phase 5 groundwork (3D.21–3D.28)

Groundwork only. Everything in `peter/pairing/` is implemented and
tested over **localhost loopback** (`127.0.0.1`). There is no real
second device in this environment, and nothing here has ever talked
to a phone. What is real, what is loopback-tested, and what still
needs a real device is stated in each section — nothing is claimed
beyond what the tests prove.

> **Status:** pairing state machine, encrypted channel, clipboard /
> notification sync and health reporting are implemented and tested.
> Phone-side wiring (Android app, OS clipboard, OS notifications,
> production certificates) is **not** done. See
> [What still needs a real second device](#what-still-needs-a-real-second-device).

## 1. Pairing flow

`peter/pairing/pairing.py` — `PairingStore`, a JSON file (mode `0600`,
atomic write). Phase 5 will move session state into `peter.db`; this
module deliberately does not touch `peter/store.py`.

```
laptop: request_pairing("Alex's Phone", "phone")
          -> state REQUESTED
laptop: issue_code()            -> CODE_ISSUED, shows a 6-digit code
phone:  user types the code
laptop: verify_code(code)       -> AWAITING_CONFIRM (code consumed)
laptop: confirm("laptop")       -> one side confirmed
phone:  confirm("phone")        -> PAIRED, session key derived
```

**User-confirm-on-both-devices is a real gate, not a formality.**
Pairing completes only after *both* sides explicitly confirm — the
person taps "Yes, pair" on the laptop *and* on the phone. One side
confirming leaves the session in `AWAITING_CONFIRM`, and
`authenticate()` returns `False` until both have confirmed.

**Code rules**

- 6 digits, from `secrets` (CSPRNG), expiry 5 minutes (configurable),
  **single-use**: once verified, the code is dead.
- The code is **never stored**: only a salted SHA-256 hash lives in
  the store, and verification uses `hmac.compare_digest`.
- 5 wrong guesses → the session is `DENIED` (brute-force lockout).
- After both sides confirm, the code hash and salt are wiped and the
  per-session channel key is derived from the verified code hash
  (HMAC-SHA256 over the session id). The raw code never persists.

**Revocation**

- `revoke(session_id)` works from any live state, including `PAIRED`.
  It deletes the session key and moves the session to `REVOKED`.
- `REVOKED` is terminal and permanent: there is no un-revoke, and
  `authenticate()` returns `False` for a revoked session forever —
  even if the caller still holds the old session key.
- Paired sessions also expire after 30 days by default
  (`session_ttl_seconds`); `sweep_expired()` marks out stale ones.
- `deny()` records the user refusing the pairing on this device.

**Key delivery to the phone.** The phone typed the code, so it
proved knowledge of it — but the session key is derived on the
laptop from the code *hash*, which the phone never sees. The laptop
must therefore deliver the derived key to the phone over the
fresh TLS channel immediately after pairing (the channel is
authenticated by the code the phone just proved). That delivery
step is a defined protocol step, not yet wired to a real phone —
see §5.

## 2. Encrypted channel

`peter/pairing/channel.py` — two layers:

1. **TLS (stdlib `ssl`)**, minimum TLS 1.2. The server presents a
   certificate; the client verifies it against a CA file with
   hostname checking on.
2. **Per-message HMAC-SHA256**, keyed by the pairing session key.
   Every frame is length-prefixed JSON
   (`4-byte big-endian length` + envelope, max 4 MiB) carrying an
   HMAC over all other fields. The receiver verifies the HMAC
   *before* acting on a message. Sequence numbers are tracked per
   direction; a replayed or out-of-order frame is rejected.

**Handshake** (inside the TLS tunnel):

```
client -> server: {"type": "hello", "session_id": ..., "device": ...}
server -> client: {"type": "hello-ack", "device": ...}
```

The server resolves the HMAC key *from the session id in the hello*
(`resolve_key`, normally `PairingStore.session_key`), verifies the
hello's HMAC, then calls `authenticate(session_id)` — normally
`PairingStore.authenticate`. A revoked, expired, denied or unknown
session cannot open a channel. Any failure closes the connection
and the handler never runs.

**Loopback-tested** (`tests/test_pairing_channel.py`): TLS echo
round-trip, key resolution by session id, revoked session rejected,
unknown session rejected, tampered message rejected, replayed
message rejected, plaintext connection fails the TLS handshake.

### Honest gap: certificates

Stdlib `ssl` can *use* certificates but cannot *create* them — there
is no certificate generation in the standard library, and this
package adds no crypto dependency. Consequences:

- `create_loopback_credentials()` shells out to the `openssl` CLI to
  mint a self-signed cert for loopback tests/dev. It raises if
  `openssl` is missing, and the channel tests skip in that case.
  A self-signed cert is fine for localhost; it is **not** a
  production identity.
- **Production still needs a provisioning story**, not yet built:
  either a per-install CA whose certificate is transferred during
  the (already authenticated) pairing step, or pinned self-signed
  certs exchanged out-of-band. Until that lands, TLS here is
  loopback-tested with a self-signed cert, and the HMAC layer is
  the part that is fully pinned down.
- Client certificates are not demanded: the phone authenticates by
  pairing session, not by holding a client cert. Adding mutual TLS
  is a hardening item for Phase 5, once client-cert provisioning
  exists.

## 3. Clipboard sync & notifications

`peter/pairing/clipboard.py` (`clipboard.set` / `clipboard.clear`) and
`peter/pairing/notify.py` (`notify`, levels `info` / `warning` /
`alert` / `reminder`). Both ride on the channel from §2 and share
the same application rules, on top of the channel's HMAC/replay
checks:

- **Dedup** by message id; **ordering** by per-sender sequence
  number (a stale retransmit never rewinds state); **integrity**
  via a SHA-256 of the clipboard text in the message.
- Clipboard text is capped at 1M chars; notifications at 200-char
  titles / 2000-char bodies; inboxes and histories are bounded.

**Loopback-tested** (`tests/test_pairing_clipboard_notify.py`):
set/clear in both directions over the real TLS channel, duplicate
ignored, stale ignored, hash mismatch rejected, unknown type
rejected.

**Honest scope:** neither module touches the operating system's
clipboard or notification centre — there is no such API in the
standard library. `ClipboardSync` keeps the current shared text in
memory (`current_text` + history); `NotificationHub` keeps a bounded
inbox. The platform wiring (Win32 clipboard/toasts on the laptop,
Termux:API on the phone) belongs to Phase 5 device work; the sync
*protocol* is what is implemented and tested here.

## 4. Device health

`peter/pairing/health.py` — `collect_health(device_name)` returns a
`DeviceHealthReport` with battery, storage, memory and platform.
Readings come only from local platform APIs that exist on the
machine running the code:

| Field | Source |
|---|---|
| Battery | Windows `GetSystemPowerStatus` (ctypes); Linux `/sys/class/power_supply/BAT*`; Termux `termux-battery`; macOS: unavailable |
| Storage | `shutil.disk_usage` (all platforms) |
| Memory | Linux `/proc/meminfo`; Windows `GlobalMemoryStatusEx` (ctypes); elsewhere: unavailable |
| Platform | `platform` module |

Anything that cannot be read is `None` with a `reason` string —
**readings are never invented, estimated, or defaulted**. The
report's `status` is `ok` / `partial` / `unavailable` depending on
what was actually read. Tested in `tests/test_pairing_health.py`,
including the "no battery in this VM" path.

## 5. Threat model

**What it protects against**

- *Eavesdropping on the local network:* TLS 1.2+ encrypts the wire;
  the HMAC adds a second, session-keyed integrity layer.
- *Tampering / injection:* any frame altered after signing fails
  HMAC verification and is rejected before delivery (tested).
- *Replay:* per-direction sequence numbers + duplicate message ids
  reject replays (tested).
- *A stolen or guessed pairing code after the fact:* codes are
  single-use, expire in 5 minutes, lock after 5 wrong guesses, and
  are never stored — only a salted hash, wiped after pairing.
- *A lost / untrusted device after pairing:* `revoke()` kills the
  session permanently; the revoked session can never authenticate
  again, even with its old key (tested).
- *Pairing without the user's knowledge:* both devices must
  explicitly confirm; one-sided confirmation never pairs.

**What it does NOT protect against**

- *A 6-digit code is only ~20 bits of entropy.* It is a bootstrap
  secret for a human to type, not a password. Its safety comes
  from the 5-minute expiry + 5-attempt lockout + single use, not
  from the code being unguessable. Do not reuse a code, and do not
  extend its lifetime.
- *Someone with read access to the pairing store file* holds the
  paired session keys (the file is mode `0600`, but it is still a
  plain file on disk). Moving session state into `peter.db` with
  proper at-rest handling is a Phase 5 item; until then, the store
  file deserves the same protection as any other credential file.
- *A compromised device:* once a device is paired, it holds the
  session key. Revocation is the remedy, not prevention.
- *Certificate trust on a real network:* until the provisioning
  story in §2 lands, there is no production trust anchor. Do not
  ship the loopback self-signed cert as a device identity.
- *The local network itself:* this is LAN pairing. Remote access
  over the internet ("secure remote access" in the roadmap) is a
  separate item and is not attempted here.
- *Physical shoulder-surfing of the code:* anyone who sees the
  6-digit code on screen during its 5-minute life can attempt
  pairing — which is exactly why both devices must confirm.

## 6. What Phase 5 wired up, and what still needs a real second device

Done in Phase 5 (1 Dec 2026) — see `docs/android/phase5.md`:

- **Phone↔laptop control (both directions)** (item 5):
  `peter/android/sync.py` (`DeviceSync`, `ControlResponder` /
  `DeviceControl`) and `peter/android/bridge.py`
  (`PairedChannelBridge` over the `SecureChannel` from this
  stream). Allow-listed reads, confirmation-gated writes, only
  over an authenticated paired channel; a revoked session
  cannot open a channel. Verified over a live TLS loopback
  pair in `tests/test_android_sync.py`.
- **Phone camera as laptop remote vision** (item 5):
  `peter/android/remote_vision.py` (`request_frame` /
  `describe_frame`, one frame described then dropped) with a
  `LoopbackVisionResponder`; loopback-tested only.
- **Phone-side wiring progress:** the laptop side + loopback
  are done. The phone-side responder (a Kotlin/Termux
  component that receives `phone.describe` / `phone.act` /
  `phone.screenshot` + sync/control messages and calls
  `PeterAccessibilityService` / the camera) is specified by
  the `LoopbackPhoneResponder` reference implementation in
  `peter/android/bridge.py` but is **not built** — it needs a
  real device.
- **Device health:** `peter/android/sync.py` wires this
  stream's `health.py` into the `device_health` tool (this
  device + phone via a control request).
- **Pairing store in the database:** `peter/android/pairing_db.py`
  (`DbPairingStore`, sessions in `peter.db`) + `PairingSession`
  gained `endpoint_host` / `endpoint_port` /
  `cert_fingerprint` (user-supplied only, never probed).

Still open:

1. **The user's phone**, with the PETER Android app (or Termux
   build) installed, on the same local network as the laptop.
2. **The user's explicit pairing action:** start pairing on the
   laptop, read the 6-digit code, type it on the phone, and tap
   "Yes, pair" on **both** devices. Nothing here pairs silently.
3. **Certificate provisioning** (§2) and the **session-key delivery**
   step (§1) wired to the real phone. Loopback self-signed
   certs (via `openssl`, `create_loopback_credentials`) are
   the only provisioning that exists; production provisioning
   is still open.
4. **OS integration** on both ends: real clipboard read/write,
   real notification posting, real battery reporting on Android
   (Termux:API path is implemented; it needs a phone to run on).
   The laptop-side clipboard/notify paths are tested over the
   TLS loopback only.

## 7. Files

| File | What it is |
|---|---|
| `peter/pairing/__init__.py` | Package exports |
| `peter/pairing/pairing.py` | Pairing codes, two-sided confirm, revocation, file store |
| `peter/pairing/channel.py` | TLS + HMAC framing, handshake, loopback server/client |
| `peter/pairing/clipboard.py` | Clipboard sync messages, dedup/ordering |
| `peter/pairing/notify.py` | Cross-device notifications |
| `peter/pairing/health.py` | Battery/storage/memory reporting |
| `tests/test_pairing_flow.py` | Pairing incl. expiry/revocation |
| `tests/test_pairing_channel.py` | TLS round-trip + tamper/replay rejection |
| `tests/test_pairing_clipboard_notify.py` | Clipboard/notify loopback |
| `tests/test_pairing_health.py` | Health reporting |

Run: `python -m pytest tests/test_pairing_flow.py
tests/test_pairing_channel.py tests/test_pairing_clipboard_notify.py
tests/test_pairing_health.py -q` and
`ruff check peter/pairing tests/test_pairing_*.py`.
