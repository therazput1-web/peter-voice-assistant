"""Per-user knowledge loading for the Termux phone assistant.

Extracted verbatim from ``android/peter_android.py`` (Phase 1, F1.1);
mirrors ``peter/knowledge.py`` on the laptop. Personal data lives in
the user's own profile under ``~/.peter/profile/``, never in the repo.
"""

from __future__ import annotations

import json
import os

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: Per-user local profile first, then the repo root (backwards
#: compatibility — a local knowledge.json there is gitignored, never
#: pushed), then the shipped knowledge.example.json template.
PROFILE_DIR = os.environ.get(
    "PETER_PROFILE_DIR",
    os.path.join(os.path.expanduser("~"), ".peter", "profile"),
)
REPO_ROOT = os.path.normpath(os.path.join(_BASE_DIR, ".."))
KNOWLEDGE_PATH = os.path.normpath(os.path.join(_BASE_DIR, "..", "knowledge.json"))
KNOWLEDGE_EXAMPLE_PATH = os.path.normpath(
    os.path.join(_BASE_DIR, "..", "knowledge.example.json")
)
PRIVATE_PATH = os.path.normpath(os.path.join(_BASE_DIR, "..", "my_info_private.json"))

# Personal knowledge about the user (mirrors peter/knowledge.py on the laptop)
# --------------------------------------------------------------------------

def load_knowledge_file(path: str) -> dict:
    """Load a JSON knowledge file ({} if missing or unreadable)."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _load_first_existing(paths) -> dict:
    """Load the first candidate that exists and parses to a non-empty dict."""
    for path in paths:
        if os.path.exists(path):
            data = load_knowledge_file(path)
            if data:
                return data
    return {}


def load_knowledge() -> dict:
    """Profile knowledge: ~/.peter/profile/ first, then repo, then example."""
    return _load_first_existing(
        [
            os.path.join(PROFILE_DIR, "knowledge.json"),
            KNOWLEDGE_PATH,
            KNOWLEDGE_EXAMPLE_PATH,
        ]
    )


def load_private_info() -> dict:
    """Local-only private facts: profile dir first, then the repo root."""
    return _load_first_existing(
        [os.path.join(PROFILE_DIR, "my_info_private.json"), PRIVATE_PATH]
    )


def short_bio(knowledge: dict) -> str:
    """One line about the user, built only from loaded facts ('' if unknown)."""
    if not knowledge.get("name") or not knowledge.get("college"):
        return ""
    name = knowledge.get("name", "the user")
    course = knowledge.get("course", "")
    semester = knowledge.get("semester", "")
    college = knowledge.get("college", "")
    hometown = knowledge.get("hometown", "")
    return (
        f"{name} is a {course} student ({semester}) at {college}, "
        f"from {hometown}."
    )


def answer_about_user(query: str, knowledge: dict, private: dict | None = None) -> str | None:
    """Answer a question about the user from loaded facts, or None if unknown.

    Returns None when the question matches no known topic — the caller must
    say it does not know, never invent an answer.
    """
    q = query.lower()
    private = private or {}
    name = knowledge.get("name", "the user")

    if any(k in q for k in ("who am i", "tell me about me", "about me", "about myself")):
        bio = short_bio(knowledge)
        if not bio:
            return None
        goal = knowledge.get("career_goal", "")
        if goal:
            goal_text = goal[0].lower() + goal[1:] if goal[0].isupper() else goal
            bio += f" His goal is to {goal_text}."
        return bio

    if any(k in q for k in ("mera naam", "my name", "what is my name", "what's my name")):
        return f"Your name is {name}."

    if any(k in q for k in ("kahan padhta", "mera college", "my college", "university")):
        return (
            f"You study {knowledge.get('course', '')} "
            f"({knowledge.get('semester', '')}, {knowledge.get('section', '')}) "
            f"at {knowledge.get('college', '')}."
        )

    if any(k in q for k in ("mera youtube", "my youtube", "mera channel", "my channel")):
        channel = knowledge.get("youtube_channel", {})
        return (
            f"Your YouTube channel is {channel.get('name', '')} "
            f"({channel.get('handle', '')})."
        )

    if any(k in q for k in ("mera goal", "my goal")):
        goal = knowledge.get("career_goal", "")
        goal_text = goal[0].lower() + goal[1:] if goal and goal[0].isupper() else goal
        return f"Your goal is to {goal_text}."

    if any(k in q for k in ("mere bots", "my bots", "telegram bot", "mera telegram")):
        bot = knowledge.get("telegram_bot", "")
        if not bot:
            return None
        return f"Your Telegram AI bot is {bot}."

    if any(k in q for k in ("kahan se", "hometown")):
        return f"You are from {knowledge.get('hometown', '')}."

    if any(k in q for k in ("mera interest", "my interests", "kis cheez me interest")):
        interests = knowledge.get("interests", [])
        return f"You are interested in {', '.join(interests)}."

    if any(k in q for k in ("training",)):
        training = knowledge.get("training", {})
        return (
            f"You are registered for {training.get('name', '')}, "
            f"{training.get('dates', '')}, {training.get('time', '')}."
        )

    if any(k in q for k in ("gid", "student ambassador", "ambassador")):
        return (
            "You are a Student Ambassador, "
            f"GID {knowledge.get('gemini_ambassador_gid', '')}."
        )

    if any(k in q for k in ("github", "mera repo", "my repo", "daily repo")):
        return f"Your daily GitHub repo is {knowledge.get('github_daily_repo', '')}."

    if any(k in q for k in ("phone number", "mera number", "my number", "mobile number")):
        phone = private.get("phone")
        if phone:
            return f"Your phone number is {phone}."
        return "I don't have your phone number saved on this device."

    if any(k in q for k in ("date of birth", "dob", "mera birthday", "my birthday")):
        dob = private.get("date_of_birth")
        if dob:
            return f"Your date of birth is {dob}."
        return "I don't have your date of birth saved on this device."

    if any(k in q for k in ("mera email", "my email", "meri email", "email id", "mail id")):
        emails = private.get("emails") or []
        if emails:
            return "Your emails are " + " and ".join(emails) + "."
        return "I don't have your email saved on this device."

    return None


