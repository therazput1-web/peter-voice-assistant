# Crash Telemetry — Privacy-Controlled (PETER 5.0 Phase 1, item 1.10)

Crash telemetry that measures stability without collecting personal
data. It exists so the 99%+ crash-free target in the 5.0 brief can
be *measured* — the target is **not met** until it is measured over
real sessions, and this module makes the measurement possible. It
does not claim the rate.

## Design

- **Local-first only.** Telemetry events are appended to a JSONL
  file, `~/.peter/telemetry.jsonl` — the same local-only pattern as
  the crash log (`~/.peter/crashes.jsonl`). There is no reporting
  endpoint, no upload, and no sharing. Opting into *sharing* is
  explicitly out of scope: it does not exist, and any future sharing
  feature must ask for consent again before a single byte leaves the
  machine.
- **One module, reusing what exists.** `peter/telemetry.py` owns
  consent, session markers, structured error records and the
  crash-free-rate calculation. It reuses the consent pattern from
  `peter/reliability.py` (explicit opt-in, default OFF, mode-0600
  consent file), the supervisor `run_supervised` (which forwards
  each crash and each recovery to a telemetry recorder), the
  scrubber `peter/privacy.py: scrub_log_text` (every recorded
  message is scrubbed), and the local-first JSONL pattern of the
  crash log. It does **not** add database tables, so there is no
  schema migration and no risk to the beta crash tables in
  `peter/beta.py`.

## Consent model

- **Default OFF.** A missing consent file, a corrupt file, or
  `{"enabled": false}` all mean NOT opted in. Nothing is recorded
  without an explicit opt-in.
- **Enable / disable:**
  - `python main.py telemetry on` — opt in. The choice is stored in
    `~/.peter/telemetry_consent.json` (mode 0600) with a timestamp
    and a `"scope": "local-only"` marker.
  - `python main.py telemetry off` — opt out. Recording stops from
    the next event. Deleting the consent file has the same effect.
  - `python main.py telemetry status` — shows whether telemetry is
    on, where the consent and log files live, and that sharing is
    "none".
  - `python main.py telemetry summary` — the recorded sessions,
    the crash-free rate, and the error tracking summary.
- **Revocation is immediate.** The consent flag is read fresh on
  every recording call, so opting out stops the very next event.
- **Separate from crash-reporting consent.** The 4.1 crash log
  (`~/.peter/crashes.jsonl`, `peter/reliability.py` item 55) has its
  own opt-in, because telemetry covers more than crash reporting
  (error tracking, sessions) and must be switchable on its own.
  Either flag may be on while the other is off; supervision and
  restarts behave identically either way.

## What is recorded (only while opted in)

| Event | Fields |
|---|---|
| `session_start` | timestamp, random session id, component |
| `session_end` | timestamp, session id, component, status `clean` / `crashed` |
| `error` | timestamp, component, error type (exception class name), scrubbed message (max 200 chars), stack hash, session id |
| `crash` | timestamp, component, `ProcessExit`, exit code, supervised command, scrubbed message, session id |
| `recovery` | timestamp, component, number of restarts the supervisor needed to get back to a clean exit |

- **Stack hash, not a stack trace.** The hash is the first 16 hex
  characters of the SHA-256 of the traceback's function names plus
  the exception type — never file paths, line numbers, or messages.
  The same crash in a different checkout groups under the same
  hash, and the hash itself leaks nothing.
- **Sessions make the rate measurable.** A session is *closed* when
  it has a `session_end` event, or when a later session started
  (superseded without ending = the process died without a clean
  exit). The newest session with no end marker is *in progress* and
  is excluded — it has not decided yet. A closed session is clean
  only when it ended `clean` **and** carries no crash event.
- **Recovery is recorded too.** A clean exit that follows one or
  more supervisor restarts is a `recovery` event, so a crash that
  was recovered from is distinguishable from one that gave up.

## What is NOT recorded

- **No user input.** The recorded message is a scrubbed error
  message, never a query, command, or conversation text.
- **No file paths containing usernames.** The home directory is
  replaced with `~` (`/home/<user>/…` → `~/…`, same for
  `/Users/<user>` and `C:\Users\<user>`).
- **No secrets.** Every message passes through
  `peter/privacy.py: scrub_log_text`, which redacts passwords,
  PINs, OTPs, API keys and tokens (provider prefixes, JWTs,
  `Bearer` tokens, PEM private-key blocks, named assignments, long
  bare tokens — see the G10 note below).
- **No personal data.** No phone numbers, emails, dates of birth,
  PNRs, or any other personal data. The sample user in docs and
  tests is the fictional "Alex" only.
- **No full traces, no environment, no device identifiers.** The
  record is the minimum needed to group and count failures.

## The crash-free rate — and what it is not

`TelemetryRecorder` / `peter/telemetry.py: crash_free_rate` returns
`sessions`, `closed`, `clean`, `crashed`, `in_progress`, `rate`,
`target` (0.99) and `target_met`.

- `rate` is `None` until at least one session has closed — never
  0% or 100% from no data.
- `target_met` stays `None` ("unknown") until 30 sessions have
  closed. One clean session is not evidence of a 99% rate; the
  30-session floor is a measurement rule, stated here so the verdict
  is never read as stronger than the data behind it.
- Supervisor crashes seen outside any session (for example, before
  the assistant wrote its start marker) are counted separately as
  `unattributed_crashes` and do **not** enter the rate — the rate
  is a session rate, and unattributed crashes are reported
  alongside it rather than silently folded in.

## Error tracking

`python main.py telemetry summary` aggregates the recorded errors
by type and by stack hash (top 5 of each) and by component, plus a
count of supervisor recoveries. Repeat crashes group together
under one stack hash without any record ever holding user data.
An empty log reports zeros and `rate: None`, never an invented
rate.

## Security gap G10 — closed by this work

`peter/privacy.py: scrub_log_text` previously covered only
passwords, PINs and OTPs. It now also redacts:

- API keys by provider prefix: `sk-…` (OpenAI, incl. `sk-live-` /
  `sk-test-` / `sk-proj-` / `sk-ant-`), AWS `AKIA…`, GitHub
  `ghp_` / `gho_` / `ghu_` / `ghs_` / `ghr_` / `github_pat_…`,
  Slack `xox…`, Google `AIza…`, Hugging Face `hf_…`, SendGrid
  `SG.…`, npm `npm_…`;
- JSON Web Tokens (`eyJ…` three-part tokens) and
  `Authorization: Bearer <token>` (the scheme stays, the token goes);
- PEM private-key blocks (redacted whole, multi-line);
- named assignments, quoted or unquoted (`api_key = "…"`,
  `token = …`, `access_token`, `secret`, `password`, …);
- long bare tokens (40+ characters) that are not git SHA-1 /
  SHA-256 content hashes and are not part of a URL path.

Honest limits: a long bare token with no recognisable shape is
caught by the bare-token rule, but a secret that looks exactly like
ordinary prose cannot be — the scrubber is a safety net, not a
guarantee, and callers must still avoid logging secrets. The
trace log (`peter/trace.py`) and the assistant's `Heard:` lines
already run through `scrub_log_text`, so the new patterns apply
there automatically.

## What is still missing

- **No real sessions yet.** The rate is unmeasured until opted-in
  sessions actually run on a real device or laptop. Item 1.10 stays
  PARTIAL until the 99%+ target is measured over real sessions.
- **No sharing.** There is no endpoint and no upload; sharing is a
  future decision, not a hidden default.
- **No dashboard panel.** The summary is CLI-only (`telemetry
  summary`); a dashboard panel is future work.
- **Hindi translation is Phase 7 work.** This document and the CLI
  strings are English only.

## Tests

- `tests/test_telemetry.py` — consent default OFF / opt-in-out
  round-trip / 0600 mode / corrupt file; recorder writes nothing
  without consent and writes with consent; sanitising (API key,
  home path, truncation); stack-hash grouping; session counting
  (clean / crashed / superseded / in-progress) and the rate rules
  (None with no sessions, preliminary below 30, verdict at 30);
  summary aggregation; supervisor hook (crash + recovery events
  forwarded, supervision unchanged, nothing recorded without
  consent).
- `tests/memory/test_privacy.py` — scrubbing of API keys and
  tokens by prefix, JWT, Bearer, PEM block, named assignments
  (quoted and unquoted), long bare tokens; legitimate text is not
  mangled (normal sentences, SHA-256 hashes, UUIDs, URLs, git
  SHA-1, placeholder phone numbers).
