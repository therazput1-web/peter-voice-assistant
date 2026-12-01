## What does this PR do?

<!-- One or two sentences. Link the tracker row (e.g. 3H.58) or issue. -->

## How was it tested?

<!-- Commands run and their real results, e.g. `pytest tests/test_x.py -q`
with the passed/failed counts. Do not claim a feature works unless it was
implemented AND tested. -->

- [ ] Full suite green (`pytest -q` in `~/workspace/peter-test-venv`)
- [ ] `ruff check` clean

## Honesty checklist

- [ ] No fake implementation or placeholder — every claimed feature is
      implemented and tested, or is marked as blocked with the reason.
- [ ] No real personal data (names, phones, emails, PNRs, tokens, keys)
      in code, tests, fixtures or docs. Test fixtures use placeholders
      (e.g. "Alex").
- [ ] No new network call, cloud service or upload without saying so
      here and getting it agreed first.
- [ ] The PIN gate on sensitive actions is not weakened, and voice
      recognition is not used as authorisation for anything sensitive.
- [ ] No UPI PIN is asked for, stored, typed or handled.
- [ ] `docs/CHANGELOG.md` updated (for a significant change).
- [ ] Rollback path preserved for risky changes (what to revert, and
      what breaks if this is reverted).
