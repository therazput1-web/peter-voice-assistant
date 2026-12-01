# Code of Conduct

Peter is a personal voice assistant used by real people on their own
devices. Contributors are expected to keep it that way: honest,
private by default, and safe to run.

## Our standards

- **Be honest.** Never fake a capability, a result, or a status. If a
  model, key, permission or device is missing, say so plainly.
- **Respect privacy.** No real personal data in code, tests, fixtures,
  screenshots or docs — no real names, phone numbers, email addresses,
  PNRs, tokens, keys, passwords or OTPs. Test fixtures use placeholders
  only (for example, the sample user "Alex").
- **Keep the PIN the real protection.** The speaker/voice check is
  experimental and fails closed. Never let a new feature treat a voice
  match as a password, and never weaken the PIN gate on a sensitive
  action (call, SMS send, UPI, expense delete).
- **No UPI PIN, ever.** No contribution may ask for, store, type or
  handle a UPI PIN. Peter opens a prefilled `upi://pay` link and the
  user pays inside the UPI app.
- **Be kind and constructive** in reviews and discussions. Disagree
  with the idea, not the person.

## Unacceptable behaviour

Harassment, discrimination, threats, publishing anyone's private
information, or deliberately adding a deceptive, unsafe or
privacy-breaking feature.

## Enforcement

Behaviour that breaks this code may be reported to the maintainers
by opening an issue. Maintainers may remove offending content and,
for repeated or serious violations, decline further contributions
from the person involved. Enforcement decisions are made by the
maintainers and are final for this repository.
