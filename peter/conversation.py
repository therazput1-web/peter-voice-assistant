"""Multi-turn conversation (v3.4.0).

Peter used to treat every command as a fresh start. This module keeps
the last few turns in session memory (never persisted) so follow-ups
work: "aur batao" repeats the last question, "usko yaad rakhna" saves
the last mentioned thing, "uska mausam kaisa hai" re-asks the weather
for the last city Peter talked about.

Only the common, unambiguous patterns are resolved here — anything
else falls through to normal handling. Session-only by default.
"""

from __future__ import annotations

import re

MAX_TURNS = 6

#: Exact follow-up phrases that ask for the last command again.
#: Exact match only (after stripping trailing punctuation): a longer
#: command must never be swallowed — e.g. "remember that my favourite
#: colour is blue" is a taught-memory command, not a follow-up, and
#: "continue the quiz" is not "continue".
_MORE_PHRASES = {
    "aur batao",
    "aur kya",
    "aur",
    "tell me more",
    "what else",
    "more",
    "uske baad kya",
    "aage kya",
    "aage batao",
    "continue",
    "phir kya",
    "repeat",
    "what happened after that",
    "dusra wala",
    "aur wo dusra wala",
    "dusra",
    # "woh bhi batao" ("tell that too") is a follow-up on the last
    # answer, like "aur batao": after "what is the date today" it
    # re-runs the date question (rr23).
    "woh bhi batao",
}

#: Exact phrases that ask Peter to repeat its last answer.
#: Exact match only (after stripping trailing punctuation), for the
#: same reason as above — "repeat that my favourite colour is blue"
#: is a taught-memory command and "repeat the quiz" is a new
#: command, not a follow-up. PETER 6.0 Phase 2, F6: these resolve to
#: ("say_again", last_peter()) — the literal last answer — falling
#: back to re-running the last user command when no reply was
#: recorded. "Tell me another one" is deliberately NOT here: it
#: asks for a NEW instance, not a repeat (see _ANOTHER_PHRASES).
_SAY_AGAIN_PHRASES = {
    "repeat that",
    "say that again",
    "tell me again",
    "say it again",
    "repeat it",
    "usko dobara batao",
    "yeh phir se batao",
    "phir se batao",
    "dobara batao",
}

#: Exact phrases that ask for ANOTHER instance of the last thing
#: ("tell me another one please" after a quote, a joke, a song).
#: Exact match only, like the sets above. These resolve to
#: ("repeat", last_user()) — RE-RUNNING the last user command,
#: not re-saying the last answer: re-running a joke/quote command
#: produces a NEW joke/quote (the handler picks a fresh one each
#: time), which is what "another one" means, while re-running a
#: deterministic command just repeats its answer (the same
#: behaviour as "aur batao"). PETER 6.0 Phase 3, F6: without this
#: the follow-up fell through to the LLM, which hallucinated an
#: unrelated answer ("tell me another one please" -> July weather).
_ANOTHER_PHRASES = {
    "tell me another one please",
    "tell me another one",
    "give me another one",
    "another one please",
    "another one",
    "one more please",
    "one more",
    # "do it again" re-runs the last command (a NEW coin flip, a
    # NEW quote) — the same repeat semantics as "aur batao", which
    # already re-runs the last command. Like "aur batao", this
    # repeats a side-effecting command if that was the last one;
    # the confirmation-gated flows (tool calls, deletes) still
    # need their own yes/nonce on the re-run.
    "do it again",
    "do that again",
    # Bhojpuri "another one" (rr10, Phase 16): the repeat
    # mechanism itself already works ("tell me another one" after
    # a joke re-runs the joke command); only the Bhojpuri form
    # was missing from this exact-match set.
    "ek aur sunao",
    "aur sunao",
}

#: Exact phrases that ask Peter to remember the last mentioned thing.
#: Exact match only, for the same reason as above.
_REMEMBER_PHRASES = {
    "usko yaad rakhna",
    "isko yaad rakhna",
    "remember it",
    "remember that",
    "yaad rakhna",
    "usey yaad rakhna",
}

_WEATHER_PRONOUN_RE = re.compile(
    r"\b(us(ka|ke|ki)|wahan ka|there)\b.*\b(mausam|weather)\b"
    r"|\b(mausam|weather)\b.*\b(us(ka|ke|ki)|wahan ka|there)\b"
)


class ConversationContext:
    """Last few turns of this session + the last topic mentioned."""

    def __init__(self, max_turns: int = MAX_TURNS):
        self.max_turns = max_turns
        self.turns: list[dict] = []  # {"role": "user"|"peter", "text": ...}
        self.last_topic: str = ""
        self.last_city: str = ""
        # P4.1 P3 item 82: entities mentioned in this session, in
        # order — {"kind", "target", "label", "turn"}. "usko hata do"
        # ("delete that") resolves against the most recent one. The
        # turn number is the count of recorded turns so far, so
        # entities noted together (one user command that mentions two
        # things) share a turn and read as ambiguous, never guessed.
        self.entities: list[dict] = []
        self._turn_no = 0

    def add(self, role: str, text: str) -> None:
        """Record one turn (user or Peter)."""
        text = (text or "").strip()
        if not text:
            return
        self.turns.append({"role": role, "text": text})
        self.turns = self.turns[-self.max_turns :]
        self._turn_no += 1

    def note_entity(self, kind: str, target, label: str = "") -> None:
        """Remember an entity just mentioned or acted on.

        ``kind`` is one of "expense", "deadline", "contact", "habit"
        (kinds the assistant can act on) — anything else is recorded
        but never resolved to a delete. ``target`` is the object the
        resolver returns (e.g. ``{"id": 3, "amount": 100.0,
        "note": "chai"}``); ``label`` is the human-readable name for
        confirmation prompts. Only the last 12 entities are kept.
        """
        if not kind:
            return
        self.entities.append({
            "kind": str(kind),
            "target": target,
            "label": str(label or ""),
            "turn": self._turn_no,
        })
        self.entities = self.entities[-12:]

    def last_mentioned_entities(self) -> list[dict]:
        """Entities mentioned in the most recent turn that mentioned any.

        [] when nothing was ever noted. More than one entry means the
        latest mention was ambiguous ("that" could be either) — the
        caller must clarify, not pick one. Entities older than the
        turn window (``max_turns``) are stale and never returned: a
        "that" from six turns ago is not a referent any more.
        """
        if not self.entities:
            return []
        cutoff = self._turn_no - self.max_turns
        fresh = [e for e in self.entities if e["turn"] > cutoff]
        if not fresh:
            return []
        latest = max(e["turn"] for e in fresh)
        return [e for e in fresh if e["turn"] == latest]

    def turn_number(self) -> int:
        """Count of turns recorded so far (user + Peter).

        Lets a caller tell whether a value noted on an earlier turn
        is still the immediately preceding one: the count grows by
        one per recorded turn, so a value noted N turns ago is
        ``turn_number() - N`` behind.
        """
        return self._turn_no

    def last_user(self) -> str | None:
        """The last real user command (follow-ups themselves are skipped,
        so "aur batao" twice still repeats the original question)."""
        for turn in reversed(self.turns):
            if turn["role"] != "user":
                continue
            text = (turn["text"] or "").strip().lower().rstrip("?!. ")
            if (text in _MORE_PHRASES or text in _REMEMBER_PHRASES
                    or text in _SAY_AGAIN_PHRASES
                    or text in _ANOTHER_PHRASES):
                continue
            return turn["text"]
        return None

    def last_peter(self) -> str | None:
        """The last thing Peter said, or None."""
        for turn in reversed(self.turns):
            if turn["role"] == "peter":
                return turn["text"]
        return None

    def note_topic(self, topic: str) -> None:
        """Remember the topic of the last question (city, person, thing)."""
        topic = (topic or "").strip()
        if topic:
            self.last_topic = topic

    def note_city(self, city: str) -> None:
        """Remember the last city Peter gave the weather for."""
        city = (city or "").strip()
        if city:
            self.last_city = city

    def resolve(self, query: str) -> tuple[str, str | None] | None:
        """Resolve a follow-up into an action.

        Works on the RAW (pre-translation) query: Roman-Hindi
        follow-ups ("uske baad kya", "usko yaad rakhna") only match
        before the Hindi->English translation rewrites them.

        Returns ("remember", topic|None), ("repeat", last_query|None),
        ("say_again", last_reply|None) or ("weather", city|None);
        None when this is not a follow-up. A None value means
        "matched, but there is nothing to refer to" — the caller
        answers with the no-last-turn message (or, for "say_again",
        falls back to re-running the last user command).
        """
        low = (query or "").strip().lower().rstrip("?!. ")
        if low in _REMEMBER_PHRASES:
            return ("remember", self.last_topic or None)
        if low in _SAY_AGAIN_PHRASES:
            return ("say_again", self.last_peter())
        if low in _MORE_PHRASES or low in _ANOTHER_PHRASES:
            return ("repeat", self.last_user())
        if _WEATHER_PRONOUN_RE.search(low) and self.last_city:
            return ("weather", self.last_city)
        return None
