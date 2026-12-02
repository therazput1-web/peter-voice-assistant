# Good-first-issue labels

Labels on the Peter repo
(`therazput1-web/peter-voice-assistant`) — what each one means, and
the rules for using them. See also [`CONTRIBUTING.md`](../CONTRIBUTING.md).

## The label set

These are GitHub's standard default labels, with GitHub's default
colours and descriptions, verified live on the repo on 2 Dec 2026.
Nothing here is custom.

| Label | Colour | What it means |
|---|---|---|
| `accessibility` | `#f143ab` | Barrier affecting people with disabilities |
| `bug` | `#d73a4a` | Something isn't working |
| `documentation` | `#0075ca` | Improvements or additions to documentation |
| `duplicate` | `#cfd3d7` | This issue or pull request already exists |
| `enhancement` | `#a2eeef` | New feature or request |
| `good first issue` | `#7057ff` | Good for newcomers |
| `help wanted` | `#008672` | Extra attention is needed |
| `invalid` | `#e4e669` | This doesn't seem right |
| `question` | `#d876e3` | Further information is requested |
| `wontfix` | `#ffffff` | This will not be worked on |

## The `good first issue` rule

`good first issue` applies **only** to a real issue that already
exists and is genuinely beginner-friendly:

- **Small and scoped** — one file or one small area, a clear
  definition of done, no open design question.
- **No device, account, key, or maintainer decision needed** — if
  the fix can only be verified on a real phone, needs a Google/HF
  account, an API key, or the maintainer's go-ahead, it is not a
  good first issue, however small it looks.
- **Never invented** — do not create an issue just to have
  something to label. The label describes an issue; it is not a
  reason to open one. No fake users, no fake feedback, no
  placeholder issues.
- **Honest scope** — if the issue turns out to be bigger than it
  looked, remove the label and say why in a comment instead of
  leaving a newcomer stuck.

Good candidates are usually `documentation` fixes, small test
additions, and typo/wording corrections with a verified fix. Bad
candidates are anything in the Phase 5 / Section 11 blocked lists
(devices, accounts, launches, audits) and anything touching a PIN
gate, a confirmation gate, or a permission check.

## A note on the duplicate label

The repo also carries a second label, `good-first-issue`
(hyphenated, same colour `#7057ff`, same description "Good for
newcomers"). It is **not** a GitHub default — it is a duplicate of
`good first issue` that someone created alongside the standard one.
Use the standard **`good first issue`** (with spaces) for all new
labelling. The hyphenated duplicate is left in place for now;
removing it is a maintainer decision, so it is not deleted here.

## Current state

As of 2 Dec 2026 there are **zero open issues** on the repo, so no
label is currently applied to anything. When the first real,
scoped, beginner-friendly issue is opened, `good first issue` can
be applied to it — that is the moment this label set starts doing
work, not before.
