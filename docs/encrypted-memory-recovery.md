# Encrypted memory: backup encryption, key rotation, and recovery

This is the recovery story for the device encryption key
(`memory_encryption.key`, ADR 0012), for the encrypted
backups introduced in PETER 5.0 Phase 6 (item 6.3, ADR 0013),
and — since PETER 6.0 Phase 2 (G1, ADR 0014) — for the live
database itself, which is now a sealed envelope with the same
key. It states plainly what is recoverable and what is not.

## What the key protects

- **The live database** (`peter.db`, PETER 6.0 Phase 2, G1,
  ADR 0014): the file on disk is a sealed envelope
  (`peter-db-encrypted-v1`) holding the whole database, sealed
  with the device key — PBKDF2-derived keys, HMAC-SHA256
  keystream XOR for confidentiality, HMAC-SHA256 tag for
  integrity. This is **NOT AES** (there is no AES in the
  standard library, and SQLCipher is not installed in this VM)
  and must never be described as such. While a store is open,
  SQLite works on a plaintext working file (`peter.db.live`,
  mode 0600, deleted on clean close). **If the key file is
  lost, the sealed live store is unrecoverable** — see "What is
  unrecoverable if the key is lost" below.
- **Encrypted memory exports** (`export_memories_encrypted` /
  `import_memories_encrypted`, device key by default): a JSON
  envelope sealed with the device key — PBKDF2-derived keys,
  HMAC-SHA256 keystream XOR for confidentiality, HMAC-SHA256 tag
  for integrity. This is **NOT AES** (there is no AES in the
  standard library) and must never be described as such.
- **Encrypted backups** (`python main.py backup create [dest]`,
  or `"encrypted": true` in the profile's `"backup"` config for
  scheduled backups): every file in the snapshot is sealed the
  same way, each file marked `peter-backup-encrypted-v1`, the
  manifest marked `"encrypted": true`. Verification checks the
  SHA-256 hashes AND the integrity tag of every file; restore
  decrypts them.

Encrypted backups are the default since PETER 6.0 Phase 2
(G7 — backups follow the live store). Plaintext backups are
available with `encrypted=False` (or `plaintext` on the CLI),
and the wipe's pre-wipe backup is deliberately plaintext:
the wipe takes a backup and then deletes the key, so an
encrypted pre-wipe backup would be unrecoverable — and any
restore after a key loss would fail the same way. See ADR 0014.

## The key file

- Location: `memory_encryption.key` in the profile directory
  (`~/.peter/profile/`, or `$PETER_PROFILE_DIR`).
- 32 random bytes, mode 0600. Wider permissions are tightened
  to 0600 on load; a malformed file (not 32 bytes) is refused.
- It is **never** in the repo, never in an export, never in a
  backup (allow-list + assert in `peter/backup.py`), never sent
  over device sync, never logged.
- There is **deliberately no key backup/export command**
  (ADR 0012). Peter will never hand you the key.

## Backing the key up yourself (the only supported way)

If you want your encrypted exports and encrypted backups to
survive losing the device, copy the key file yourself and keep
that copy as safe as the key itself — anyone holding it can
open everything sealed with it:

```sh
cp ~/.peter/profile/memory_encryption.key /path/to/safe/storage/
chmod 600 /path/to/safe/storage/memory_encryption.key
```

Do NOT put the copy in a backup, in the repo, in cloud sync
that you do not trust, or anywhere Peter backs up (a backup
must never become a second copy of the key).

## Checking the key (`key status`)

```sh
python main.py key status
```

This is a real health check, not just a listing. It verifies,
without creating a key and without logging key material:

- the key file exists,
- it is exactly 32 bytes,
- it is mode 0600,
- it round-trips an encrypt/decrypt check (fresh salt, the same
  envelope construction as memory exports),
- which key generation is current, and whether a
  previous-generation key is preserved.

Exit code 0 means healthy; exit code 1 lists the problems.
Run it after any restore, rotation, or scare.

## Rotating the key

```sh
python main.py key rotate-request   # prints a confirmation nonce
python main.py key rotate <nonce>   # presents the nonce back
```

Rotation is a deliberate, attended act: the nonce is valid for
10 minutes, and rotation never runs unattended. On success:

- the current key is preserved as
  `memory_encryption.key.old` (mode 0600), so encrypted
  exports and encrypted backups made with it stay importable;
- a fresh key becomes current and the generation counter bumps
  (generation 1 → 2 → …);
- the rotation event is logged (generation numbers only — never
  key material) and written to the audit log.

**Only ONE previous generation is kept.** Rotating again
overwrites `.old`. Exports/backups made with generations older
than current-1 become unrecoverable — the import/restore fails
with a clear "no longer kept" error instead of a misleading
"wrong passphrase". If you still need older exports, import
them (or re-export them) before rotating a second time.

## Restoring the key (recovery)

If the key file is lost or damaged and you have your own copy:

1. Stop Peter.
2. Copy your copy back into the profile directory as
   `memory_encryption.key` (mode 0600):
   ```sh
   cp /path/to/safe/storage/memory_encryption.key \
      ~/.peter/profile/memory_encryption.key
   chmod 600 ~/.peter/profile/memory_encryption.key
   ```
3. Run `python main.py key status` — it must report healthy.
4. Encrypted exports and encrypted backups made with that key
   open again. If you also rotated since the copy was taken,
   the copy is the OLD generation: put it in place as
   `memory_encryption.key.old` instead, with the current key
   still as `memory_encryption.key` — or, if the current key is
   the one that is lost, restore the copy as the current key
   and accept that anything sealed with the newer key is lost
   (see below).

If a rotation was interrupted (a leftover
`memory_encryption.key.new` file), `key status` reports it.
The previous key is preserved as `.old` either way: restore
it over `memory_encryption.key` yourself, or run a fresh
rotation once the current key is back in place.

## What is unrecoverable if the key is lost

Stated plainly: **if the key file is lost and you have no copy
of it, the sealed live database, every encrypted memory export,
and every encrypted backup made with it is unrecoverable.**
There is no recovery path, no master key, and no way for Peter
(or anyone) to open them. That is the deliberate consequence
of ADR 0012 — the key lives only on the device — extended to
the live store by ADR 0014.

Concretely, with the key gone:

- Peter cannot start on the sealed store: opening it raises
  "device key is missing" (a fresh key is never minted to
  replace it). The startup check reports a distinct
  `key_missing` status and does NOT quarantine or rebuild the
  sealed file — the file stays exactly where it is, so copying
  your key back later recovers everything.
- `python main.py db check` reports the same failure and tells
  you to restore the key file (a restart alone cannot fix it).

What still survives a key loss:

- plaintext backups — including the pre-wipe backup a wipe
  takes before deleting anything (see next section). Restoring
  one brings the data back under a fresh key; only data sealed
  with the lost key is gone;
- passphrase-sealed exports/backups, if you remember the
  passphrase (the device key is not involved);
- a leftover working file (`peter.db.live`) from a crash, if
  one exists: it holds a plaintext copy of the data as of the
  crash, and the next open recovers from it and re-seals it
  (minting a fresh key if the old one is gone). A clean close
  leaves no working file behind, so this edge exists only
  after a crash — do not count on it.

## Wipe and the key

A wipe (`wipe_data`, "delete everything you know about me")
**deletes the device key**: `memory_encryption.key` is a
regular file under the profile directory, and so are its
previous generation (`.old`), generation counter, and any
pending-rotation file. That is deliberate — a wipe means
"delete everything Peter knows", and the key is part of what
makes the encrypted copies readable. The wipe also deletes
the sealed store itself and its working file
(`peter.db.live`).

Consequences:

- After a wipe, the sealed live store, encrypted exports and
  encrypted backups made with that key are unrecoverable
  unless you kept your own copy of the key file.
- The pre-wipe backup the wipe takes first stays PLAINTEXT
  (an explicit `encrypted=False` — the one deliberate
  exception to the encrypted-by-default rule, ADR 0014), so it
  remains restorable after the key is gone. Restoring it
  brings the data back; it does not bring the key back — a
  fresh key is generated on the next seal, and anything sealed
  with the wiped key stays unrecoverable.

## What is still blocked

- **Item 37 — encrypted memory at rest (the live database) —
  CLOSED in PETER 6.0 Phase 2 (G1, ADR 0014).** The live store
  (`peter.db`) is a sealed envelope with the device key, not
  plaintext SQLite. What is still NOT done: there is no
  page-level (SQLCipher) encryption in this VM, the envelope is
  HMAC-SHA256 keystream XOR + HMAC tag (NOT AES, no AEAD — see
  G13), and the working file is plaintext while the store is
  open. Key rotation re-seals the live store automatically on
  the next close/checkpoint (the envelope's generation picks
  the current or the preserved previous key on open).
