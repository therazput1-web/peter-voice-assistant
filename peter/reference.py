"""Anaphora / reference resolution (Phase 2, A2.5).

"usko call karo" and "wahi wala kharcha delete karo" only make sense
against what just happened: the last person mentioned, the last
expense recorded, the last deadline stored. This module resolves
those references against the conversation context (``peter.conversation``)
plus recent state (the store: last expense / deadline / contact).

Resolution is deliberately narrow and explicit: a pronoun only
resolves when there IS a recent referent of the right kind, and the
resolver says which object it picked, so the caller can confirm it
out loud ("Delete the ₹100 chai expense?") instead of acting on a
guess. When nothing matches, it returns None and the caller asks
for clarification (A2.5 clarification flow) instead of guessing.

Reference forms handled (Roman Hindi + English):

- "usko / use / isko call karo" — call the last contact/person.
- "wahi wala kharcha / us kharche ko / wo wala kharcha ... delete
  karo / hatao / mitao" — the most recent expense.
- "wahi wala / us ... deadline / assignment ... delete karo" — the
  most recent deadline.
- "usko / wahi wala ... yaad dilao" — remind about the last topic.
- "uska / uske ... mausam" — weather for the last city (also in
  ``peter.conversation``; resolved here the same way for the agent
  loop, which does not go through the conversation module).
"""

from __future__ import annotations

import re
import sqlite3

#: Pronouns that refer to "the person/thing just mentioned".
_PERSON_PRONOUNS = ("usko", "use", "isko", "ise", "usey", "him", "her", "them")
#: Demonstratives that refer to "that same one".
_SAME_MARKERS = ("wahi wala", "wahi wali", "wo wala", "woh wala", "us ", "that same", "the same")
_CALL_WORDS = ("call", "phone", "dial")
_DELETE_WORDS = ("delete", "hatao", "mitao", "remove", "cancel")
_REMIND_WORDS = ("yaad dilao", "remind", "reminder")
_EXPENSE_WORDS = ("kharcha", "kharch", "expense", "kharche")
_DEADLINE_WORDS = ("deadline", "assignment")


class RecentState:
    """What the resolver may refer to. All fields optional.

    The agent loop builds one from the store + conversation context;
    tests build one by hand. ``last_expense`` is a dict like
    ``{"id": 3, "amount": 100.0, "note": "chai"}``; ``last_deadline``
    like ``{"id": 1, "title": "DBMS", "due": "2026-12-10"}``;
    ``last_contact`` like ``{"name": "Mom", "number": "..."}``.
    """

    def __init__(self, last_contact=None, last_expense=None,
                 last_deadline=None, last_habit=None, last_city=None,
                 last_topic=None):
        self.last_contact = last_contact
        self.last_expense = last_expense
        self.last_deadline = last_deadline
        self.last_habit = last_habit
        self.last_city = last_city
        self.last_topic = last_topic

    @classmethod
    def from_store(cls, store, context=None) -> "RecentState":
        """Build from a :class:`peter.store.PeterStore` + context.

        Reads the newest row of each table (the store is the
        authority; the JSON files are not consulted). A missing or
        closed store gives an empty state — resolution then returns
        None instead of guessing.
        """
        state = cls()
        if context is not None:
            state.last_city = getattr(context, "last_city", "") or None
            state.last_topic = getattr(context, "last_topic", "") or None
        if store is None:
            return state
        try:
            rows = store.conn.execute(
                "SELECT name, phone FROM contacts ORDER BY id DESC LIMIT 1"
            ).fetchall()
            if rows:
                state.last_contact = {"name": rows[0]["name"], "number": rows[0]["phone"]}
            rows = store.conn.execute(
                "SELECT id, amount, note FROM expenses ORDER BY id DESC LIMIT 1"
            ).fetchall()
            if rows:
                state.last_expense = {"id": rows[0]["id"], "amount": rows[0]["amount"], "note": rows[0]["note"]}
            rows = store.conn.execute(
                "SELECT id, title, due FROM deadlines ORDER BY id DESC LIMIT 1"
            ).fetchall()
            if rows:
                state.last_deadline = {"id": rows[0]["id"], "title": rows[0]["title"], "due": rows[0]["due"]}
        except (sqlite3.Error, AttributeError, TypeError, ValueError):
            # A store error must never break a turn: empty state.
            return cls(
                last_city=state.last_city, last_topic=state.last_topic
            )
        return state


def _has(words: tuple[str, ...], low: str) -> bool:
    return any(re.search(r"\b" + re.escape(w) + r"\b", low) for w in words)


def _has_phrase(phrases: tuple[str, ...], low: str) -> bool:
    return any(p in low for p in phrases)


def resolve(query: str, state: RecentState | None = None,
            context=None) -> dict | None:
    """Resolve a reference in ``query`` against recent state.

    Returns ``{"action", "target", "note"}`` or None. ``action`` is
    one of "call", "delete_expense", "delete_deadline",
    "remind_about", "weather_city". ``target`` is the resolved
    object (or city string). ``note`` is the confirmation sentence
    the caller speaks before acting.
    """
    low = (query or "").strip().lower()
    if not low:
        return None
    if state is None:
        state = RecentState.from_store(None, context)
    if context is not None and state.last_city is None:
        state.last_city = getattr(context, "last_city", "") or None
    if context is not None and state.last_topic is None:
        state.last_topic = getattr(context, "last_topic", "") or None

    # "usko call karo" — the last person mentioned.
    if _has(_CALL_WORDS, low) and (
        _has(_PERSON_PRONOUNS, low) or _has_phrase(_SAME_MARKERS, low)
    ):
        if state.last_contact:
            contact = state.last_contact
            return {
                "action": "call",
                "target": contact,
                "note": f"Call {contact.get('name', 'them')}?",
            }
        return None

    # "wahi wala kharcha delete karo" — the most recent expense.
    if _has(_DELETE_WORDS, low) and _has(_EXPENSE_WORDS, low):
        if state.last_expense:
            expense = state.last_expense
            return {
                "action": "delete_expense",
                "target": expense,
                "note": (
                    f"Delete the ₹{expense.get('amount'):g} "
                    f"{expense.get('note', '')} expense?"
                ),
            }
        return None

    # "wahi wala deadline delete karo" — the most recent deadline.
    if _has(_DELETE_WORDS, low) and _has(_DEADLINE_WORDS, low):
        if state.last_deadline:
            deadline = state.last_deadline
            return {
                "action": "delete_deadline",
                "target": deadline,
                "note": f"Delete the {deadline.get('title', '')} deadline?",
            }
        return None

    # "usko yaad dilao" — remind about the last topic.
    if _has_phrase(_REMIND_WORDS, low) and (
        _has(_PERSON_PRONOUNS, low) or _has_phrase(_SAME_MARKERS, low)
    ):
        if state.last_topic:
            return {
                "action": "remind_about",
                "target": state.last_topic,
                "note": f"Remind you about {state.last_topic}?",
            }
        return None

    # "uska mausam kaisa hai" — weather for the last city.
    if "mausam" in low or "weather" in low:
        if re.search(r"\b(us(ka|ke|ki)|wahan ka|there)\b", low):
            if state.last_city:
                return {
                    "action": "weather_city",
                    "target": state.last_city,
                    "note": f"Weather in {state.last_city}?",
                }
            return None
    return None


#: Delete verbs for the bare form ("usko hata do" — no object noun).
_BARE_DELETE_VERBS = ("delete", "hatao", "mitao", "remove", "cancel")
_BARE_DELETE_PHRASES = ("hata do", "mita do", "delete karo", "hata de")
#: Pronouns / demonstratives with no object noun attached.
_BARE_PRONOUNS = ("usko", "isko", "use", "ise", "usey", "him", "her",
                  "them", "it", "that")
_BARE_SAME_MARKERS = ("wahi wala", "wahi wali", "wo wala", "woh wala",
                      "that one", "that same")
#: Object nouns: when one of these is present the query is NOT bare —
#: the typed form in :func:`resolve` handles it ("wahi wala kharcha
#: delete karo"). A bare query names no object at all.
_BARE_OBJECT_NOUNS = (
    _EXPENSE_WORDS + _DEADLINE_WORDS
    + ("reminder", "alarm", "timer", "note", "habit", "goal", "diary",
       "contact", "number", "photo", "file", "task", "song")
)
#: Kinds a bare delete may resolve to. Contacts, habits and topics
#: have no voice-delete path, so "that" meaning one of them must
#: clarify, never resolve to a delete of something else.
_BARE_DELETABLE_KINDS = {
    "expense": "delete_expense",
    "deadline": "delete_deadline",
}


def is_bare_delete(query: str) -> bool:
    """True when ``query`` is a bare "delete that" (no object noun).

    The assistant uses this to decide whether a bare delete deserves
    its own clarification ("Which one do you mean?") instead of
    falling through to the typed handlers, which would ask about an
    amount the user never said.
    """
    low = (query or "").strip().lower()
    return bool(low) and _is_bare_delete(low)


def _is_bare_delete(low: str) -> bool:
    """True for a delete with a pronoun but no object noun.

    "usko hata do", "wahi wala delete karo", "delete that", "remove
    it" — a delete verb plus a bare pronoun/demonstrative, and no
    object noun anywhere in the query. Anything with an object noun
    ("wahi wala kharcha delete karo") is a typed form, not bare.
    """
    has_verb = _has(_BARE_DELETE_VERBS, low) or _has_phrase(
        _BARE_DELETE_PHRASES, low)
    if not has_verb:
        return False
    has_pronoun = _has(_BARE_PRONOUNS, low) or _has_phrase(
        _BARE_SAME_MARKERS, low)
    if not has_pronoun:
        return False
    if _has(_BARE_OBJECT_NOUNS, low):
        return False
    return True


def _bare_result(kind: str, target: dict) -> dict:
    """The resolve() result shape for a bare-delete resolution."""
    if kind == "expense":
        try:
            amount = float(target.get("amount") or 0)
        except (TypeError, ValueError):
            amount = 0.0
        return {
            "action": "delete_expense",
            "target": target,
            "note": (
                f"Delete the ₹{amount:g} "
                f"{target.get('note', '')} expense?"
            ),
        }
    return {
        "action": "delete_deadline",
        "target": target,
        "note": f"Delete the {target.get('title', '')} deadline?",
    }


def resolve_bare_delete(query: str, state: RecentState | None = None,
                        context=None) -> dict | None:
    """Resolve a bare "delete that" against the last mentioned entity.

    "usko hata do" / "wahi wala" / "delete that" name no object, so
    the referent is the last entity mentioned in the conversation
    window (``context.last_mentioned_entities()``). Only expense and
    deadline entities can resolve — they are the only kinds with a
    voice-delete path.

    Returns ``{"action", "target", "note"}`` (the ``note`` is the
    confirmation sentence the caller speaks before anything is
    deleted) or None. None means "clarify, do not guess":

    - no bare-delete shape (no delete verb, no pronoun, or an object
      noun is present — the typed form in :func:`resolve` owns it);
    - the latest mention names two or more entities ("that" could be
      either one);
    - the latest mention is a kind with no delete path (a contact, a
      habit, a topic);
    - nothing was mentioned at all (and the store fallback below
      finds zero — or more than one — deletable things).

    Store fallback: when the conversation window holds no entity at
    all, the newest store rows are consulted — but only when exactly
    ONE deletable kind exists there (an expense and no deadline, or
    a deadline and no expense). Two kinds in the store is ambiguous
    and returns None: recency across different tables is not a
    referent.
    """
    low = (query or "").strip().lower()
    if not low or not _is_bare_delete(low):
        return None
    if context is not None:
        mentioned = getattr(context, "last_mentioned_entities", None)
        entities = mentioned() if callable(mentioned) else []
        if entities:
            if len(entities) == 1:
                kind = entities[0].get("kind")
                target = entities[0].get("target")
                # A malformed entity (no dict target) is not a
                # referent — clarify rather than crash or guess.
                if kind in _BARE_DELETABLE_KINDS and isinstance(target, dict):
                    return _bare_result(kind, target)
            return None
    if state is None:
        state = RecentState.from_store(None, context)
    candidates = []
    if state.last_expense:
        candidates.append(("expense", state.last_expense))
    if state.last_deadline:
        candidates.append(("deadline", state.last_deadline))
    if len(candidates) == 1:
        kind, target = candidates[0]
        return _bare_result(kind, target)
    return None
