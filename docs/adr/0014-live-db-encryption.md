# ADR 0014: The live database is encrypted at rest with the device key

- Status: Accepted (PETER 6.0 Phase 2, G1)
- Date: 2026-12-02

## Context

The live database (`peter.db`) was plaintext SQLite since Phase 1
— protection was file permissions only (G1, v41 item 37, open
since PETER 5.0 Phase 0). Export encryption and encrypted
backups (ADR 0012, ADR 0013) protected copies that leave the
live store, never the store itself. Closing G1 needed three
decisions the user delegated to the maintainer (security-first,
because the repo is public): which key, what happens when the
key is lost, and whether backups follow the live store.

(ADR numbering note: two files are numbered 0013 —
`0013-apk-signing-key.md` and
`0013-key-rotation-and-encrypted-backups.md`. This is the next
free number after them.)

## Decision

### 1. The key: the EXISTING device key (ADR 0012)

The live store is sealed with the same device key that seals
memory exports and encrypted backups —
`peter/store.py::get_or_create_device_key()`: 32 random bytes
from the `secrets` module, stored in `memory_encryption.key`
inside the profile directory, created mode 0600 via `os.open`,
never logged, never backed up, never synced, never in the repo.
No new key, no passphrase prompt, no second key file: Peter
runs unattended (Termux boot, always listening), and a
passphrase prompt on every start would break that — the same
reasoning as ADR 0012. The key directory for a store resolves
as: an explicit override, else `$PETER_PROFILE_DIR`, else the
directory containing the database file (in a real install all
three are the profile directory, so this is the ADR 0012 key in
every case; the fallback exists so tests pointing a store at a
temp directory do not mint a key in the user's real profile).

### 2. The mechanism: file-level envelope, NOT SQLCipher

SQLCipher is **not installed in this VM** — `pysqlcipher3` and
`sqlcipher` do not import, and no `sqlcipher` binary exists —
so there is no page-level encryption available to use, and none
is claimed. The mechanism is file-level encryption of the whole
database using the existing envelope construction
(`peter/store.py::encrypt_bytes_envelope` /
`decrypt_bytes_envelope`):

- `peter.db` on disk is a sealed envelope
  (`peter-db-encrypted-v1`): fresh random salt per seal,
  PBKDF2-HMAC-SHA256-derived encrypt/MAC keys, HMAC-SHA256
  keystream XOR for confidentiality, HMAC-SHA256 tag over
  `salt + ciphertext` for integrity. The envelope records
  `key_source: "device"` and `key_generation`, so a rotation
  keeps the store openable with the preserved previous key.
- This is **NOT AES** — there is no AES in the standard library
  — and it must never be described as such. It is the same
  construction, with the same honest limits, as exports and
  encrypted backups (G13): no AEAD, and a reused (key, salt)
  pair would reuse the keystream (mitigated only by the fresh
  random salt per seal).
- While a store is open, SQLite works on a plaintext working
  file, `peter.db.live` (mode 0600, WAL mode). `PeterStore.close`
  checkpoints it and seals it back over `peter.db` (atomic
  replace — temp file + `os.replace`, sealed file mode 0600),
  then deletes the working file and its sidecars. `checkpoint`
  refreshes the sealed copy whenever the WAL is fully
  checkpointed (`log_frames == 0`), so a backup taken after a
  checkpoint sees current data; a checkpoint that leaves frames
  behind (e.g. `PASSIVE`) does NOT seal, because sealing a
  partial working file would silently lose the WAL frames.
- The sealed file is written atomically, so a crash can never
  leave a torn sealed file. A crash DOES leave the working file
  behind: on the next open, a working file newer than the sealed
  file is authoritative (it holds writes made after the last
  seal; SQLite replays its WAL), and an older-or-equal one is
  stale and removed. A store that was never closed keeps the
  sealed copy one checkpoint stale — that is the pre-existing
  backup semantic, unchanged.

### 3. Key loss: the live store is UNRECOVERABLE

**If the key file is lost and the user has no copy of it, the
sealed live store is unrecoverable. There is no recovery path,
no master key, and no way for Peter (or anyone) to open it.**
This is the accepted consequence of using a user-held key, and
it is stated in the same terms as ADR 0012's export story.
Concretely:

- Opening a sealed store with a missing key raises ValueError
  ("device key is missing") — a fresh key is NEVER minted to
  replace it, because a fresh key could never decrypt the
  sealed file. `check_db_integrity` reports it instead of
  raising. The startup check reports a distinct
  `"key_missing"` status and does NOT quarantine or rebuild
  the sealed file: the file stays exactly where it is, so
  restoring the key file later recovers everything.
- The recovery is the same as ADR 0012's: the user's own copy
  of `memory_encryption.key`, copied back into the profile
  directory (mode 0600), verified with `python main.py key
  status`. There is deliberately still no key backup/export
  command.
- Two honest edges, both documented, neither hidden:
  (a) A leftover working file from a crash may still hold a
  plaintext copy of the data — the key-loss story covers the
  *sealed* store; a crash survivor is recovered from the
  working file on next open, and re-sealed (minting a fresh
  key if the old one is gone, since the data is already in
  hand). A clean close leaves no working file behind, so this
  edge exists only after a crash.
  (b) Restoring a PLAINTEXT backup (old backups, or the wipe's
  pre-wipe backup — see below) after a key loss works: the
  restored database is plaintext, the store migrates it, and a
  fresh key is generated for the new sealed copy. Only data
  sealed with the lost key is gone.
- Key rotation re-seals the live store automatically: the
  envelope's generation picks the current or the preserved
  previous key on open, and the next seal (close or checkpoint)
  uses the current key. Only ONE previous generation is kept,
  as in ADR 0013.

### 4. Backups follow the live store (G7 closed by this)

Backups are **encrypted by default** now
(`create_backup(..., encrypted=True)`,
`load_backup_schedule` default `"encrypted": true`, scheduled
jobs default `encrypted=True`, `main.py backup create` default
encrypted with a `plaintext` opt-out token). This closes G7:
a backup of a sealed live store must not silently drop back to
plaintext. `create_backup` writes the DECRYPTED live-store
bytes into the snapshot — a plaintext backup is a true
plaintext copy of the live store's contents (one envelope
layer when encrypted, not two), and a sealed store that cannot
be decrypted (missing key) fails the backup instead of backing
up bytes Peter cannot open. The device key file is never in any
backup (allow-list + assert, unchanged).

The ONE deliberate exception is the wipe
(`peter/routine.py::wipe_data_detailed`): it takes its pre-wipe
backup with `encrypted=False` on purpose, because the wipe
then deletes the device key — an encrypted pre-wipe backup
would be unrecoverable, and the safety net would be no safety
net at all. The G6 warning ("a plaintext backup … still
exists at {path}") stays accurate for that backup.

### 5. Migration

A plaintext `peter.db` from before this change is migrated on
first open (`peter/store.py::migrate_live_db_to_encrypted`,
also callable directly):

1. Checkpoint (`TRUNCATE`) then integrity-check, read-only. A
   corrupt database raises `sqlite3.DatabaseError` and is left
   exactly as it was — never sealed, never deleted.
2. A backup copy is taken first
   (`peter.db.plaintext-backup-<stamp>`, mode 0600, next to the
   database). It is the rollback path.
3. The database bytes are sealed with the device key and
   atomically replace the plaintext file.
4. The sealed file is verified (decrypt + integrity check).
   Only then is the plaintext backup deleted and the stale WAL
   sidecars removed.
5. On any failure after step 2, the plaintext backup is copied
   back over the database (rollback) and the error is
   re-raised; the backup file itself survives only when even
   the rollback copy fails, as a manual-recovery artifact.

Re-running a migration on an already-sealed store is a no-op.
Stale `.plaintext-backup-*` files from earlier failed
migrations are removed at the start of a new migration — they
hold plaintext user data, and leaving them around would defeat
the point of encrypting the store.

## Consequences

- The live store is encrypted at rest with no new dependency
  and no new key to manage. The threat model is unchanged from
  ADR 0012: the key file and the sealed file live on the same
  device, so this protects against a stolen/copy of the
  database file (or a backup) without the key — not against an
  attacker who already has the whole profile directory.
- The working file is plaintext while the store is open. That
  is inherent to file-level encryption without SQLCipher: the
  at-rest protection covers the closed store, backups, and
  copies — not a running process's working set. It is mode
  0600 and deleted on clean close.
- Every seal costs one PBKDF2 derivation (200k iterations,
  ~0.1–0.3 s) plus the keystream pass. Seals happen on close
  and on fully-checkpointed checkpoints — infrequent by
  design, never per write.
- `PeterStore` now refuses use after `close()` (RuntimeError)
  instead of silently recreating an empty working file, which
  a later seal could have mistaken for the real database.
- A failed seal on `close()` is logged and preserves the
  working file (the next open recovers from it); a failed seal
  on `checkpoint()` raises, so a backup never silently copies
  a stale sealed file as if it were current.
- The wipe's pre-wipe backup is the only plaintext backup the
  system now produces by default, and it is explicit
  (`encrypted=False` at the wipe call site) rather than a
  global default.
- No Agent Tool was added, removed, or renamed (still 77 in
  `peter/tools/registry.py`); the 34 function-calling tools
  are untouched. No confirmation gate, PIN gate, or permission
  check was touched.

## Alternatives considered

- **SQLCipher (page-level encryption):** the honest first
  choice, but not installed in this VM (`pysqlcipher3` /
  `sqlcipher` do not import, no binary). Installing it would
  add a native dependency Peter does not otherwise need, and
  the decision was to ship the stdlib-only mechanism that was
  already proven by exports/backups rather than block G1 on a
  new dependency. If SQLCipher becomes available, a future ADR
  can revisit page-level encryption — the envelope format
  marker (`peter-db-encrypted-v1`) makes the sealed form
  distinguishable from any future form.
- **A passphrase for the live store:** rejected for the same
  reason as ADR 0012 — Peter runs unattended; a prompt on
  every start would break it.
- **A second, separate live-store key:** rejected — one key to
  lose is already the whole risk; two keys double the
  key-management surface for no benefit.
- **Keeping the wipe's pre-wipe backup encrypted:** rejected
  — the wipe deletes the key, so the backup would be
  unrecoverable and the wipe's safety net would be a fiction.
