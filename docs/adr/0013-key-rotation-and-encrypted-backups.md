# ADR 0013: Backup encryption and key rotation for encrypted memory

- Status: Accepted (PETER 5.0 Phase 6, item 6.3)
- Date: 2026-12-02

## Context

ADR 0012 decided the memory-export key: generated on first run,
stored on the device (`memory_encryption.key`, mode 0600), never
backed up, never exported, no key backup/export command. That
left three gaps:

1. Backups (`peter/backup.py`) were plaintext. A backup copied
   off the device exposed every memory in readable form.
2. There was no key rotation. If a key was ever suspected
   compromised, the only move was deleting the key file — which
   instantly orphaned every encrypted export.
3. There was no supported recovery process beyond "copy the key
   yourself" — no health check, no documented restore steps.

## Decision

### 1. Encrypted backups are opt-in; plaintext stays the default

- `create_backup(..., encrypted=True)` seals every file in the
  snapshot with the device key, using the SAME envelope
  construction as memory exports (PBKDF2-derived keys,
  HMAC-SHA256 keystream XOR, HMAC-SHA256 tag — NOT AES). Each
  file is marked `peter-backup-encrypted-v1` and the manifest
  carries `"encrypted": true`, so an encrypted backup is always
  distinguishable from a plaintext one. A passphrase may seal
  it instead (opt-in, never stored).
- `verify_backup` checks hashes AND integrity tags for
  encrypted backups; `restore_backup` decrypts them. Both pick
  the current or the preserved previous key generation from
  each file's envelope. Scheduled backups honour
  `"encrypted": true` in the profile's `"backup"` config.
- **Plaintext stays the default.** Changing it would break
  existing restores: the wipe takes a backup and then deletes
  the key, so an encrypted pre-wipe backup would be
  unrecoverable, and any restore after a key loss would fail
  the same way. The default is kept honestly, not by inertia,
  and is documented in `peter/backup.py` and
  `docs/encrypted-memory-recovery.md`.

### 2. Rotation preserves exactly one previous generation

- Rotation is a two-step, attended confirmation flow:
  `request_key_rotation` issues a nonce (valid 10 minutes,
  stored mode 0600, no key material); `rotate_device_key`
  runs only when the nonce is presented back. No nonce, wrong
  nonce, or expired nonce changes nothing. Rotation never runs
  unattended.
- The new key is staged (`memory_encryption.key.new`, mode
  0600) BEFORE the current key is moved aside, so an
  interrupted rotation never loses the only copy of either
  key. The current key moves to `memory_encryption.key.old`
  (mode 0600); the staged key becomes current; the generation
  counter bumps.
- Envelopes (memory exports and backup files) record
  `"key_generation"`. Imports/restores pick the key by
  generation: current, or the preserved previous one. Legacy
  envelopes without the field import as the current
  generation. Only ONE previous generation is kept — a second
  rotation overwrites `.old`, and generations older than
  current-1 become unrecoverable (reported as "no longer
  kept", never as a misleading "wrong passphrase").
- The rotation event is logged (generation numbers only —
  never key material) and audit-logged.

### 3. Recovery is a health check plus a documented manual path

- `check_device_key_health` (`python main.py key status`)
  verifies existence, 32 bytes, mode 0600, and a round-trip
  encrypt/decrypt check — without creating a key and without
  logging key material. It also reports the generation, the
  preserved previous key, and an interrupted rotation.
- There is still NO key backup/export command (ADR 0012
  stands). The supported recovery path is documented in
  `docs/encrypted-memory-recovery.md`: the user copies
  `memory_encryption.key` to safe storage themselves and
  restores it by copying it back.
- The wipe DELETES the key (and `.old`, the generation
  counter, and pending-rotation files) — documented, not
  changed silently. The pre-wipe backup stays plaintext, so
  it remains restorable after the key is gone.

## Consequences

- Encrypted backups protect copies that leave the device, at
  the cost of depending on the key: lose the key with no copy
  and they are unrecoverable, exactly like encrypted exports.
- Rotation gives a real response to a suspected compromise
  without orphaning the previous generation's exports — but
  only one generation back. Users who rotate twice without
  re-exporting lose the oldest exports; this is stated in the
  docs and in the CLI output.
- The key file is still never backed up, never synced, never
  logged, never in the repo — the allow-list + assert in
  `peter/backup.py` are unchanged and now also cover encrypted
  backups.

## What this does NOT decide

- Item 37 (encrypted memory at rest — the live database) is
  still a separate, BLOCKED decision. The live store stays
  plaintext SQLite. Nothing here pre-empts it.
- There is still no key backup/export command, and none is
  planned: the user-held manual copy is the recovery path.
