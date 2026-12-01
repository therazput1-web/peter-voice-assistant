"""Bank-SMS expense parser (v3.6.0, A10) — pure logic, fixtures only.

Indian bank/UPI apps text you after every transaction; this module
turns one of those SMS into a *pending* expense Peter can show for
approval — it never saves anything by itself. It is the same pattern
Ind Pocket, Khata and Expensio use, with Peter's three hard rules
baked into the code:

1. **Only financial senders.** The sender ID must match a known
   Indian bank / UPI-app pattern. Personal senders are rejected
   outright — Peter never parses a chat message.
2. **Never OTPs.** Any body containing "OTP" is rejected outright,
   before anything else is looked at.
3. **Never log the body.** The parser takes the body, returns the
   extracted fields, and never writes it anywhere. The returned
   dict contains amount, merchant, account-last-4, type and a
   suggested category — never the full text.

No real SMS is needed or wanted to test this: the suite runs on
~40 synthetic fixtures (HDFC/SBI/ICICI/Axis/Kotak/GPay/PhonePe/
Paytm formats + OTPs + personal messages + edge cases).
"""

from __future__ import annotations

import re

from .injection import contains_instruction, strip_instructions

#: Sender IDs of major Indian banks / UPI apps (6-char IDs; the
#: network prefixes them, e.g. "VM-HDFCBK" — stripped before matching).
BANK_SENDER_PATTERNS = (
    "HDFCBK", "SBIBNK", "SBIINB", "ICICIB", "AXISBK", "KOTAKB",
    "YESBNK", "PNB", "BOB", "IDFCFB", "FEDERAL", "INDUSBK",
    "UNIONB", "CANBNK", "BOI", "CENTRLBK", "IOB", "UCOBNK",
    "GPAYIN", "GOOGLEPAY", "PHONPE", "PHONEPE", "PAYTMB", "PAYTM",
    "BHIMUPI", "AMAZONP", "WHATSAPP",  # WhatsApp Pay sender id
)

#: Amount: "Rs.500", "Rs 1,00,000", "INR 500.00", "Rs.500.50".
_AMOUNT_RE = re.compile(
    r"(?:Rs\.?|INR)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", re.IGNORECASE
)
#: Account last-4: "A/c XX1234", "Acct ...1234", "a/c no. XX1234".
_ACCOUNT_RE = re.compile(
    r"(?:A/c|Acct|Account)(?:\s+No\.?)?\s*(?:XX|\*|x)*\s*(\d{4})",
    re.IGNORECASE,
)
_DEBIT_WORDS = ("debited", "debit", "paid", "sent", "spent", "withdrawn", "deducted")
_CREDIT_WORDS = ("credited", "credit", "received", "deposited", "refund")

#: Merchant/payee keywords -> suggested category (user-correctable).
#: Order matters: "metro card recharge" is a recharge, not a trip,
#: so Recharge is checked before Transport.
CATEGORY_KEYWORDS = {
    "Food": ("swiggy", "zomato", "dominos", "pizza", "kfc", "mcdonald",
             "restaurant", "cafe", "food", "blinkit", "zepto", "dunzo"),
    "Recharge": ("recharge", "jio", "airtel", "vi ", "vodafone", "bsnl"),
    "Transport": ("uber", "ola", "rapido", "metro", "irctc", "petrol",
                  "fuel", "fastag", "parking"),
    "Shopping": ("amazon", "flipkart", "myntra", "ajio", "meesho",
                 "bigbasket", "dmart", "kirana"),
    "Entertainment": ("netflix", "spotify", "hotstar", "prime video",
                      "bookmyshow", "youtube", "pvr", "cinema"),
    "Utilities": ("electricity", "bescom", "tata power", "water bill",
                  "broadband", "gas"),
    "Health": ("hospital", "pharmacy", "apollo", "medplus", "doctor",
               "clinic"),
    "Education": ("school", "college", "university", "fees", "course",
                  "tuition"),
}

_SENDER_PREFIX_RE = re.compile(r"^(?:AD|BP|VM|JM|VK|DM|TM)-", re.IGNORECASE)


def normalise_sender(sender: str) -> str:
    """Upper-case sender ID without the network prefix."""
    return _SENDER_PREFIX_RE.sub("", (sender or "").strip().upper())


def is_bank_sender(sender: str) -> bool:
    """True when ``sender`` is a known bank/UPI-app sender ID."""
    sender = normalise_sender(sender)
    return any(pattern in sender for pattern in BANK_SENDER_PATTERNS)


def rejection_reason(sender: str, body: str) -> str | None:
    """Why this SMS must not be parsed (None = it may be parsed)."""
    body = body or ""
    if re.search(r"\botp\b", body, re.IGNORECASE):
        return "otp"
    if not is_bank_sender(sender):
        return "not-a-bank-sender"
    if not _AMOUNT_RE.search(body):
        return "no-amount"
    low = body.lower()
    if not any(word in low for word in _DEBIT_WORDS + _CREDIT_WORDS + ("upi",)):
        return "no-transaction-keyword"
    return None


def _extract_amount(body: str) -> float | None:
    match = _AMOUNT_RE.search(body or "")
    if not match:
        return None
    try:
        return float(match.group(1).replace(",", ""))
    except ValueError:
        return None


def _extract_account(body: str) -> str | None:
    match = _ACCOUNT_RE.search(body or "")
    return match.group(1) if match else None


#: Words that trail a merchant name but are not part of it.
_TRAILING_WORDS = ("ride", "purchase", "payment", "booking", "fee",
                   "consultation", "bill", "for")


def _extract_merchant(body: str) -> str | None:
    """Merchant/payee, best effort: UPI ref, \"to X\", \"towards X\",
    \"for X purchase\", \"at X\", \"from X\"."""
    text = body or ""
    # "Dr. Sharma" must not end the name at the abbreviation's dot.
    text = re.sub(r"\b(Dr|Mr|Mrs|Ms)\.", r"\1", text)
    # UPI reference format: UPI/123456789012/SWIGGY/...
    match = re.search(r"UPI/\d+/([^/]+)/", text, re.IGNORECASE)
    if match:
        return match.group(1).strip().title()
    terminator = r"(?:\s+on\s|\s+via\s|\s+using\s|\s+UPI|\s+Avl|\.|$)"
    # (pattern, flags): the "for" pattern is case-sensitive on
    # purpose — with IGNORECASE its [A-Z] would also match the
    # lowercase "for recharge of ..." and return garbage.
    patterns = [
        (r"\bpaid to\s+([A-Za-z][A-Za-z0-9 .&'\-]+?)" + terminator, re.IGNORECASE),
        (r"\bto\s+([A-Za-z][A-Za-z0-9 .&'\-]+?)" + terminator, re.IGNORECASE),
        (r"\btowards\s+([A-Za-z][A-Za-z0-9 .&'\-]+?)" + terminator, re.IGNORECASE),
        # "for Apollo Pharmacy purchase": the merchant starts with a
        # capital (a lowercase "for recharge of ..." is not a merchant).
        (r"\bfor\s+([A-Z][A-Za-z0-9 .&'\-]+?)(?:\s+purchase|\s+payment|\s+booking|\.|$)", 0),
        (r"\bat\s+([A-Za-z][A-Za-z0-9 .&'\-]+?)" + terminator, re.IGNORECASE),
        (r"\bfrom\s+([A-Za-z][A-Za-z0-9 .&'\-]+?)" + terminator, re.IGNORECASE),
    ]
    for pattern, flags in patterns:
        match = re.search(pattern, text, flags)
        if match:
            name = match.group(1).strip().strip(".")
            # Drop trailing date-ish words the regex may have caught.
            name = re.sub(r"\s+\d{1,2}-[A-Za-z]{3}-\d{2}.*$", "", name).strip()
            # Drop trailing generic words ("Ola Cabs ride", "Apollo
            # Pharmacy purchase", "Dr Sharma Clinic consultation fee").
            words = name.split()
            while words and words[-1].lower() in _TRAILING_WORDS:
                words.pop()
            name = " ".join(words)
            if name and len(name) > 1:
                return name.title()
    return None


def suggest_category(merchant: str | None, body: str = "") -> str:
    """Category from the merchant name (or the body); "Other" by default."""
    haystack = f"{merchant or ''} {body or ''}".lower()
    for category, keywords in CATEGORY_KEYWORDS.items():
        if any(keyword in haystack for keyword in keywords):
            return category
    return "Other"


def parse_sms(sender: str, body: str, date: str | None = None) -> dict | None:
    """Parse one bank/UPI SMS into a *pending* expense, or None.

    Returns None (with the reason available from
    :func:`rejection_reason`) for OTPs, personal senders, and
    messages without an amount or a transaction keyword. The result
    is pending: it must be approved before it ever enters
    ``expenses.json``. The full SMS body is never in the result.

    The SMS body is UNTRUSTED data (item 46): ``injection_flagged``
    is True when it contains an injected-instruction line. A flagged
    message is quarantined — the autopilot never auto-applies it
    (see ``sms_autopilot``) — and the merchant name is stripped of
    instruction-looking text, so a smuggled command can never ride
    into the expense note and from there into a prompt. Clean
    messages are unchanged.
    """
    if rejection_reason(sender, body) is not None:
        return None
    amount = _extract_amount(body)
    if amount is None:
        return None
    low = (body or "").lower()
    tx_type = "credit" if any(w in low for w in _CREDIT_WORDS) else "debit"
    merchant = _extract_merchant(body)
    flagged = contains_instruction(body)
    if flagged and merchant:
        # A merchant name pulled out of an injected line is not a
        # merchant — drop it rather than store the attacker's text.
        merchant = strip_instructions(merchant).strip() or None
    return {
        "pending": True,
        "type": tx_type,
        "amount": amount,
        "merchant": merchant,
        "account_last4": _extract_account(body),
        "category": suggest_category(merchant, body),
        "sender": normalise_sender(sender),
        "date": date,
        "injection_flagged": flagged,
    }
