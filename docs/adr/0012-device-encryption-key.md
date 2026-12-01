# ADR 0012: The memory-export encryption key is generated on first run and stored on the device

- Status: Accepted (PETER 4.1, DECISION 1)
- Date: 2026-12-01

## Context

PETER 4.1 P2 item 53 shipped encrypted memory exports, but the
key was always a passphrase supplied at export/import time. That
left the key decision open (3F.37): a passphrase the user types,
or a key that lives on the device. Peter runs unattended —
Termux boot, always listening — so a passphrase prompt on every
start would break the way it actually runs. The decision had to
be made before the export could become the default instead of an
opt-in ceremony.

## Decision

- The encryption key is GENERATED on first run: 32 random bytes
  from the `secrets` module, via
  `peter/store.py::get_or_create_device_key`.
- It is stored in `memory_encryption.key` inside the profile
  directory (`~/.peter/profile/`, or `$PETER_PROFILE_DIR`),
  created mode 0600 via `os.open` so there is no umask race. An
  existing key file is loaded; a malformed one (not 32 bytes) is
  refused, and wider permissions on it are tightened to 0600.
- The device key is the DEFAULT for `export_memories_encrypted`
  and `import_memories_encrypted`. The passphrase path stays
  intact as an opt-in: pass a passphrase and it is used exactly
  as before, never stored, never written to disk, never logged.
- The envelope records which source was used (`"key_source"`:
  `"device"` or `"passphrase"`), so an import with the wrong
  source fails with a clear error instead of a misleading "wrong
  passphrase". Envelopes written before that field existed import
  as passphrase exports.
- The key file is never written to logs, never included in an
  export, never sent over device sync (sync sends database rows,
  not files), and never backed up (`peter/backup.py` copies an
  allow-list that deliberately excludes it, with an explicit
  assert as a guard). It is never in the repo.
- There is no key backup/export command.

## Consequences

- Exports work unattended, which is the whole point: no prompt
  on start, no passphrase to remember for the default path.
- **If the key file is lost, every encrypted memory export made
  with it is unrecoverable.** There is no recovery path. The user
  may copy `memory_encryption.key` themselves if they want a
  backup, and must keep that copy as safe as the key itself.
- The envelope format and the HMAC-SHA256 keystream XOR
  construction are unchanged — this is still NOT AES and must not
  be described as such.
- This decision covers memory EXPORTS only. Item 37 (encrypted
  memory at rest — the live database) is still a separate,
  blocked decision about a user-held key for the live store.
