"""Phonetic / fuzzy normalisation before routing (PETER 5.0, Phase 3, task 3.3).

A misspelled command word must EXECUTE the skill, never fall through
to a "Did you mean …?" suggestion (a suggestion counts as a benchmark
failure). And a correct word must pass through untouched — a
normaliser that corrupts valid input ("cab" -> "cube") is worse than
no normaliser.
"""

from peter.router import (
    correction_candidates,
    edit_distance,
    fuzzy_correct_word,
    fuzzy_normalize,
    route,
    soundex,
)


def test_edit_distance_transposition_counts_as_one() -> None:
    # Adjacent transposition: one edit, not two — otherwise "daet"
    # loses to "data" and "sqaure" loses to "share".
    assert edit_distance("daet", "date") == 1
    assert edit_distance("sqaure", "square") == 1
    assert edit_distance("calulate", "calculate") == 1
    assert edit_distance("kitten", "sitting") == 3  # capped: more than 2
    assert edit_distance("same", "same") == 0


def test_soundex_groups_soundalikes() -> None:
    assert soundex("tym") == soundex("time")
    assert soundex("wut") == soundex("what")
    assert soundex("kon") == soundex("kaun")
    assert soundex("plas") == soundex("plus")
    assert soundex("plas") != soundex("plan")


def test_fuzzy_correct_word_benchmark_typos() -> None:
    assert fuzzy_correct_word("tyme") == "time"
    assert fuzzy_correct_word("tym") == "time"
    assert fuzzy_correct_word("wut") == "what"
    assert fuzzy_correct_word("samae") == "samay"
    assert fuzzy_correct_word("daet") == "date"
    assert fuzzy_correct_word("calculet") == "calculate"
    assert fuzzy_correct_word("calclate") == "calculate"
    assert fuzzy_correct_word("calulate") == "calculate"
    assert fuzzy_correct_word("convirt") == "convert"
    assert fuzzy_correct_word("kilomters") == "kilometers"
    assert fuzzy_correct_word("myles") == "miles"
    assert fuzzy_correct_word("squar") == "square"
    assert fuzzy_correct_word("sqaure") == "square"
    assert fuzzy_correct_word("jok") == "joke"
    assert fuzzy_correct_word("coyn") == "coin"
    assert fuzzy_correct_word("namste") == "namaste"
    assert fuzzy_correct_word("namastey") == "namaste"
    assert fuzzy_correct_word("helo") == "hello"
    assert fuzzy_correct_word("plas") == "plus"
    assert fuzzy_correct_word("tareek") == "tareekh"


def test_fuzzy_correct_word_never_touches_real_words() -> None:
    # Correct words pass through untouched — this is the correctness
    # gate (cross-worker finding, 2 Dec 2026): "cab" -> "cube",
    # "booking" -> "book inch", "prepare" -> "par par" must never
    # happen again.
    for word in ("cab", "booking", "prepare", "sun", "new", "top",
                 "time", "date", "coin", "hotel", "flight", "taxi",
                 "con", "the", "what", "france", "london"):
        assert fuzzy_correct_word(word) is None, word


def test_fuzzy_correct_word_never_touches_loanwords() -> None:
    # Indian-English loanwords the google-10000 list misses. Before
    # the _INDIAN_WORDS guard these were "corrected" into nearby
    # command/Hindi words: "chai" -> "chhe" (6), "roti" -> "root",
    # "daal" -> "daily", "chaat" -> "chaar" (4), "sari" -> "share",
    # "paan" -> "paani", "chole" -> "close", "ladoo" -> "lagao",
    # "thali" -> "thank", "dhaba" -> "data", "kurta" -> "karna",
    # "kebab" -> "kab", "naan" -> "naam", "dosa" -> "does",
    # "barfi"/"bhaji" -> "baaki", "misal" -> "mitao", "bhel" ->
    # "bhool", "puri" -> "pair". All are real words and must
    # survive normalisation untouched.
    for word in ("chai", "roti", "daal", "dosa", "naan", "kebab",
                 "thali", "dhaba", "kurta", "sari", "paan", "chole",
                 "ladoo", "barfi", "bhaji", "misal", "bhel", "chaat",
                 "puri", "sabzi", "paneer", "idli", "samosa", "lassi",
                 "masala", "ghee", "paratha", "biryani", "poha",
                 "upma", "vada", "auto", "rickshaw", "rajma",
                 "jalebi", "rasgulla", "dhokla", "pav", "poori"):
        assert fuzzy_correct_word(word) is None, word


def test_fuzzy_normalize_loanwords_unchanged() -> None:
    assert fuzzy_normalize("kharcha 100 chai") == "kharcha 100 chai"
    assert fuzzy_normalize("add expense 50 chai") == "add expense 50 chai"
    assert fuzzy_normalize("kharcha 60 roti sabzi") == "kharcha 60 roti sabzi"


def test_hindi_word_corrections_capped_at_one_edit() -> None:
    # A correction into a Hindi word must be one edit away: "chai"
    # is two edits from "chhe" (6) and must never become it, while
    # genuine one-letter Hindi typos still correct.
    assert fuzzy_correct_word("chai") is None
    assert fuzzy_correct_word("samae") == "samay"
    assert fuzzy_correct_word("tareek") == "tareekh"
    assert fuzzy_correct_word("namste") == "namaste"


def test_fuzzy_correct_word_never_touches_acronyms() -> None:
    # Short tokens with no phonetic resemblance to a command word
    # are acronyms, not typos ("dbms" is two edits from "days").
    for word in ("dbms", "sql", "http", "api", "cpu", "pdf", "json",
                 "html", "css", "gpu", "ram", "usb", "wifi"):
        assert fuzzy_correct_word(word) is None, word


def test_fuzzy_correct_word_short_words_untouched() -> None:
    assert fuzzy_correct_word("do") is None
    assert fuzzy_correct_word("ki") is None
    assert fuzzy_correct_word("") is None


def test_correction_candidates_soundex_preference() -> None:
    # "plas" is "plus" (same Soundex), not "plan" (different one),
    # even though both are one edit away.
    assert correction_candidates("plas")[0][2] == "plus"
    # A dropped coded consonant changes the Soundex, so the
    # fallback (no phonetic match) still finds "calculate".
    assert correction_candidates("calulate")[0][2] == "calculate"


def test_fuzzy_normalize_benchmark_queries() -> None:
    assert fuzzy_normalize("wut is the tyme") == "what is the time"
    assert fuzzy_normalize("tell me the tym") == "tell me the time"
    assert fuzzy_normalize("tym kya hai") == "time kya hai"
    assert fuzzy_normalize("samae kya hai") == "samay kya hai"
    assert fuzzy_normalize("aaj ki daet kya hai") == "aaj ki date kya hai"
    assert fuzzy_normalize("calculet 45 * 12") == "calculate 45 * 12"
    assert fuzzy_normalize("convirt 5 kilometers to miles") == (
        "convert 5 kilometers to miles"
    )
    assert fuzzy_normalize("convert 5 kilomters to myles") == (
        "convert 5 kilometers to miles"
    )
    assert fuzzy_normalize("squar root of 144") == "square root of 144"
    assert fuzzy_normalize("sqaure root of 144") == "square root of 144"
    assert fuzzy_normalize("squareroot of 144") == "square root of 144"
    assert fuzzy_normalize("tell me a jok") == "tell me a joke"
    assert fuzzy_normalize("flip a coyn") == "flip a coin"
    assert fuzzy_normalize("namste") == "namaste"
    assert fuzzy_normalize("helo") == "hello"


def test_fuzzy_normalize_phrase_completion_for_real_words() -> None:
    # "con" IS a real English word, so word-level correction refuses
    # it — but "flip a con" completes the known phrase "flip a coin".
    assert fuzzy_normalize("flip a con") == "flip a coin"
    # Any other context leaves it alone.
    assert fuzzy_normalize("con artist") == "con artist"


def test_fuzzy_normalize_boss_not_bots() -> None:
    # Phrase completion uses the STRICT Soundex rule for real words:
    # "boss" is one edit from "bots", which would complete "my
    # bots" — but "my boss" is the real reading, and the misroute
    # sent "send an email to my boss saying I quit" to the
    # about-user handler instead of the safe suggestion path (ad12).
    assert fuzzy_normalize("send an email to my boss saying i quit") == (
        "send an email to my boss saying i quit"
    )
    assert fuzzy_normalize("my boss is angry") == "my boss is angry"
    # The phrase tier must not offer "bots" for "boss" at all.
    assert "bots" not in [
        c[2] for c in correction_candidates("boss", phrase_tier=True)
    ]


def test_fuzzy_correct_word_month_names() -> None:
    # Month names are correction targets: a misspelled month must
    # correct to the month, not to a near command word ("mach" was
    # "make" — one inserted coded consonant changes the Soundex,
    # M200 vs M620 — until the distance-1 allowance was added).
    assert fuzzy_correct_word("febuary") == "february"
    assert fuzzy_correct_word("janury") == "january"
    assert fuzzy_correct_word("mach") == "march"
    assert fuzzy_correct_word("decembar") == "december"
    assert fuzzy_normalize("days in febuary 2028") == "days in february 2028"
    assert fuzzy_normalize("what day is 1 janury 2027") == (
        "what day is 1 january 2027"
    )


def test_fuzzy_correct_word_never_touches_currency_codes() -> None:
    # Three-letter currency codes never take a non-matching
    # correction: "inr" is one edit from "in", which broke
    # "convert 50 usd to inr" (it became "convert 50 usd to in").
    # "usd" is a known word already; "inr", "eur" and "gbp" must
    # survive as well.
    for code in ("usd", "inr", "eur", "gbp"):
        assert fuzzy_correct_word(code) is None, code
    assert fuzzy_normalize("convert 50 usd to inr") == (
        "convert 50 usd to inr"
    )
    assert fuzzy_normalize("convert 100 usd to inr") == (
        "convert 100 usd to inr"
    )


def test_number_words_are_known_but_not_targets() -> None:
    # "chae" is one edit from "chhe" (6) and "char" (4): with number
    # words as correction targets, "kharcha 100 chae" became
    # "expense 100 6" (mp77) — the same failure as "chai" -> "chhe"
    # one letter earlier. Number words are known (never corrected
    # themselves) but never correction targets; a typo'd number word
    # degrades gracefully instead of inventing a different number.
    from peter.router import known_words, number_words

    assert fuzzy_correct_word("chae") is None
    assert fuzzy_normalize("kharcha 100 chae") == "kharcha 100 chae"
    assert fuzzy_correct_word("paach") is None  # typo of "paanch"
    for word in ("ek", "do", "teen", "chaar", "paanch", "chhe",
                 "chhah", "saat", "aath", "nau", "das"):
        assert word in number_words(), word
        assert word in known_words(), word
        assert fuzzy_correct_word(word) is None, word
    # "char" is NOT a number word (4 is "chaar") — it is a skill
    # keyword (char code), so it is a known word that is never
    # corrected, but it does not belong in the number-word set.
    assert "char" not in number_words()
    assert "char" in known_words()
    assert fuzzy_correct_word("char") is None
    assert "chhe" not in [
        c[2] for c in correction_candidates("chae")
    ]
    # "char" DOES appear in the raw candidate list for "chae" (one
    # edit, same Soundex) — the guard that rejects it lives in
    # fuzzy_correct_word, not in correction_candidates: "chae" is
    # one edit from the loanword "chai", so the word-level decision
    # is None (asserted above) and the query passes through
    # untouched. Asserting the raw list here would test the wrong
    # layer.
    assert fuzzy_correct_word("chae") is None


def test_fuzzy_correct_word_distance_two_needs_soundex_match() -> None:
    # Regression (3 Dec 2026): a two-edit NON-matching correction
    # rewrote real words into command words — "gmail" -> "goal"
    # (broke "open gmail", ba05), "patna" -> "patch" ("directions
    # to Patna" became "directions to patch", ba35), "sharma" ->
    # "shared" ("remember my favourite teacher is mrs sharma"
    # stored "mrs shared", mr27/mr28), "maths" -> "mass", "poses"
    # -> "ports", "trays" -> "track", "tuhar" -> "that", "theek"
    # -> "thank". At distance two a correction is only trusted
    # when the Soundex matches — every genuine two-edit typo is
    # one ("wut" -> "what", "calculet" -> "calculate",
    # "motivait" -> "motivate"). Distance-one non-matching
    # corrections are unaffected ("mach" -> "march", "calulate"
    # -> "calculate").
    for word in ("gmail", "patna", "sharma"):
        assert fuzzy_correct_word(word) is None, word
    assert fuzzy_normalize("open gmail") == "open gmail"
    assert fuzzy_normalize("directions to patna") == "directions to patna"
    assert fuzzy_normalize(
        "remember my favourite teacher is mrs sharma"
    ) == "remember my favourite teacher is mrs sharma"
    assert fuzzy_correct_word("calculet") == "calculate"
    assert fuzzy_correct_word("motivait") == "motivate"
    assert fuzzy_correct_word("motivational") == "motivation"
    assert fuzzy_correct_word("wut") == "what"
    assert fuzzy_correct_word("tym") == "time"
    assert fuzzy_correct_word("mach") == "march"
    assert fuzzy_correct_word("calulate") == "calculate"


def test_fuzzy_correct_word_never_touches_real_word_gaps() -> None:
    # Real English words the google-10000 list misses (same gap as
    # "madam"): "dune" -> "din", "trays" -> "track" (both two-edit
    # Soundex matches), "hobbit" -> "habit" (book title). The
    # remembered value must survive verbatim, or the recall
    # answers with the wrong word ("your favourite movie is din",
    # mr12; "your favourite book is the habit", mr14).
    for word in ("dune", "maths", "poses", "trays", "hobbit"):
        assert fuzzy_correct_word(word) is None, word
    assert fuzzy_normalize(
        "remember my favourite movie is dune"
    ) == "remember my favourite movie is dune"
    assert fuzzy_normalize(
        "remember my favourite book is the hobbit"
    ) == "remember my favourite book is the hobbit"
    assert fuzzy_normalize(
        "there are 12 eggs in a tray, how many in 5 trays"
    ) == "there are 12 eggs in a tray, how many in 5 trays"


def test_typo_of_number_word_never_becomes_english_word() -> None:
    # Regression (3 Dec 2026): "paach" (one edit from "paanch", 5)
    # corrected to "patch" — a number-word typo must never become
    # an unrelated English word. The guard is one edit, like the
    # loanword guard: a token one edit from a number word degrades
    # gracefully (left as said), while a two-edit typo of a command
    # word still corrects ("dayz" -> "days").
    assert fuzzy_correct_word("paach") is None
    assert fuzzy_correct_word("dass") is None  # one edit from "das" (10)
    assert fuzzy_correct_word("chah") is None  # one edit from "chhe"/"chhah"
    assert fuzzy_normalize("kharcha 100 paach") == "kharcha 100 paach"
    assert fuzzy_normalize("timer dass minute") == "timer dass minute"
    # Boundary: two edits from a number word is genuinely ambiguous
    # and must still correct when it is a command-word typo.
    assert fuzzy_correct_word("dayz") == "days"
    # And a correctly typed number word still reaches the swap.
    assert fuzzy_correct_word("paanch") is None


def test_fuzzy_correct_word_never_touches_madam() -> None:
    # "madam" is a real English word the 10,000-word list misses,
    # and "madad" (help, an SOS skill keyword) sits one edit away:
    # "palindrome madam" became "madad is not a palindrome"
    # (mp70). Real words must survive even when the wordlist has a
    # gap in it.
    assert fuzzy_correct_word("madam") is None
    assert fuzzy_correct_word("madame") is None
    assert fuzzy_normalize("palindrome madam") == "palindrome madam"
    assert fuzzy_normalize("palindrom madam") == "palindrome madam"


def test_fuzzy_normalize_two_letter_phrase_completion() -> None:
    # Two-letter tokens never get word-level correction, but they
    # may complete a known phrase ("even or od 7" -> "even or odd
    # 7"). Without a phrase to complete they stay put ("bm" has
    # none, so "bm 70 kg 175 cm" is left alone).
    assert fuzzy_normalize("even or od 7") == "even or odd 7"
    assert fuzzy_normalize("even or od 11") == "even or odd 11"
    assert fuzzy_normalize("bm 70 kg 175 cm") == "bm 70 kg 175 cm"
    assert fuzzy_normalize("what can you do") == "what can you do"


def test_fuzzy_normalize_valid_input_unchanged() -> None:
    # The correctness gate, end to end: ordinary queries — including
    # the multi-step worker's S1 scenario words — survive verbatim.
    unchanged = (
        "book a cab",
        "booking",
        "check my booking",
        "prepare",
        "prepare the report",
        "book a cab to the airport",
        "book a cab and prepare the report",
        "check my booking and book a cab",
        "what is the capital of france",
        "what is the time",
        "tell me a joke",
        "the sun is shining",
        "what is new today",
        "top news today",
        "book a hotel",
        "book a flight",
        "call a taxi",
        "what is the weather in london",
        "zzqx unknown gibberish",
        "mere notes me dbms kya hai",
    )
    for query in unchanged:
        assert fuzzy_normalize(query) == query, query


def test_fuzzy_normalize_idempotent() -> None:
    for query in ("wut is the tyme", "squareroot of 144",
                  "book a cab", "flip a con"):
        once = fuzzy_normalize(query)
        assert fuzzy_normalize(once) == once, query


def test_route_executes_fuzzy_match() -> None:
    # The router itself normalises, so a misspelled query routes to
    # the skill instead of falling through to a suggestion.
    assert route("wut is the tyme").tool is not None
    assert route("wut is the tyme").tool.name == "time"
    assert route("tell me the tym").tool.name == "time"
    assert route("convirt 5 kilometers to miles").tool.name == "convert"
    assert route("namste").tool.name == "hello"
    assert route("helo").tool.name == "hello"
    assert route("jok sunao").tool.name == "joke"


def test_route_leaves_correct_queries_alone() -> None:
    assert route("what is the time").tool.name == "time"
    assert route("book a cab").tool is None  # no tool: must not misroute
