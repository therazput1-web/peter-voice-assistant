"""Extra small voice skills (v3.8.0, Worker E).

25 small, genuinely useful commands Peter did not have yet — each one
real, offline (no network, no key) and tested in ``tests/test_v38d.py``:

1.  password generator — ``generate password`` / ``generate password 16``
2.  coin flip — ``flip a coin`` / ``sikka``
3.  dice roll — ``roll a dice`` / ``roll 3 dice``
4.  random number — ``random number between 1 and 100``
5.  random choice — ``pick between tea and coffee``
6.  random fact — ``tell me a fact``
7.  stopwatch — ``start stopwatch`` / ``stop stopwatch`` / ``reset stopwatch``
8.  days until — ``how many days until 25 december`` (past dates say how
    long ago; ``days between 1 jan and 1 feb`` counts the gap)
9.  time in another city — ``time in London`` (real zoneinfo math, DST
    included; ~40 cities)
10. BMI — ``bmi 70 kg 175 cm`` (feet/inches and pounds also work)
11. palindrome — ``palindrome madam``
12. word count — ``word count hello world``
13. even / odd — ``42 even or odd``
14. prime check — ``is 17 a prime number``
15. simple / compound interest — ``simple interest 10000 at 5 percent
    for 2 years``
16. EMI — ``emi 500000 at 10 percent for 5 years``
17. percentage — ``20 percent of 500`` / ``50 is what percent of 200`` /
    ``percent increase from 100 to 120``
18. age — ``how old am I born 15 August 2010`` (only from the date in
    the query — never from the user's real date of birth)
19. temperature — ``30 celsius to fahrenheit`` (also Fahrenheit/Kelvin;
    ``convert ...`` still works through the convert skill)
20. ASCII / character code — ``ascii of A`` / ``character 65``
21. leap year — ``is 2028 a leap year``
22. days in a month — ``how many days in February 2028``
23. square / cube / roots — ``square root of 144`` / ``cube of 5``
24. tip — ``tip 15 percent on 500``
25. weekday of a date — ``what day is 15 August 2027``

Registration: handlers are added to the skill registry in
:mod:`peter.skills` — the priority ones (stopwatch, time-in-city) are
inserted at the FRONT of ``skills.COMMANDS`` because the words they
contain (``stop``, ``time``) would otherwise be claimed by the exit
and tell-time handlers registered earlier. Everything else is appended
normally. No existing handler is edited. ``find_handler`` below searches
only this module's handlers — the assistant's ``calculate`` branch
uses it so that ``calculate tip ...`` / ``calculate emi ...`` reach the
right skill instead of the arithmetic evaluator.
"""

from __future__ import annotations

import calendar
import datetime
import math
import random
import re
import secrets
import string
import time

from .deadlines import parse_date
from .features import (
    convert_units,
    format_date_bhojpuri,
    format_date_hindi,
    format_duration,
    format_time_bhojpuri,
    format_time_hindi,
)
from . import skills as _skills
from .skill_registry import _keyword_matches

# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

#: Handlers in definition order (priority first, then normal).
EXTRA_COMMANDS: list[dict] = []

#: Handlers that must win over earlier-registered skills.
_PRIORITY_COMMANDS: list[dict] = []


def command(keywords, description=""):
    """Register a handler (appended to the registry, after the core skills)."""
    def decorator(fn):
        EXTRA_COMMANDS.append(
            {"keywords": tuple(keywords), "description": description, "handler": fn}
        )
        return fn
    return decorator


def command_first(keywords, description=""):
    """Register a handler that must win over earlier-registered skills.

    Used only where a trigger word is a substring of an earlier skill's
    trigger (``stopwatch`` contains ``stop``; ``time in`` contains
    ``time``). These entries are inserted at the front of the registry
    at import time, in definition order.
    """
    def decorator(fn):
        _PRIORITY_COMMANDS.append(
            {"keywords": tuple(keywords), "description": description, "handler": fn}
        )
        return fn
    return decorator


def find_handler(query: str):
    """Return the first extras handler whose trigger words appear in ``query``.

    Priority handlers come first, so "calculate ..." routing (which
    consults this before the arithmetic evaluator) sees them too.
    Short single-word triggers match whole words only (see
    ``skill_registry._keyword_matches``): "bmi" must not fire inside
    a longer word.
    """
    for entry in _PRIORITY_COMMANDS + EXTRA_COMMANDS:
        if any(_keyword_matches(query, word)
               for word in entry["keywords"]):
            return entry["handler"]
    return None


# ---------------------------------------------------------------------------
# Small parsing helpers (pure, tested)
# ---------------------------------------------------------------------------

_NUMBER_RE = re.compile(r"-?\d[\d,]*\.?\d*")


def _numbers(query: str) -> list[float]:
    """All numbers in ``query`` (commas stripped, in order)."""
    out = []
    for match in _NUMBER_RE.finditer(query or ""):
        try:
            out.append(float(match.group(0).replace(",", "")))
        except ValueError:
            continue
    return out


def _first_int(query: str) -> int | None:
    for value in _numbers(query):
        if value == int(value):
            return int(value)
    return None


def _fmt(value: float) -> str:
    """2 decimals, trailing zeros stripped: 86.0 -> "86", 1234.5 -> "1,234.5"."""
    text = f"{value:,.2f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def _strip_triggers(query: str, *triggers: str) -> str:
    """Remove trigger phrases from a query, left to right.

    Whole words only (``\\b``): stripping "in" must not turn "india"
    into "dia".
    """
    text = query or ""
    for trigger in triggers:
        text = re.sub(
            r"\b" + re.escape(trigger) + r"\b", " ", text, count=1
        )
    return " ".join(text.split())


_DEFINITION_PREFIXES = (
    "what is ", "what are ", "what does ", "who is ", "who are ",
    "define ", "meaning of ",
)


def _is_definition_question(query: str) -> bool:
    """True for "what is a palindrome" — a Wikipedia question, not a
    check. The front-registered free-text skills (palindrome, word
    count, ascii) hand these to the wiki skill instead of answering
    them as checks."""
    low = (query or "").lower()
    return low.startswith(_DEFINITION_PREFIXES)


def _say_password(ctx, text: str) -> None:
    """Speak a generated password without logging or storing it.

    The laptop ``Assistant.say`` writes every reply to ``peter.log``
    and to the session context (which the on-device LLM reads as
    grounding) — a generated password must reach neither. So the
    password goes through ``say_private`` when the context has one
    (laptop ``Assistant`` and Android both provide it); in Telegram /
    dashboard mode ``say`` is replaced by a collector that never logs,
    so it stays the delivery path there. Test fakes have neither and
    fall back to plain ``say``.
    """
    if getattr(ctx, "_telegram_mode", False):
        ctx.say(text)
        return
    say_private = getattr(ctx, "say_private", None)
    if callable(say_private):
        say_private(text)
        return
    ctx.say(text)


# ---------------------------------------------------------------------------
# 1. Password generator
# ---------------------------------------------------------------------------

_PASSWORD_SYMBOLS = "!@#$%^&*"


def generate_password(length: int = 12, symbols: bool = True,
                      rng=None) -> str:
    """A random password: at least one lower, upper and digit (plus one
    symbol when ``symbols``). Length is clamped to 8..32. ``rng`` is an
    injectable random source (``secrets.SystemRandom`` by default, so
    the password is never reproducible from a seed); tests pass a
    seeded ``random.Random``.
    """
    rng = rng if rng is not None else secrets.SystemRandom()
    length = max(8, min(32, int(length)))
    lowers = string.ascii_lowercase
    uppers = string.ascii_uppercase
    digits = string.digits
    pool = lowers + uppers + digits + (_PASSWORD_SYMBOLS if symbols else "")
    chars = [rng.choice(lowers), rng.choice(uppers), rng.choice(digits)]
    if symbols:
        chars.append(rng.choice(_PASSWORD_SYMBOLS))
    chars.extend(rng.choice(pool) for _ in range(length - len(chars)))
    rng.shuffle(chars)
    return "".join(chars)


@command(
    ["generate password", "password generator", "new password",
     "create password", "make a password", "password banao"],
    "Generate a random password (shown once, never stored or logged)",
)
def password_generator(ctx, query):
    length = _first_int(query) or 12
    symbols = "without symbols" not in query and "no symbols" not in query \
        and "simple" not in query
    password = generate_password(length, symbols=symbols)
    ctx.say(ctx.t("password_generated", length=len(password)))
    _say_password(ctx, password)


# ---------------------------------------------------------------------------
# 2-6. Chance: coin, dice, random number, random choice, random fact
# ---------------------------------------------------------------------------

def flip_coin(rng=None) -> str:
    """``"heads"`` or ``"tails"``."""
    return (rng or random).choice(["heads", "tails"])


@command(
    ["coin flip", "flip a coin", "toss a coin", "heads or tails",
     "sikka", "coin toss"],
    "Flip a coin",
)
def coin_flip(ctx, query):
    result = flip_coin()
    ctx.say(ctx.t("coin_heads" if result == "heads" else "coin_tails"))


def roll_dice(count: int = 1, sides: int = 6, rng=None) -> list[int]:
    """``count`` dice rolls (1..``sides`` each)."""
    source = rng or random
    return [source.randint(1, sides) for _ in range(max(1, count))]


@command(
    ["dice", "roll a dice", "roll dice", "dice roll", "pasa"],
    "Roll one or more dice",
)
def dice_roll(ctx, query):
    count = _first_int(query) or 1
    count = max(1, min(5, count))  # 1-5 dice: a voice answer stays short
    values = roll_dice(count)
    if count == 1:
        ctx.say(ctx.t("dice_result", value=values[0]))
    else:
        ctx.say(
            ctx.t(
                "dice_result_many",
                values=", ".join(str(v) for v in values),
                total=sum(values),
            )
        )


def random_number(low: int, high: int, rng=None) -> int:
    """A random integer in [low, high] (ends swapped when reversed)."""
    if low > high:
        low, high = high, low
    return (rng or random).randint(low, high)


@command(
    ["random number", "random digit", "pick a number",
     "random number between"],
    "A random number in a range (default 1 to 100)",
)
def random_number_cmd(ctx, query):
    values = _numbers(query)
    ints = [int(v) for v in values if v == int(v)]
    if len(ints) >= 2:
        low, high = ints[0], ints[1]
    elif len(ints) == 1:
        low, high = 1, ints[0]
    else:
        low, high = 1, 100
    if low == high:
        ctx.say(ctx.t("random_number", low=low, high=high, value=low))
        return
    ctx.say(
        ctx.t(
            "random_number",
            low=min(low, high),
            high=max(low, high),
            value=random_number(low, high),
        )
    )


def random_choice(options: list[str], rng=None) -> str | None:
    """One option picked at random, or None when the list is empty."""
    if not options:
        return None
    return (rng or random).choice(options)


@command_first(
    ["pick between", "choose between", "pick one", "choose one"],
    "Pick one option at random from a list",
)
def random_choice_cmd(ctx, query):
    text = _strip_triggers(
        query, "pick between", "choose between", "pick one", "choose one"
    )
    parts = [
        part.strip()
        for part in re.split(r",|\s+or\s+|\s+and\s+", text)
        if part.strip()
    ]
    if len(parts) < 2:
        ctx.say(ctx.t("random_choice_how"))
        return
    ctx.say(ctx.t("random_choice", choice=random_choice(parts)))


#: True, short, general-knowledge facts (no network needed).
FACTS = [
    "Honey never spoils — archaeologists have tasted honey from ancient Egyptian tombs and found it still good.",
    "Octopuses have three hearts.",
    "Bananas are berries, but strawberries are not — at least not in the botanical sense.",
    "The Eiffel Tower grows about 15 centimetres taller in summer, as the iron expands in the heat.",
    "There are more possible ways to play a game of chess than there are atoms in the observable universe.",
    "The Moon drifts about 3.8 centimetres away from Earth every year.",
    "A day on Venus is longer than a year on Venus.",
    "Sharks existed before trees.",
    "Hot water can freeze faster than cold water — it is called the Mpemba effect.",
    "Wombat poop is cube-shaped.",
    "The heart of a blue whale is about the size of a small car.",
    "The first oranges from Southeast Asia were green, not orange.",
]


def random_fact(rng=None) -> str:
    """One fact from the local list."""
    return (rng or random).choice(FACTS)


@command(
    ["random fact", "interesting fact", "fun fact", "tell me a fact",
     "ek fact"],
    "A random interesting fact (from a local list, no network)",
)
def random_fact_cmd(ctx, query):
    ctx.say(ctx.t("random_fact", fact=random_fact()))


# ---------------------------------------------------------------------------
# 7. Stopwatch (priority: "stopwatch" contains "stop")
# ---------------------------------------------------------------------------

class Stopwatch:
    """A simple stopwatch. ``clock`` is injectable for tests."""

    def __init__(self, clock=None):
        self._clock = clock or time.monotonic
        self._start: float | None = None
        self._elapsed = 0.0

    @property
    def running(self) -> bool:
        return self._start is not None

    def start(self) -> bool:
        """Start. False when already running."""
        if self.running:
            return False
        self._start = self._clock()
        return True

    def stop(self) -> float | None:
        """Stop and return total elapsed seconds, or None when not running."""
        if not self.running:
            return None
        self._elapsed += self._clock() - self._start
        self._start = None
        return self._elapsed

    def reset(self) -> None:
        self._start = None
        self._elapsed = 0.0

    def elapsed(self) -> float:
        """Seconds elapsed so far (keeps counting while running)."""
        if self.running:
            return self._elapsed + (self._clock() - self._start)
        return self._elapsed


_STOPWATCH = Stopwatch()


@command_first(
    ["stopwatch", "stop watch"],
    "Stopwatch: start / stop / reset",
)
def stopwatch_cmd(ctx, query):
    if "reset" in query:
        _STOPWATCH.reset()
        ctx.say(ctx.t("stopwatch_reset"))
        return
    if "start" in query:
        if _STOPWATCH.start():
            ctx.say(ctx.t("stopwatch_started"))
        else:
            ctx.say(ctx.t("stopwatch_already"))
        return
    if "stop" in query:
        elapsed = _STOPWATCH.stop()
        if elapsed is None:
            ctx.say(ctx.t("stopwatch_not_running"))
        else:
            ctx.say(
                ctx.t(
                    "stopwatch_stopped",
                    elapsed=format_duration(int(elapsed), ctx.lang),
                )
            )
        return
    # Bare "stopwatch": report the current reading.
    if not _STOPWATCH.running and _STOPWATCH.elapsed() == 0:
        ctx.say(ctx.t("stopwatch_how"))
        return
    ctx.say(
        ctx.t(
            "stopwatch_status",
            elapsed=format_duration(int(_STOPWATCH.elapsed()), ctx.lang),
        )
    )


# ---------------------------------------------------------------------------
# 8. Days until / days between (dates)
# ---------------------------------------------------------------------------

_MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7,
    "jul": 7, "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12,
    "dec": 12,
}

_DATE_RE = re.compile(
    r"(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]+)(?:\s+(\d{4}))?", re.IGNORECASE
)
_ISO_RE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_DMY_RE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{2,4})")


def _find_dates(text: str, today: datetime.date) -> list[datetime.date]:
    """Every explicit date in ``text`` (ISO, d/m/y, or "10 december").

    Unlike :func:`peter.deadlines.parse_date` this finds ALL dates, so
    "days between 1 jan and 1 feb" yields two. Year-less dates roll to
    the next occurrence, same as parse_date.
    """
    low = (text or "").lower()
    found: list[datetime.date] = []
    for match in _ISO_RE.finditer(low):
        try:
            found.append(
                datetime.date(
                    int(match.group(1)), int(match.group(2)), int(match.group(3))
                )
            )
        except ValueError:
            continue
    for match in _DMY_RE.finditer(low):
        day, month, year = (
            int(match.group(1)), int(match.group(2)), int(match.group(3)),
        )
        if year < 100:
            year += 2000
        try:
            found.append(datetime.date(year, month, day))
        except ValueError:
            continue
    for match in _DATE_RE.finditer(low):
        day = int(match.group(1))
        month_num = _MONTHS.get(match.group(2).lower())
        if not month_num:
            continue
        year = int(match.group(3)) if match.group(3) else today.year
        try:
            parsed = datetime.date(year, month_num, day)
        except ValueError:
            continue
        if not match.group(3) and parsed < today:
            try:
                parsed = datetime.date(year + 1, month_num, day)
            except ValueError:
                continue
        found.append(parsed)
    return found


def _fmt_date(day: datetime.date) -> str:
    """'25 December 2026' — English month names in every language (the
    date is data, the framing sentence is translated)."""
    return day.strftime("%d %B %Y")


def days_until(target: datetime.date, today: datetime.date) -> int:
    """Signed days from ``today`` to ``target`` (negative when past)."""
    return (target - today).days


@command(
    ["days until", "how many days until", "days left until", "din baaki",
     "days between", "days to"],
    "Days until a date, or days between two dates",
)
def days_until_cmd(ctx, query):
    today = datetime.date.today()
    if "between" in query:
        dates = _find_dates(query, today)
        if len(dates) < 2:
            ctx.say(ctx.t("days_until_how"))
            return
        first, second = dates[0], dates[1]
        ctx.say(
            ctx.t(
                "days_between",
                days=abs((second - first).days),
                date1=_fmt_date(first),
                date2=_fmt_date(second),
            )
        )
        return
    target = parse_date(query, today=today)
    if target is None:
        ctx.say(ctx.t("days_until_how"))
        return
    delta = days_until(target, today)
    if delta == 0:
        ctx.say(ctx.t("days_until_today"))
    elif delta > 0:
        ctx.say(
            ctx.t("days_until_future", days=delta, date=_fmt_date(target))
        )
    else:
        ctx.say(
            ctx.t("days_until_past", days=-delta, date=_fmt_date(target))
        )


# ---------------------------------------------------------------------------
# 9. Time in another city (priority: "time in" contains "time")
# ---------------------------------------------------------------------------

#: City name -> IANA time zone. zoneinfo handles DST, so the answer is
#: right year-round; a city not listed here gets an honest "don't know".
CITY_TIMEZONES = {
    "new delhi": "Asia/Kolkata", "delhi": "Asia/Kolkata",
    "mumbai": "Asia/Kolkata", "kolkata": "Asia/Kolkata",
    "chennai": "Asia/Kolkata", "bengaluru": "Asia/Kolkata",
    "bangalore": "Asia/Kolkata", "hyderabad": "Asia/Kolkata",
    "example town": "Asia/Kolkata", "patna": "Asia/Kolkata",
    "india": "Asia/Kolkata",
    "kathmandu": "Asia/Kathmandu", "dhaka": "Asia/Dhaka",
    "colombo": "Asia/Colombo", "karachi": "Asia/Karachi",
    "dubai": "Asia/Dubai", "doha": "Asia/Qatar", "riyadh": "Asia/Riyadh",
    "singapore": "Asia/Singapore", "kuala lumpur": "Asia/Kuala_Lumpur",
    "bangkok": "Asia/Bangkok", "jakarta": "Asia/Jakarta",
    "hong kong": "Asia/Hong_Kong", "shanghai": "Asia/Shanghai",
    "beijing": "Asia/Shanghai", "tokyo": "Asia/Tokyo",
    "seoul": "Asia/Seoul",
    "sydney": "Australia/Sydney", "melbourne": "Australia/Melbourne",
    "auckland": "Pacific/Auckland",
    "london": "Europe/London", "paris": "Europe/Paris",
    "berlin": "Europe/Berlin", "madrid": "Europe/Madrid",
    "rome": "Europe/Rome", "moscow": "Europe/Moscow",
    "istanbul": "Europe/Istanbul", "cairo": "Africa/Cairo",
    "lagos": "Africa/Lagos", "johannesburg": "Africa/Johannesburg",
    "new york": "America/New_York", "chicago": "America/Chicago",
    "los angeles": "America/Los_Angeles",
    "san francisco": "America/Los_Angeles",
    "toronto": "America/Toronto", "vancouver": "America/Vancouver",
    "mexico city": "America/Mexico_City",
    "sao paulo": "America/Sao_Paulo",
    "buenos aires": "America/Argentina/Buenos_Aires",
    "honolulu": "Pacific/Honolulu", "hawaii": "Pacific/Honolulu",
}


def find_city(query: str) -> str | None:
    """The longest city name from :data:`CITY_TIMEZONES` in ``query``."""
    low = (query or "").lower()
    for name in sorted(CITY_TIMEZONES, key=len, reverse=True):
        if name in low:
            return name
    return None


def time_in_city(city: str, now: datetime.datetime | None = None):
    """(time, date) strings for ``city`` at ``now`` (UTC-aware).

    Returns None for an unknown city, and raises ``ZoneInfoNotFoundError``
    when this device has no time-zone data (Windows without tzdata) —
    the handler turns that into a plain spoken apology.
    """
    from zoneinfo import ZoneInfo

    tz_name = CITY_TIMEZONES.get((city or "").lower())
    if tz_name is None:
        return None
    moment = (now or datetime.datetime.now(datetime.timezone.utc)).astimezone(
        ZoneInfo(tz_name)
    )
    return moment


def _format_city_time(ctx, moment: datetime.datetime) -> tuple[str, str]:
    """(time, date) in the reply language."""
    if ctx.lang == "hi":
        return format_time_hindi(moment), format_date_hindi(moment)
    if ctx.lang == "bho":
        return format_time_bhojpuri(moment), format_date_bhojpuri(moment)
    return (
        moment.strftime("%I:%M %p"),
        moment.strftime("%A, %d %B %Y"),
    )


@command_first(
    ["time in", "time at", "what time is it in"],
    "The time in another city (real time-zone math)",
)
def time_in_city_cmd(ctx, query):
    city = find_city(query)
    if city is None:
        city = _strip_triggers(
            query, "time in", "time at", "what time is it in", "what time is in"
        ).strip()
        ctx.say(ctx.t("time_city_unknown", city=city or "?"))
        return
    try:
        moment = time_in_city(city)
    except (KeyError, OSError, ValueError, AttributeError, TypeError):
        # ZoneInfoNotFoundError (or a broken tz database): no data on
        # this device — say so plainly instead of guessing an offset.
        ctx.say(ctx.t("time_zone_unavailable"))
        return
    if moment is None:  # pragma: no cover - find_city already checked
        ctx.say(ctx.t("time_city_unknown", city=city))
        return
    time_str, date_str = _format_city_time(ctx, moment)
    ctx.say(
        ctx.t(
            "time_in_city",
            city=city.title(),
            time=time_str,
            date=date_str,
        )
    )


# ---------------------------------------------------------------------------
# 10. BMI
# ---------------------------------------------------------------------------

def bmi(weight_kg: float, height_m: float) -> float | None:
    """Body-mass index, or None for a non-positive height."""
    if height_m <= 0 or weight_kg <= 0:
        return None
    return weight_kg / (height_m * height_m)


def bmi_category(value: float) -> str:
    """``underweight`` / ``normal`` / ``overweight`` / ``obese``."""
    if value < 18.5:
        return "underweight"
    if value < 25:
        return "normal"
    if value < 30:
        return "overweight"
    return "obese"


def _parse_bmi(query: str) -> tuple[float, float] | None:
    """(weight_kg, height_m) from a BMI query, or None.

    Accepts ``70 kg 175 cm`` / ``70 175`` / ``70 kg 5 feet 6 inches`` /
    ``70 kg 5.8 feet`` / ``150 lb 70 inches``. Height in plain numbers
    is centimetres when > 3, metres otherwise.
    """
    values = _numbers(query)
    if not values:
        return None
    weight = values[0]
    if "lb" in query or "pound" in query:
        weight = weight * 0.45359237
    if "feet" in query or "foot" in query or re.search(r"\bft\b", query):
        if len(values) >= 3:
            height_m = values[1] * 0.3048 + values[2] * 0.0254
        elif len(values) >= 2:
            height_m = values[1] * 0.3048
        else:
            return None
        return weight, height_m
    if "inch" in query:
        if len(values) < 2:
            return None
        return weight, values[1] * 0.0254
    if len(values) < 2:
        return None
    height = values[1]
    height_m = height / 100.0 if height > 3 else height
    return weight, height_m


@command(
    ["bmi", "body mass index"],
    "Body-mass index from weight and height",
)
def bmi_cmd(ctx, query):
    parsed = _parse_bmi(query)
    if parsed is None:
        ctx.say(ctx.t("bmi_how"))
        return
    weight, height_m = parsed
    value = bmi(weight, height_m)
    if value is None:
        ctx.say(ctx.t("bmi_how"))
        return
    ctx.say(
        ctx.t(
            "bmi_result",
            bmi=f"{value:.1f}",
            category=ctx.t("bmi_" + bmi_category(value)),
        )
    )


# ---------------------------------------------------------------------------
# 11. Palindrome
# ---------------------------------------------------------------------------

def is_palindrome(text: str) -> bool:
    """True when ``text`` reads the same backwards (letters/digits only,
    case-insensitive). A one-letter word counts; empty does not."""
    cleaned = re.sub(r"[^a-z0-9]", "", (text or "").lower())
    return bool(cleaned) and cleaned == cleaned[::-1]


@command_first(["palindrome"], "Check whether a word reads the same backwards")
def palindrome_cmd(ctx, query):
    # "what is a palindrome" is a definition question for Wikipedia,
    # not a check — the front registration would otherwise steal it.
    if _is_definition_question(query):
        return _skills.wiki(ctx, query)
    word = _strip_triggers(query, "palindrome", "check", "is", "kya", "hai")
    if not word:
        ctx.say(ctx.t("palindrome_how"))
        return
    word = word.split()[0]
    if is_palindrome(word):
        ctx.say(ctx.t("palindrome_yes", word=word))
    else:
        ctx.say(ctx.t("palindrome_no", word=word))


# ---------------------------------------------------------------------------
# 12. Word count
# ---------------------------------------------------------------------------

def count_words(text: str) -> tuple[int, int]:
    """(words, characters) in ``text``."""
    text = text or ""
    return len(text.split()), len(text)


@command_first(
    ["word count", "count words", "how many words", "kitne shabd"],
    "Count the words (and characters) in a phrase",
)
def word_count_cmd(ctx, query):
    # "what is word count" is a definition question for Wikipedia.
    if _is_definition_question(query):
        return _skills.wiki(ctx, query)
    text = _strip_triggers(
        query, "word count", "count words", "how many words",
        "kitne shabd", "in", "of", "the",
    ).strip()
    # "how many words in hello world" -> strip "in" left "hello world".
    text = _strip_triggers(text, "in", "of").strip()
    if not text:
        ctx.say(ctx.t("word_count_how"))
        return
    words, chars = count_words(text)
    if words == 1:
        ctx.say(ctx.t("word_count_one", text=text, chars=chars))
    else:
        ctx.say(ctx.t("word_count_result", text=text, words=words, chars=chars))


# ---------------------------------------------------------------------------
# 13-14. Even/odd, prime
# ---------------------------------------------------------------------------

def is_even(number: int) -> bool:
    return number % 2 == 0


#: Largest number the prime check will attempt (trial division up to
#: sqrt(n) — 10**12 needs ~10**6 divisions, fast; larger is refused
#: rather than hanging the assistant on a voice command).
_MAX_PRIME = 10**12


def is_prime(number: int) -> bool:
    """Deterministic trial division. False for n < 2."""
    if number < 2:
        return False
    if number % 2 == 0:
        return number == 2
    limit = math.isqrt(number)
    divisor = 3
    while divisor <= limit:
        if number % divisor == 0:
            return False
        divisor += 2
    return True


@command(
    ["even or odd", "even number", "odd number", "is it even",
     "is it odd", "even hai", "odd hai", "sam hai", "visham"],
    "Check whether a number is even or odd",
)
def even_odd_cmd(ctx, query):
    number = _first_int(query)
    if number is None:
        ctx.say(ctx.t("even_odd_how"))
        return
    ctx.say(ctx.t("even_result" if is_even(number) else "odd_result",
                  number=number))


@command(
    ["prime number", "prime check", "check prime", "is it prime",
     "prime hai", "a prime number"],
    "Check whether a number is prime",
)
def prime_cmd(ctx, query):
    number = _first_int(query)
    if number is None:
        ctx.say(ctx.t("prime_how"))
        return
    if abs(number) > _MAX_PRIME:
        ctx.say(ctx.t("prime_too_big"))
        return
    ctx.say(
        ctx.t("prime_yes" if is_prime(number) else "prime_no", number=number)
    )


# ---------------------------------------------------------------------------
# 15-16. Simple/compound interest, EMI
# ---------------------------------------------------------------------------

def simple_interest(principal: float, rate_pct: float,
                    years: float) -> tuple[float, float]:
    """(interest, total amount) at simple interest."""
    interest = principal * rate_pct * years / 100.0
    return interest, principal + interest


def compound_interest(principal: float, rate_pct: float,
                      years: float) -> tuple[float, float]:
    """(interest, total amount), compounded yearly."""
    total = principal * (1 + rate_pct / 100.0) ** years
    return total - principal, total


def _years_from_query(query: str, values: list[float]) -> float | None:
    """Tenure in years from the numbers: the last number is the tenure;
    "months" (or "mahine") divides it by 12."""
    if not values:
        return None
    tenure = values[-1]
    if "month" in query or "mahine" in query:
        tenure = tenure / 12.0
    return tenure


@command(
    ["simple interest", "compound interest", "byaaj"],
    "Simple or compound interest on a principal",
)
def interest_cmd(ctx, query):
    values = _numbers(query)
    if len(values) < 3:
        ctx.say(ctx.t("interest_how"))
        return
    principal, rate = values[0], values[1]
    years = _years_from_query(query, values)
    if years is None or principal <= 0 or rate < 0 or years <= 0:
        ctx.say(ctx.t("interest_how"))
        return
    if "compound" in query:
        interest, total = compound_interest(principal, rate, years)
        ctx.say(
            ctx.t(
                "compound_result",
                interest=_fmt(interest),
                total=_fmt(total),
            )
        )
    else:
        interest, total = simple_interest(principal, rate, years)
        ctx.say(
            ctx.t(
                "interest_result",
                interest=_fmt(interest),
                total=_fmt(total),
            )
        )


def emi(principal: float, annual_rate_pct: float,
        months: int) -> tuple[float, float, float]:
    """(monthly EMI, total interest, total payment).

    Zero interest is a plain split (P/n); a zero/negative tenure is
    refused by the caller.
    """
    if months <= 0:
        raise ValueError("tenure must be positive")
    monthly = annual_rate_pct / 12.0 / 100.0
    if monthly == 0:
        payment = principal / months
        return payment, 0.0, principal
    factor = (1 + monthly) ** months
    payment = principal * monthly * factor / (factor - 1)
    total = payment * months
    return payment, total - principal, total


@command(
    ["emi calculator", "loan emi", "calculate emi", "emi kitni", "emi "],
    "Monthly EMI for a loan (principal, annual rate, tenure)",
)
def emi_cmd(ctx, query):
    values = _numbers(query)
    if len(values) < 3:
        ctx.say(ctx.t("emi_how"))
        return
    principal, rate = values[0], values[1]
    tenure = values[2]
    months = int(tenure) if ("month" in query or "mahine" in query) \
        else int(tenure * 12)
    if principal <= 0 or rate < 0 or months <= 0:
        ctx.say(ctx.t("emi_how"))
        return
    payment, interest, total = emi(principal, rate, months)
    ctx.say(
        ctx.t(
            "emi_result",
            emi=_fmt(payment),
            interest=_fmt(interest),
            total=_fmt(total),
        )
    )


# ---------------------------------------------------------------------------
# 17. Percentage
# ---------------------------------------------------------------------------

_PERCENT_OF_RE = re.compile(
    r"([\d.]+)\s*(?:%|percent)\s+of\s+([\d.]+)")
_WHAT_PERCENT_RE = re.compile(
    r"(?:([\d.]+)\s+is\s+what\s*(?:%|percent)"
    r"|what\s*(?:%|percent)\s+(?:is\s+)?([\d.]+))"
    r"\s+of\s+([\d.]+)")
_PERCENT_CHANGE_RE = re.compile(
    r"(increase|decrease|change).*?([\d.]+)\s+to\s+([\d.]+)")


def percent_of(pct: float, value: float) -> float:
    return pct * value / 100.0


def what_percent(part: float, whole: float) -> float | None:
    """What percent ``part`` is of ``whole`` (None when whole is 0)."""
    if whole == 0:
        return None
    return part * 100.0 / whole


def percent_change(old: float, new: float) -> float | None:
    """Percent change from ``old`` to ``new`` (None when old is 0)."""
    if old == 0:
        return None
    return (new - old) * 100.0 / old


@command(
    ["percent of", "percentage of", "what percent", "percent increase",
     "percent decrease", "percent change", "percent kitna"],
    "Percentages: X% of Y, X is what % of Y, % increase/decrease",
)
def percentage_cmd(ctx, query):
    low = query.lower()
    change = _PERCENT_CHANGE_RE.search(low)
    if change and ("percent" in low or "%" in low):
        old, new = float(change.group(2)), float(change.group(3))
        pct = percent_change(old, new)
        if pct is None:
            ctx.say(ctx.t("percentage_how"))
            return
        direction = ctx.t(
            "percent_increase" if pct >= 0 else "percent_decrease"
        )
        ctx.say(
            ctx.t(
                "percent_change",
                old=_fmt(old),
                new=_fmt(new),
                percent=_fmt(abs(pct)),
                direction=direction,
            )
        )
        return
    what = _WHAT_PERCENT_RE.search(low)
    if what:
        part = float(what.group(1) or what.group(2))
        whole = float(what.group(3))
        pct = what_percent(part, whole)
        if pct is None:
            ctx.say(ctx.t("percentage_how"))
            return
        ctx.say(
            ctx.t(
                "percent_is",
                part=_fmt(part),
                percent=_fmt(pct),
                whole=_fmt(whole),
            )
        )
        return
    match = _PERCENT_OF_RE.search(low)
    if match:
        pct, value = float(match.group(1)), float(match.group(2))
        ctx.say(
            ctx.t(
                "percent_of",
                percent=_fmt(pct),
                value=_fmt(value),
                result=_fmt(percent_of(pct, value)),
            )
        )
        return
    values = _numbers(query)
    if len(values) >= 2:
        ctx.say(
            ctx.t(
                "percent_of",
                percent=_fmt(values[0]),
                value=_fmt(values[1]),
                result=_fmt(percent_of(values[0], values[1])),
            )
        )
        return
    ctx.say(ctx.t("percentage_how"))


# ---------------------------------------------------------------------------
# 18. Age (from a date in the query only — never the user's real DOB)
# ---------------------------------------------------------------------------

def age_on(born: datetime.date, today: datetime.date) -> tuple[int, int, int]:
    """(years, months, days) from ``born`` to ``today`` (borrowing
    days/months the way a calendar does)."""
    years = today.year - born.year
    months = today.month - born.month
    days = today.day - born.day
    if days < 0:
        months -= 1
        prev_month_last = today.replace(day=1) - datetime.timedelta(days=1)
        days += prev_month_last.day
    if months < 0:
        years -= 1
        months += 12
    return years, months, days


@command(
    ["how old", "my age", "age calculator", "meri umar", "meri age"],
    "Age from a birth date given in the question",
)
def age_cmd(ctx, query):
    today = datetime.date.today()
    born = parse_date(query, today=today)
    if born is None:
        ctx.say(ctx.t("age_how"))
        return
    if born > today:
        ctx.say(ctx.t("age_future"))
        return
    years, months, days = age_on(born, today)
    ctx.say(
        ctx.t("age_result", years=years, months=months, days=days)
    )


# ---------------------------------------------------------------------------
# 19. Temperature ("convert ..." still goes through the convert skill)
# ---------------------------------------------------------------------------

_TEMP_RE = re.compile(
    r"(-?[\d.]+)\s*(celsius|fahrenheit|kelvin|c|f|k)\b"
    r"\s*(?:to|in|mein|me)\s*(celsius|fahrenheit|kelvin|c|f|k)\b")

_TEMP_NAMES = {
    "c": "celsius", "f": "fahrenheit", "k": "kelvin",
    "celsius": "celsius", "fahrenheit": "fahrenheit", "kelvin": "kelvin",
}


def convert_temperature(value: float, src: str, dst: str) -> float | None:
    """Celsius/Fahrenheit/Kelvin conversion (via features.convert_units)."""
    src = _TEMP_NAMES.get(src.lower(), src.lower())
    dst = _TEMP_NAMES.get(dst.lower(), dst.lower())
    return convert_units(value, src, dst)


@command(
    ["celsius", "fahrenheit", "kelvin"],
    "Temperature conversion (Celsius, Fahrenheit, Kelvin)",
)
def temperature_cmd(ctx, query):
    match = _TEMP_RE.search(query.lower())
    if match is None:
        ctx.say(ctx.t("temp_how"))
        return
    value = float(match.group(1))
    src, dst = match.group(2), match.group(3)
    result = convert_temperature(value, src, dst)
    if result is None:
        ctx.say(ctx.t("temp_how"))
        return
    ctx.say(
        ctx.t(
            "temp_result",
            value=_fmt(value),
            src=_TEMP_NAMES[src],
            result=_fmt(result),
            dst=_TEMP_NAMES[dst],
        )
    )


# ---------------------------------------------------------------------------
# 20. ASCII / character code
# ---------------------------------------------------------------------------

#: Printable characters Peter can name aloud (space to ~).
_ASCII_MIN, _ASCII_MAX = 32, 126


def ascii_code(char: str) -> int | None:
    """ASCII code of a single character, or None for anything else."""
    if not char or len(char) != 1:
        return None
    return ord(char)


def char_from_code(code: int) -> str | None:
    """The printable character for ``code`` (32-126), else None."""
    if not _ASCII_MIN <= code <= _ASCII_MAX:
        return None
    return chr(code)


@command_first(
    ["ascii", "character code", "char code"],
    "ASCII code of a character, or the character for a code",
)
def ascii_cmd(ctx, query):
    # "what is ascii" is a definition question for Wikipedia.
    if _is_definition_question(query):
        return _skills.wiki(ctx, query)
    low = query.lower()
    number = _first_int(low)
    text = _strip_triggers(
        low, "ascii", "character code", "char code", "character",
        "code", "of", "is", "ka", "kya", "hai",
    ).strip()
    # Drop the number itself from the remainder ("ascii 65" leaves
    # "65" behind — that is the code, not a character to look up).
    text = " ".join(re.sub(r"-?\d[\d,]*\.?\d*", " ", text).split())
    if number is not None and not text:
        char = char_from_code(number)
        if char is None:
            ctx.say(ctx.t("ascii_range"))
            return
        ctx.say(ctx.t("char_of", code=number, char=char))
        return
    if text:
        char = text.split()[0]
        code = ascii_code(char)
        if code is None:
            ctx.say(ctx.t("ascii_how"))
            return
        ctx.say(ctx.t("ascii_of", char=char, code=code))
        return
    ctx.say(ctx.t("ascii_how"))


# ---------------------------------------------------------------------------
# 21. Leap year
# ---------------------------------------------------------------------------

def is_leap_year(year: int) -> bool:
    """Gregorian leap-year rule: /400, or /4 but not /100."""
    return year % 400 == 0 or (year % 4 == 0 and year % 100 != 0)


@command(
    ["leap year", "leap saal"],
    "Check whether a year is a leap year",
)
def leap_year_cmd(ctx, query):
    year = _first_int(query)
    if year is None or not 1 <= year <= 9999:
        ctx.say(ctx.t("leap_how"))
        return
    ctx.say(
        ctx.t("leap_yes" if is_leap_year(year) else "leap_no", year=year)
    )


# ---------------------------------------------------------------------------
# 22. Days in a month
# ---------------------------------------------------------------------------

def days_in_month(year: int, month: int) -> int | None:
    """Days in ``month`` of ``year`` (February honours leap years)."""
    if not 1 <= month <= 12:
        return None
    return calendar.monthrange(year, month)[1]


def _parse_month(query: str) -> int | None:
    """Month number from a name/abbreviation, or a bare 1-12."""
    low = (query or "").lower()
    for name, number in sorted(_MONTHS.items(), key=lambda kv: -len(kv[0])):
        if re.search(rf"\b{name}\b", low):
            return number
    return None


@command(
    ["days in", "days in a month", "kitne din mahine", "how many days in"],
    "How many days in a month (February honours leap years)",
)
def days_in_month_cmd(ctx, query):
    month = _parse_month(query)
    values = _numbers(query)
    year = None
    for value in values:
        if value == int(value) and value >= 1000:
            year = int(value)
            break
    if month is None:
        # A bare month number: "how many days in month 2".
        for value in values:
            if value == int(value) and 1 <= value <= 12:
                month = int(value)
                break
    if month is None:
        ctx.say(ctx.t("days_in_month_how"))
        return
    if year is None:
        year = datetime.date.today().year
    days = days_in_month(year, month)
    if days is None:  # pragma: no cover - _parse_month bounds it
        ctx.say(ctx.t("days_in_month_how"))
        return
    ctx.say(
        ctx.t(
            "days_in_month",
            month=calendar.month_name[month],
            year=year,
            days=days,
        )
    )


# ---------------------------------------------------------------------------
# 23. Square / cube / roots
# ---------------------------------------------------------------------------

def square(number: float) -> float:
    return number * number


def cube(number: float) -> float:
    return number * number * number


def sqrt(number: float) -> float | None:
    """Square root, or None for a negative number (no real root)."""
    if number < 0:
        return None
    return math.sqrt(number)


def cbrt(number: float) -> float:
    """Real cube root (negative inputs work: cbrt(-8) == -2)."""
    if number < 0:
        return -((-number) ** (1 / 3))
    return number ** (1 / 3)


@command(
    ["square root", "square of", "cube of", "cube root", "sqrt"],
    "Square, cube, square root and cube root",
)
def power_cmd(ctx, query):
    low = query.lower()
    values = _numbers(low)
    if not values:
        ctx.say(ctx.t("power_how"))
        return
    number = values[0]
    if "square root" in low or "sqrt" in low:
        result = sqrt(number)
        if result is None:
            ctx.say(ctx.t("sqrt_negative"))
            return
        ctx.say(
            ctx.t("sqrt_result", number=_fmt(number), result=_fmt(result))
        )
    elif "cube root" in low:
        ctx.say(
            ctx.t(
                "cbrt_result",
                number=_fmt(number),
                result=_fmt(cbrt(number)),
            )
        )
    elif "cube" in low:
        ctx.say(
            ctx.t(
                "cube_result",
                number=_fmt(number),
                result=_fmt(cube(number)),
            )
        )
    else:  # "square of ..."
        ctx.say(
            ctx.t(
                "square_result",
                number=_fmt(number),
                result=_fmt(square(number)),
            )
        )


# ---------------------------------------------------------------------------
# 24. Tip
# ---------------------------------------------------------------------------

def tip(bill: float, pct: float) -> tuple[float, float]:
    """(tip amount, total) for a bill and a tip percent."""
    amount = bill * pct / 100.0
    return amount, bill + amount


@command(
    ["tip calculator", "calculate tip", "tip on", "tip kitna", "tip "],
    "Tip on a bill (e.g. tip 15 percent on 500)",
)
def tip_cmd(ctx, query):
    low = query.lower()
    pct_match = re.search(r"([\d.]+)\s*(?:%|percent)", low)
    values = _numbers(low)
    pct = float(pct_match.group(1)) if pct_match else None
    bill = None
    for value in values:
        if pct is not None and value == pct:
            continue
        bill = value
        break
    if pct is None:
        # No "percent" word: two numbers -> the smaller is the tip %.
        if len(values) >= 2:
            pct, bill = sorted(values[:2])
        else:
            ctx.say(ctx.t("tip_how"))
            return
    if bill is None or bill <= 0 or pct < 0:
        ctx.say(ctx.t("tip_how"))
        return
    amount, total = tip(bill, pct)
    ctx.say(
        ctx.t("tip_result", tip=_fmt(amount), total=_fmt(total))
    )


# ---------------------------------------------------------------------------
# 25. Weekday of a date
# ---------------------------------------------------------------------------

@command(
    ["what day", "which day", "day of the week", "kis din"],
    "What day of the week a date falls on",
)
def weekday_cmd(ctx, query):
    today = datetime.date.today()
    target = parse_date(query, today=today)
    if target is None:
        dates = _find_dates(query, today)
        target = dates[0] if dates else None
    if target is None:
        ctx.say(ctx.t("weekday_how"))
        return
    moment = datetime.datetime(target.year, target.month, target.day)
    if ctx.lang == "hi":
        day = format_date_hindi(moment).split(",")[0]
        date_str = format_date_hindi(moment)
    elif ctx.lang == "bho":
        day = format_date_bhojpuri(moment).split(",")[0]
        date_str = format_date_bhojpuri(moment)
    else:
        day = moment.strftime("%A")
        date_str = moment.strftime("%d %B %Y")
    ctx.say(ctx.t("weekday_result", date=date_str, day=day))


# ---------------------------------------------------------------------------
# Register into the skill registry (import-time side effect, by design:
# importing this module is what wires the skills in — see the module
# docstring). Priority entries go first so they win over the earlier
# "stop" / "time" handlers; the rest are appended after the core skills.
# ---------------------------------------------------------------------------

# Idempotent: a second import of this module must never duplicate
# handlers in the registry.
if all(e not in _skills.COMMANDS for e in _PRIORITY_COMMANDS):
    _skills.COMMANDS[0:0] = _PRIORITY_COMMANDS
if all(e not in _skills.COMMANDS for e in EXTRA_COMMANDS):
    _skills.COMMANDS.extend(EXTRA_COMMANDS)
