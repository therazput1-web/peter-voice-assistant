"""Hinglish routing fixes (PETER 5.0, Phase 3, task 3.3).

Filler-word stripping for arithmetic, the "do" -> "2" gate, the
"kya haal hai" greeting, and the "kon" spelling variant.
"""

from peter.hinglish import normalize


def test_filler_words_stripped_for_arithmetic() -> None:
    # ns26-ns29: filler words / false starts broke the arithmetic
    # branch ("calculate 45 * 12 umm" never reached the calculator).
    assert normalize("calculate 45 * 12 umm") == "calculate 45 * 12"
    assert normalize("umm calculate 45 * 12") == "calculate 45 * 12"
    assert normalize("calculate 100 - 37 umm") == "calculate 100 - 37"
    assert normalize("uh calculate 45 * 12 ah") == "calculate 45 * 12"


def test_repeated_keyword_collapsed() -> None:
    # ns28: "calculate calculate 45 * 12" — a repeated command word.
    assert normalize("calculate calculate 45 * 12") == "calculate 45 * 12"
    # Ordinary repeated words are left alone.
    assert normalize("ha ha") == "ha ha"


def test_do_not_mapped_to_2_by_slang_particles() -> None:
    # hs43/hs44: the mere presence of a filler ("yaar", "please")
    # proved the query "Hindi" to the number gate, so "do" became
    # "2" and "what can you do" became "what can you 2".
    assert normalize("what can you do yaar") == "what can you do"
    assert normalize("what can you do please") == "what can you do"
    assert normalize("what can you do") == "what can you do"
    # A real Hindi "do" still maps to 2 when Hindi is present.
    assert normalize("do ghante") == "2 ghante"


def test_kya_haal_hai_is_a_greeting() -> None:
    # hs42/hs45: "kya haal hai" ("how are you") routes to hello.
    assert normalize("kya haal hai") == "hello"
    assert normalize("kya haal hai bhai") == "hello"
    assert normalize("kya haal hain") == "hello"


def test_tum_kon_ho_variant() -> None:
    # mp40: "kon" is the common Romanization of कौन alongside
    # "kaun" — it must not be read as a typo of "kyon" ("why").
    assert normalize("tum kon ho") == "who are you"
    assert normalize("tum kaun ho") == "who are you"


def test_hinglish_misspellings_route() -> None:
    assert normalize("paanch plas teen kitna hai") == "5 plus 3 how much"
    assert normalize("tym kya hai") == "time"
    assert normalize("tym batao") == "time"
    assert normalize("samae kya hai") == "time"
    assert normalize("aaj ki daet kya hai") == "today ki date what"
    assert normalize("aaj ki tareek kya hai") == "today ki date what"
    assert normalize("daet batao") == "date"
    assert normalize("jok sunao") == "tell me a joke"
    assert normalize("flip a con") == "flip a coin"
    assert normalize("namste") == "hello"
    assert normalize("helo") == "hello"


def test_expense_category_chai_not_a_number() -> None:
    # "kharcha 100 chai" was normalised to "expense 100 6": the
    # fuzzy corrector rewrote "chai" to the Hindi number word
    # "chhe" and the number swap then made it "6", so the expense
    # was saved under the note "6" instead of "chai".
    assert normalize("kharcha 100 chai") == "expense 100 chai"
    assert normalize("add expense 50 chai") == "add expense 50 chai"
    assert normalize("kharcha 100 chai umm") == "expense 100 chai"
    assert normalize("umm kharcha 100 chai") == "expense 100 chai"


def test_mujhe_motivate_karo_routes_to_quote() -> None:
    # cm38: "mujhe motivate karo" became "me motivate do" (word
    # order), which matches no keyword of the quote tool, so it
    # fell through to a "Did you mean 'motivate me'?" suggestion.
    # Same phrase-table pattern as "mujhe hasao".
    assert normalize("mujhe motivate karo") == "motivate me"
    assert normalize("mujhe motivate") == "motivate me"
    assert normalize("motivate karo") == "motivate me"


def test_bhojpuri_tuhar_and_discourse_fillers() -> None:
    # bh43: "tuhar" (Bhojpuri "your", variant of "tohar") was read
    # as a typo of "that", so "tuhar naam ka ba" ("what is your
    # name") never routed. "theek" ("okay") and "chalo" ("let's
    # go") are discourse fillers in the "yaar"/"please" class:
    # unmapped, the corrector rewrote them ("theek" -> "thank",
    # "chalo" -> "call").
    assert normalize("tuhar naam ka ba") == "your name ka ba"
    assert normalize("tohar naam ka ba") == "your name ka ba"
    assert normalize("theek hai time batao") == "time"
    assert normalize("chalo time batao") == "time"


def test_apna_naam_batao_phrase_survives_batao_strip() -> None:
    # cm44: the trailing-"batao" strip ran BEFORE the phrase pass,
    # so "apna naam batao" became "apna naam" and its phrase
    # ("what is your name") never matched — the reply was a "Did
    # you mean 'apna naam'?" suggestion. Phrases match first now;
    # a leftover trailing "batao" is still stripped afterwards
    # ("calculate 7 * 9 batao", "weather Delhi ka batao").
    assert normalize("apna naam batao") == "what is your name"
    assert normalize("mera naam batao") == "what is my name"
    assert normalize("calculate 7 * 9 batao") == "calculate 7 * 9"
    assert normalize("weather Delhi ka batao") == "weather delhi ka"
    assert normalize("time batao") == "time"


def test_tell_me_who_you_are_routes_to_introduce() -> None:
    # mr38: "tell me who you are" does not contain the introduce
    # keyword "who are you" ("who you are" vs "who are you"), so
    # it fell through to a "Did you mean 'tell me about me'?"
    # suggestion. The phrase maps the natural word order onto
    # the keyword.
    assert normalize("tell me who you are") == "who are you"


def test_hindi_words_not_rewritten_as_typos() -> None:
    # Common Hindi words must survive normalisation ("aur" -> "are"
    # and "mein" -> "mean" were both real corruptions).
    assert normalize("aur batao") == "and"
    assert normalize("delhi mein mausam kaisa hai") == "delhi in weather"
    assert normalize("mere notes me dbms kya hai") == "my notes me dbms what"


def test_existing_normalize_behaviour_unchanged() -> None:
    # Guards against regressions in the previously passing cases.
    assert normalize("time batao") == "time"
    assert normalize("joke sunao") == "tell me a joke"
    assert normalize("mausam kaisa hai") == "weather"
    assert normalize("mera naam kya hai") == "what is my name"
    assert normalize("mera kharcha kitna hua") == "how much have i spent"
    assert normalize("alarm lagao 7 baje") == "set alarm 7 o'clock"
    assert normalize("paanch minute ka timer lagao") == "5 minute ka set timer"
    assert normalize("mujhe hasao") == "tell me a joke"
    assert normalize("what is the time") == "what is the time"
    assert normalize("tell me a joke") == "tell me a joke"
    assert normalize("") == ""


def test_do_is_a_number_only_before_a_quantity() -> None:
    # "do" is the Hindi number 2 AND the English auxiliary. The old
    # gate (any Hindi word anywhere) turned "what can you do batao"
    # into "what can you 2 tell" (cm45). Now "do" maps to "2" only
    # before a quantity word, a unit or an operator.
    assert normalize("do ghante") == "2 ghante"
    assert normalize("do plus teen kitna hai") == "2 plus 3 how much"
    assert normalize("do baje") == "2 o'clock"
    assert normalize("what can you do batao") == "what can you do"
    assert normalize("what can you do yaar") == "what can you do"
    assert normalize("what can you do") == "what can you do"


def test_trailing_batao_stripped() -> None:
    # A trailing "batao" is an imperative filler: left in place it
    # broke the arithmetic parser ("calculate 7 * 9 tell", cm06)
    # and polluted names ("weather Delhi ka batao" -> city "delhi
    # ka tell"). An English trailing "tell" is never touched.
    assert normalize("calculate 7 * 9 batao") == "calculate 7 * 9"
    assert normalize("weather Delhi ka batao") == "weather delhi ka"
    assert normalize("time batao") == "time"
    assert normalize("what did you tell") == "what did you tell"


def test_hota_and_ko_mappings() -> None:
    # "hota" is the copula (like "hai"): "8 times 7 kitna hota
    # hai" must reach the calculator as "8 times 7 how much"
    # (cm01). "ko" is the postposition "to": "5 km ko miles me
    # badlo" must reach the unit parser as "5 km to miles ..."
    # (cm13-cm18). "me" stays untouched (English pronoun too).
    assert normalize("8 times 7 kitna hota hai") == "8 times 7 how much"
    assert normalize("5 km ko miles me badlo") == "5 km to miles me change"
    assert normalize("10 miles ko kilometers me convert karo") == (
        "10 miles to kilometers me convert do"
    )
    assert normalize("1 kg ko pounds me convert karo") == (
        "1 kg to pounds me convert do"
    )
