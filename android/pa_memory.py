"""Moved verbatim from android/peter_android.py (Phase 7.1).

Extracted with extract.py (AST source segments); behaviour
unchanged. The shim android/peter_android.py re-exports
every moved name.
"""

from __future__ import annotations

from pa_config import MAX_TURNS
from pa_data import _MORE_PHRASES, _REMEMBER_PHRASES, _WEATHER_PRONOUN_RE
import sys
from pa_utils import _phone_repo_root



def recall_memory(memory: dict, lang: str = "en") -> str:
    """One spoken line listing everything Peter was taught."""
    if not memory:
        if lang == "hi":
            return "मुझे अभी कुछ याद नहीं है। 'याद रखो...' कहकर सिखाइए।"
        return "I don't remember anything yet. Teach me with: remember that ..."
    parts = [f"{key} is {value}" for key, value in memory.items()]
    if lang == "hi":
        return "मुझे याद है: " + "; ".join(parts) + "।"
    return "I remember: " + "; ".join(parts) + "."


def answer_from_memory(query: str, memory: dict, lang: str = "en") -> str | None:
    """Answer a personal question from taught memory, or None."""
    low = query.lower()
    for key, value in memory.items():
        if key in low:
            label = key[3:] if key.startswith("my ") else key
            if lang == "hi":
                return f"आपका {label}, {value} है।"
            return f"Your {label} is {value}."
    return None


class ConversationContext:
    """Last few turns of this session + the last topic mentioned."""

    def __init__(self, max_turns: int = MAX_TURNS):
        self.max_turns = max_turns
        self.turns: list[dict] = []  # {"role": "user"|"peter", "text": ...}
        self.last_topic: str = ""
        self.last_city: str = ""

    def add(self, role: str, text: str) -> None:
        """Record one turn (user or Peter)."""
        text = (text or "").strip()
        if not text:
            return
        self.turns.append({"role": role, "text": text})
        self.turns = self.turns[-self.max_turns:]

    def last_user(self) -> str | None:
        """The last real user command (follow-ups themselves are skipped,
        so "aur batao" twice still repeats the original question)."""
        for turn in reversed(self.turns):
            if turn["role"] != "user":
                continue
            text = (turn["text"] or "").strip().lower().rstrip("?!. ")
            if text in _MORE_PHRASES or text in _REMEMBER_PHRASES:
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

        Returns ("remember", topic|None), ("repeat", last_query|None)
        or ("weather", city|None); None when this is not a follow-up.
        A None value means "matched, but there is nothing to refer
        to" — the caller answers with the no-last-turn message.
        """
        low = (query or "").strip().lower().rstrip("?!. ")
        if low in _REMEMBER_PHRASES:
            return ("remember", self.last_topic or None)
        if low in _MORE_PHRASES:
            return ("repeat", self.last_user())
        if _WEATHER_PRONOUN_RE.search(low) and self.last_city:
            return ("weather", self.last_city)
        return None


def _phone_brain(ctx):
    """The second brain: the Assistant's lazy one, or a fresh index.

    Test fakes have no ``second_brain()`` — they get a plain index
    over the repo root instead.
    """
    accessor = getattr(ctx, "second_brain", None)
    if callable(accessor):
        try:
            return accessor()
        except Exception:  # noqa: BLE001 - accessor is injected; any failure means "no second brain"
            return None
    try:
        root = _phone_repo_root()
        if root not in sys.path:
            sys.path.insert(0, root)
        from peter.secondbrain import SecondBrain

        return SecondBrain(project_root=root)
    except (ImportError, OSError):
        return None
