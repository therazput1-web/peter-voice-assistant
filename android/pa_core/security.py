"""Link-safety + password-strength checks (Termux phone assistant).

Extracted verbatim from ``android/peter_android.py`` (Phase 1, F1.1).
Rule-based only — the link is never opened. Same rules as the
Telegram Cyber Safety Bot (SAFE / SHAK / KHATRA).
"""

from __future__ import annotations

import re

# Link safety check — rule-based, never opens the link.
# Same rules as the Telegram Cyber Safety Bot (SAFE / SHAK / KHATRA).
# No API key on the phone, so this is rule-based only.
# --------------------------------------------------------------------------

URL_RE = re.compile(r"https?://[^\s]+", re.IGNORECASE)
SHORTENERS = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "is.gd", "cutt.ly", "shorte.st", "adf.ly", "rebrand.ly", "s.id"}
RISKY_TLDS = {"xyz", "top", "club", "online", "site", "buzz", "tk", "ml", "ga", "cf", "gq"}
BRANDS = ["google", "amazon", "flipkart", "paytm", "phonepe", "sbi", "hdfc", "icici", "irctc", "whatsapp", "telegram", "facebook", "instagram"]
TEXT_FLAGS = [
    ("otp", "OTP maang raha hai"),
    ("password", "Password maang raha hai"),
    ("pin", "PIN maang raha hai"),
    ("urgent", "Jaldi karne ka pressure bana raha hai"),
    ("turant", "Jaldi karne ka pressure bana raha hai"),
    ("blocked", "Account block hone ki dhamki de raha hai"),
    ("block ho", "Account block hone ki dhamki de raha hai"),
    ("prize", "Inaam/lottery ka lalach de raha hai"),
    ("lottery", "Inaam/lottery ka lalach de raha hai"),
    ("inaam", "Inaam/lottery ka lalach de raha hai"),
    ("congratulations", "Inaam/lottery ka lalach de raha hai"),
    ("kyc", "KYC ke naam par details maang raha hai"),
    ("verify your account", "Account verify ke naam par details maang raha hai"),
    ("job", "Naukri ke naam par paise/details maang sakta hai"),
    ("earn money", "Paise kamane ka lalach de raha hai"),
]


def rule_check_url(url):
    """Return (score, [reasons]) without opening the link. Higher = riskier."""
    import urllib.parse

    reasons = []
    score = 0
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return 2, ["Link ka format hi galat lag raha hai"]
    host = (parsed.netloc or "").lower().split("@")[-1].split(":")[0]
    if parsed.scheme == "http":
        score += 2
        reasons.append("https nahi hai, sirf http hai (data secure nahi)")
    if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", host or ""):
        score += 3
        reasons.append("Link me IP address hai, naam nahi (aam taur par shak wala)")
    if "xn--" in host:
        score += 2
        reasons.append("Link me ajeeb characters (punycode) hain")
    if host in SHORTENERS:
        score += 2
        reasons.append("Short link hai, asli address chhupa hai")
    tld = host.rsplit(".", 1)[-1] if "." in host else ""
    if tld in RISKY_TLDS:
        score += 1
        reasons.append(f".{tld} domain aksar fraud me use hota hai")
    if host.count(".") >= 3:
        score += 1
        reasons.append("Bahut zyada sub-domain hain (nakli site jaisa lagta hai)")
    if len(url) > 120:
        score += 1
        reasons.append("Link bahut lamba hai")
    for brand in BRANDS:
        if brand in host and not host.endswith(brand + ".com") and not host.endswith(brand + ".in"):
            score += 3
            reasons.append(f"'{brand}' naam use kar raha hai par asli {brand} site nahi lagti")
    return score, reasons


def rule_check_text(text):
    low = text.lower()
    return [reason for word, reason in TEXT_FLAGS if word in low]


def check_link(text):
    """Check a message/link. Returns (verdict, [reasons]). Never opens the link.

    Rule-based only (no API key on the phone): SAFE, SHAK or KHATRA.
    """
    urls = URL_RE.findall(text)
    all_reasons = []
    top_score = 0
    for url in urls:
        score, reasons = rule_check_url(url)
        top_score = max(top_score, score)
        all_reasons.extend(reasons)
    text_reasons = rule_check_text(text)
    if text_reasons:
        top_score = max(top_score, 2)
        all_reasons.extend(text_reasons)
    seen = set()
    reasons = [r for r in all_reasons if not (r in seen or seen.add(r))]
    if top_score >= 3:
        verdict = "KHATRA"
    elif reasons:
        verdict = "SHAK"
    else:
        verdict = "SAFE"
    return verdict, reasons


# --------------------------------------------------------------------------
# Password strength — counted in memory only, never stored or sent anywhere.
# --------------------------------------------------------------------------

def password_strength(password: str):
    """Rate a password. Returns (score 0-5, label, [tips])."""
    score = 0
    tips = []
    length = len(password)
    if length >= 12:
        score += 2
    elif length >= 8:
        score += 1
    else:
        tips.append("Make it at least 12 characters long")
    has_lower = any(c.islower() for c in password)
    has_upper = any(c.isupper() for c in password)
    has_digit = any(c.isdigit() for c in password)
    has_symbol = any(not c.isalnum() for c in password)
    if has_lower and has_upper:
        score += 1
    else:
        tips.append("Mix capital and small letters")
    if has_digit:
        score += 1
    else:
        tips.append("Add some numbers")
    if has_symbol:
        score += 1
    else:
        tips.append("Add a symbol like ! @ # $")
    if score >= 4:
        label = "Strong"
    elif score >= 2:
        label = "Medium"
    else:
        label = "Weak"
    return score, label, tips


# --------------------------------------------------------------------------
