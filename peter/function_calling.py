"""Allowlisted, guarded function calling (v3.7.0, Priority #2).

The v3.7.0 probe (``scripts/probe_json.py``, report in the scratch
dir) cleared the pre-declared ship bar: 45/48 value-exact (94%, bar
>= 90%) on single-tool prompts at temperature 0.0 with the expense
category constrained to an enum. The comparison re-run at the
v3.6.0 settings (temp 0.7, free-text category) reproduced 8/10 —
the enum + temperature 0.0 is what fixed the "chai filed as tea"
failure. The only failure mode left was the model inventing a
category word outside the enum ("books" for a book) — which the
validator below now normalises ("books" -> "shopping") or rejects.

One more probe was run on a multi-tool prompt (all 8 tools listed
at once): 3/27 value-exact (11%) — the model echoes the
add_expense example ({"action": "add_expense", "amount": 100,
"category": "food"}) for nearly every request, including timer,
alarm, weather and notes questions; all 3 passes were the chai
case whose expected output IS that example. The shipped path
therefore does NOT list all tools at once. :func:`tool_for_intent`
picks the tool by keyword (the same deterministic routing the
skill registry uses) and the model only fills in that one tool's
arguments — exactly the configuration the 45/48 number was
measured on. (Multi-tool report:
json-probe-v37-multitool.json in the scratch dir.)

Even at 94%, the model is wrong ~1 time in 16, so this module is
built so a wrong model output can never act on its own:

1. **Allowlist** — only the tools in :data:`TOOLS` exist. Any other
   ``"action"`` is refused.
2. **Validation** — :func:`validate_tool_call` checks every argument
   (type, range, HH:MM time format, category enum). A category word
   outside the enum is normalised through an explicit synonym map
   first ("books" -> "shopping", "tea"/"chai" -> "food"); anything
   still outside the enum is rejected, never acted on.
3. **Confirmation** — consequential tools (anything that writes a
   file or starts a timer/alarm) are only *proposed*: the Assistant
   speaks the proposal and acts only on an explicit "yes" on the
   next turn. Read-only tools (weather, notes search, today's
   expenses) execute at once — there is nothing to undo.
4. **Fallback** — when the model returns no valid tool call, the
   caller falls back to the normal chat answer. A failed parse is
   never an action.

The model is asked at temperature 0.0 (deterministic) with at most
~120 tokens, and only when :func:`is_tool_intent` sees an
action-like request — ordinary questions never pay for a tool
attempt. ``LocalLLM.ask_tool_call`` is the entry point; the
Assistant wires it in ``_ask_llm``.
"""

from __future__ import annotations

import json
import re

#: Expense categories the model may use. The probe showed the model
#: invents plausible-but-wrong words here ("tea", "books") when the
#: category is free text; the enum + validation below is the fix.
EXPENSE_CATEGORIES = ("food", "transport", "shopping", "bills",
                      "entertainment", "other")

#: Deterministic normalisation for category words the model uses
#: instead of the enum. Explicit and small on purpose — anything not
#: listed here and not in the enum is rejected, never guessed.
CATEGORY_SYNONYMS = {
    "tea": "food",
    "chai": "food",
    "coffee": "food",
    "snack": "food",
    "snacks": "food",
    "lunch": "food",
    "dinner": "food",
    "breakfast": "food",
    "books": "shopping",
    "book": "shopping",
    "clothes": "shopping",
    "metro": "transport",
    "bus": "transport",
    "taxi": "transport",
    "cab": "transport",
    "petrol": "transport",
    "fuel": "transport",
    "movie": "entertainment",
    "cinema": "entertainment",
    "electricity": "bills",
    "rent": "bills",
    "recharge": "bills",
    "bill": "bills",
}

#: The shipped tool prompts — one tool per prompt, verbatim the
#: prompts measured by the v3.7.0 probe (``scripts/probe_json.py``,
#: 45/48 value-exact at temp 0.0). The model is good at filling in
#: ONE tool's arguments and bad at choosing among eight: a
#: multi-tool prompt (all tools listed at once) scored 3/27 (11%)
#: — it echoes the add_expense example for every request — so the
#: shipped path does NOT list all tools at once. :func:`tool_for_intent`
#: picks the tool by keyword (the same deterministic routing the
#: skill registry uses) and the model only fills in that tool's
#: arguments, which is exactly the configuration the 45/48 number
#: was measured on.
TOOL_PROMPTS: dict[str, str] = {
    "set_timer": (
        "You are Peter, a voice assistant. You have one tool: "
        "set_timer(minutes). Reply with ONLY a JSON object, no other "
        "text, like {\"action\": \"set_timer\", \"minutes\": 5}."
    ),
    "set_alarm": (
        "You are Peter, a voice assistant. You have one tool: "
        "set_alarm(time). Reply with ONLY a JSON object, no other "
        "text, like {\"action\": \"set_alarm\", \"time\": \"06:30\"}. "
        "Use 24-hour HH:MM format."
    ),
    "add_expense": (
        "You are Peter, a voice assistant. You have one tool: "
        "add_expense(amount, category). Reply with ONLY a JSON object, no "
        "other text, like {\"action\": \"add_expense\", \"amount\": 100, "
        "\"category\": \"food\"}. category MUST be one of these exact words: "
        "food, transport, shopping, bills, entertainment, other. Do not "
        "invent a new category word."
    ),
    "remember": (
        "You are Peter, a voice assistant. You have one tool: "
        "remember(key, value). Reply with ONLY a JSON object, no "
        "other text, like {\"action\": \"remember\", "
        "\"key\": \"favourite colour\", \"value\": \"blue\"}."
    ),
    "weather": (
        "You are Peter, a voice assistant. You have one tool: "
        "weather(city). Reply with ONLY a JSON object, no other "
        "text, like {\"action\": \"weather\", \"city\": \"Example City\"}."
    ),
    "search_notes": (
        "You are Peter, a voice assistant. You have one tool: "
        "search_notes(query). Reply with ONLY a JSON object, no "
        "other text, like {\"action\": \"search_notes\", "
        "\"query\": \"DBMS\"}."
    ),
    "add_reminder": (
        "You are Peter, a voice assistant. You have one tool: "
        "add_reminder(text, time). Reply with ONLY a JSON object, "
        "no other text, like {\"action\": \"add_reminder\", "
        "\"text\": \"call mom\", \"time\": \"20:00\"}. Use 24-hour "
        "HH:MM format for time."
    ),
    "get_expenses_today": (
        "You are Peter, a voice assistant. You have one tool: "
        "get_expenses_today(). Reply with ONLY a JSON object, no "
        "other text, like "
        "{\"action\": \"get_expenses_today\"}."
    ),
}

#: action -> (consequential?, {arg: (kind, constraint)}).
#: kind: "int" | "number" | "time" | "category" | "text".
#: A consequential tool writes a file or starts something; it needs
#: the user's "yes" before it runs. A read-only tool runs at once.
TOOLS: dict[str, dict] = {
    "set_timer": {
        "consequential": True,
        "args": {"minutes": ("int", (1, 600))},
    },
    "set_alarm": {
        "consequential": True,
        "args": {"time": ("time", None)},
    },
    "add_expense": {
        "consequential": True,
        "args": {
            "amount": ("number", (0.01, 10_000_000)),
            "category": ("category", None),
        },
    },
    "remember": {
        "consequential": True,
        "args": {
            "key": ("text", 100),
            "value": ("text", 200),
        },
    },
    "weather": {
        "consequential": False,
        "args": {"city": ("text", 100)},
    },
    "search_notes": {
        "consequential": False,
        "args": {"query": ("text", 200)},
    },
    "add_reminder": {
        "consequential": True,
        "args": {
            "text": ("text", 200),
            "time": ("time", None),
        },
    },
    "get_expenses_today": {
        "consequential": False,
        "args": {},
    },
}

#: Words that mark a request as action-like, so the tool attempt is
#: only made when it could apply. Plain questions skip it.
_TOOL_INTENT_WORDS = (
    "timer", "alarm", "remind", "reminder", "remember", "yaad",
    "expense", "kharcha", "weather", "mausam", "notes", "search",
    "spend", "spent", "wake me", "jagao", "set ", "lagao", "likh",
)

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def is_tool_intent(text: str) -> bool:
    """True when the request looks like an action a tool could do."""
    low = (text or "").lower()
    return any(word in low for word in _TOOL_INTENT_WORDS)


def tool_for_intent(text: str) -> str | None:
    """The single tool a request is asking for, by keyword.

    Deterministic routing (like the skill registry): the model never
    chooses the tool, it only fills in the arguments. Order matters
    — "how much did I spend today" is a question (read-only), not a
    new expense, so it is checked before the expense keywords.
    Returns None when no tool matches.
    """
    low = (text or "").lower()
    if any(
        phrase in low
        for phrase in (
            "how much did i spend", "how much have i spent",
            "aaj ka kharcha", "kitna kharcha", "spent today",
            "spend today", "aaj kitna kharcha",
        )
    ):
        return "get_expenses_today"
    if "timer" in low:
        return "set_timer"
    if "alarm" in low or "wake me" in low or "jagao" in low:
        return "set_alarm"
    if "remind" in low:
        return "add_reminder"
    if any(word in low for word in ("expense", "kharcha", "spent", "spend")):
        return "add_expense"
    if "remember" in low or "yaad" in low:
        return "remember"
    if "weather" in low or "mausam" in low:
        return "weather"
    if "notes" in low:
        return "search_notes"
    return None


def is_consequential(action: str) -> bool:
    """True when the tool writes something or starts something."""
    spec = TOOLS.get(action)
    return bool(spec and spec["consequential"])


def _extract_json(text: str) -> dict | None:
    """Last complete {...} object in ``text`` (same rule as the
    probe: the prompt echo's example JSON comes first, the model's
    completion last)."""
    best: dict | None = None
    depth = 0
    start: int | None = None
    in_string = False
    escaped = False
    for i, ch in enumerate(text or ""):
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            if depth > 0:
                depth -= 1
                if depth == 0 and start is not None:
                    try:
                        parsed = json.loads(text[start : i + 1])
                    except ValueError:
                        parsed = None
                    if isinstance(parsed, dict):
                        best = parsed
                    start = None
    return best


def parse_tool_call(text: str) -> dict | None:
    """Extract the model's tool call, or None when there is none."""
    parsed = _extract_json(text)
    if not parsed or not isinstance(parsed.get("action"), str):
        return None
    return parsed


def _clean_number(value, lo: float, hi: float):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not (lo <= number <= hi):
        return None
    return number


def _clean_time(value) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    match = _TIME_RE.match(text)
    if not match:
        return None
    return f"{int(match.group(1)):02d}:{int(match.group(2)):02d}"


def _clean_category(value) -> str | None:
    if not isinstance(value, str):
        return None
    word = value.strip().lower()
    word = CATEGORY_SYNONYMS.get(word, word)
    return word if word in EXPENSE_CATEGORIES else None


def validate_tool_call(parsed: dict | None) -> tuple[str | None, dict | None, str]:
    """Validate a parsed tool call against the allowlist.

    Returns ``(action, cleaned_args, error)`` — on success
    ``(action, args, "")``; on failure ``(None, None, reason)``.
    Nothing unvalidated ever reaches execution.
    """
    if not isinstance(parsed, dict):
        return None, None, "no JSON object"
    action = parsed.get("action")
    if not isinstance(action, str) or action not in TOOLS:
        return None, None, f"unknown tool: {action!r}"
    spec = TOOLS[action]
    cleaned: dict = {}
    for name, (kind, constraint) in spec["args"].items():
        value = parsed.get(name)
        if kind == "int":
            lo, hi = constraint
            number = _clean_number(value, lo, hi)
            if number is None or int(number) != number:
                return None, None, f"bad {name}: {value!r}"
            cleaned[name] = int(number)
        elif kind == "number":
            lo, hi = constraint
            number = _clean_number(value, lo, hi)
            if number is None:
                return None, None, f"bad {name}: {value!r}"
            cleaned[name] = number
        elif kind == "time":
            when = _clean_time(value)
            if when is None:
                return None, None, f"bad {name}: {value!r}"
            cleaned[name] = when
        elif kind == "category":
            category = _clean_category(value)
            if category is None:
                return None, None, f"bad {name}: {value!r}"
            cleaned[name] = category
        elif kind == "text":
            if not isinstance(value, str) or not value.strip():
                return None, None, f"bad {name}: {value!r}"
            text = " ".join(value.split())
            if len(text) > constraint:
                return None, None, f"{name} too long"
            cleaned[name] = text
    return action, cleaned, ""


def describe_proposal(action: str, args: dict, lang: str = "en") -> str:
    """The confirmation sentence spoken before a consequential tool
    runs — the user hears exactly what will happen, then says yes."""
    if action == "set_timer":
        minutes = args["minutes"]
        if lang in ("hi", "bho"):
            return f"{minutes} minute ka timer lagau?"
        return f"Set a timer for {minutes} minutes?"
    if action == "set_alarm":
        if lang in ("hi", "bho"):
            return f"{args['time']} ka alarm lagau?"
        return f"Set an alarm for {args['time']}?"
    if action == "add_expense":
        amount = args["amount"]
        amount_text = f"{amount:g}"
        if lang in ("hi", "bho"):
            return (
                f"₹{amount_text} ka kharcha {args['category']} me likh du?"
            )
        return f"Record an expense of ₹{amount_text} under {args['category']}?"
    if action == "remember":
        if lang in ("hi", "bho"):
            return (
                f"Yaad rakhun ki {args['key']} {args['value']} hai?"
            )
        return f"Remember that {args['key']} is {args['value']}?"
    if action == "add_reminder":
        if lang in ("hi", "bho"):
            return (
                f"{args['time']} baje yaad dilau: {args['text']}?"
            )
        return f"Remind you at {args['time']} to {args['text']}?"
    return f"Do this: {action} {args}?"
