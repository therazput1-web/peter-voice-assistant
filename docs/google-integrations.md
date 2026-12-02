# Google integrations — Calendar, Drive, Gmail via official OAuth

Status: **wiring done, not activated.** The providers are real
stdlib-only OAuth2 + real Google API calls, mock-tested
(`tests/test_p5_google_providers.py`, `tests/test_p6_google_oauth.py`).
`available()` stays False until the user supplies their own OAuth
client credentials and completes sign-in. **Activation is blocked
on the user** — no live Google call has been made, no credentials
exist, and nothing here performs a sign-in on its own.

## Setup (user's steps)

1. Opt in: `python main.py phone optin google_calendar on`
   (or `google_drive` / `google_gmail`).
2. In Google Cloud Console, create an OAuth client ID
   (application type **Desktop app**) and save the downloaded JSON
   as `google_client.json` in the profile folder (`~/.peter/profile/`).
3. Complete the sign-in flow in the browser. Tokens are stored
   profile-local only, mode 0600, never in the repo (see
   `.gitignore`: `google_client.json`, `google_token*.json`).

`google_setup_status(name)` reports the exact missing piece
(`opted_in` / `client_configured` / `token_configured` /
`available` / `next_step`) without touching the network.

## Scopes — minimum per service (least privilege)

| Service | Scopes requested | Why these, and nothing more |
|---|---|---|
| Calendar | `calendar.readonly` | The provider only lists events; it never writes. |
| Drive | `drive.metadata.readonly` + `drive.file` | Listing every file's metadata needs the readonly scope (`drive.file` alone only sees files the app created); creating files needs `drive.file`. No full-drive scope. |
| Gmail | `gmail.metadata` + `gmail.send` | Peter only reads headers (sender / subject / date — the same header-only rule as the IMAP path), never bodies, so `gmail.readonly` would be broader than needed; `gmail.send` covers the confirmed send. No full-mailbox scope. |

The scope tuples are pinned by test
(`test_scopes_are_pinned_to_the_minimum`) so a scope can only be
widened deliberately. Each provider requests exactly its own
scopes. See `GOOGLE_SCOPES` in `peter/android/integrations.py`.

## Token lifecycle

- One token file per service: `google_token_calendar.json`,
  `google_token_drive.json`, `google_token_gmail.json` (mode 0600).
  A refresh token carries exactly the scopes its own sign-in
  granted — sharing one file across services would hand each
  service a token scoped for another (Calendar calls with a
  Drive-scoped token fail with 403). The plain `google_token.json`
  name is kept only as the legacy default for direct `GoogleOAuth`
  use.
- `access_token()` returns the stored access token while fresh
  and refreshes it 60 s before expiry. A missing or malformed
  `expires_in` in Google's answer falls back to 3600 s instead of
  crashing.
- **Revoked grant:** when Google answers a refresh with
  `invalid_grant` (HTTP 400), the grant is dead — revoked by the
  user, expired, or issued for a deleted client. The stored token
  is deleted at once and `reauth_required()` reports True, so
  `available()` flips back to False with a "sign in again"
  message instead of claiming the service is ready. A fresh
  sign-in clears the flag.
- **Transient failures** (network down, 5xx, `invalid_client`)
  keep the stored token: the grant may still be good, and the
  next call retries the refresh.
- Tokens are never logged. `revoke()` revokes at Google and
  deletes the local file.

## Error handling

- Every Google API call has a 15 s timeout (same as Gmail IMAP).
- A 401 refreshes the access token once and retries the call.
- A 429 / 403 / 5xx is raised after exactly one attempt — never
  retried automatically, so there is no retry storm. A 429
  message carries Google's `Retry-After` wait ("Google is
  rate-limiting requests — try again in N seconds") so the user
  knows when to retry.
- `GoogleApiError` carries `status` and Google's machine-readable
  `error` code (e.g. `invalid_grant`) so callers can tell a dead
  grant from a transient failure.

## `available()` semantics

`available()` is a **local** check on purpose (no network): False
without the opt-in, without client credentials, or without a
stored refresh token; True only when all three are present. The
live check happens on first API use — a dead grant found then
deletes the token, so the next `available()` call is False.
It never returns True on a guess, and it never performs a sign-in.

## Gmail — two paths

- **IMAP + app password** (`peter/gmail.py`, behind the `email`
  opt-in): the established path, used by the voice tool.
  Headers only, nonce-confirmed sends.
- **Gmail API** (`GoogleGmailProvider`, behind the new
  `google_gmail` opt-in): `unread_count` /
  `latest_unread` (headers only, `format=metadata`, with the same
  `injection_flagged` quarantine as the IMAP path) /
  `send_message` (low-level send — any voice wiring must confirm
  first through the nonce flow in `peter.confirm`, exactly like
  the IMAP send). Gated helpers: `google_gmail_unread`,
  `google_gmail_latest`, `google_gmail_send`.

## What is still blocked

- The user's own OAuth client credentials + completed sign-in
  per service (see Setup). Until then every provider reports
  `available() == False` with the exact missing step.
- No live Google call has been made; the providers are
  mock-tested only.
- The voice tools surface Google Calendar / Drive availability
  only (`peter/tools/calendar.py`, `peter/tools/phone_drive.py`);
  no voice command lists Google events/files yet, and the Gmail
  API provider is not wired into the voice email tool (the IMAP
  path is).
