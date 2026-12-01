"""Tests for the laptop i18n table (v3.2.0 full Hindi).

Run:  python -m pytest tests/test_strings.py -q
"""

import re

from peter.strings import STRINGS, daypart, get, lang_code

_PLACEHOLDER_RE = re.compile(r"\{([a-z_]+)\}")


def test_every_key_exists_in_both_languages() -> None:
    en_keys = set(STRINGS["en"])
    hi_keys = set(STRINGS["hi"])
    bho_keys = set(STRINGS["bho"])
    assert en_keys == hi_keys == bho_keys, (
        f"keys only in English: {sorted(en_keys - hi_keys - bho_keys)}; "
        f"keys only in Hindi: {sorted(hi_keys - en_keys)}; "
        f"keys only in Bhojpuri: {sorted(bho_keys - en_keys)}"
    )


def test_placeholders_match_between_languages() -> None:
    for key in STRINGS["en"]:
        en_placeholders = set(_PLACEHOLDER_RE.findall(STRINGS["en"][key]))
        hi_placeholders = set(_PLACEHOLDER_RE.findall(STRINGS["hi"][key]))
        bho_placeholders = set(_PLACEHOLDER_RE.findall(STRINGS["bho"][key]))
        assert en_placeholders == hi_placeholders == bho_placeholders, (
            f"{key}: English placeholders {en_placeholders} != "
            f"Hindi placeholders {hi_placeholders} != "
            f"Bhojpuri placeholders {bho_placeholders}"
        )


def test_get_formats_in_both_languages() -> None:
    assert get("time_is", "en", time="05:21 PM") == "It is 05:21 PM."
    assert get("time_is", "hi", time="शाम 5:21") == "अभी शाम 5:21 बजे हैं।"
    assert get("timer_set", "hi", label="5 मिनट") == "5 मिनट का टाइमर लग गया। पूरा होते ही बता दूँगा।"


def test_get_falls_back_to_english_for_unknown_language() -> None:
    assert get("time_is", "fr", time="05:21 PM") == "It is 05:21 PM."


def test_daypart() -> None:
    assert daypart(7, "en") == "Good morning"
    assert daypart(7, "hi") == "सुप्रभात"
    assert daypart(14, "hi") == "नमस्ते"
    assert daypart(19, "hi") == "शुभ संध्या"
    assert daypart(23, "en") == "Good night"


def test_lang_code() -> None:
    assert lang_code("hi-IN") == "hi"
    assert lang_code("en-IN") == "en"
    assert lang_code("en-US") == "en"
