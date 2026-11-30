"""Personal knowledge about the user — what Peter knows about them.

Sources, in priority order (first file that exists and parses wins):

1. ``~/.peter/profile/knowledge.json`` — the user's own local profile.
   ``PETER_PROFILE_DIR`` overrides the location (used by tests). This
   file is NEVER in the repo.
2. ``knowledge.json`` next to the project root — a local file, kept
   for backwards compatibility with installs that already have one.
   Gitignored, never pushed.
3. ``knowledge.example.json`` — the shipped template (placeholders
   only) used when no local profile exists, so a fresh install still
   answers "what is my name" with the example values until the user
   fills in their own profile.

``my_info_private.json`` (phone, date of birth, emails — LOCAL ONLY,
gitignored, never pushed) is loaded the same way: profile dir first,
then the project root.

The answer function only answers from loaded data. Anything it does
not know returns None, and the caller must say it does not know —
Peter never invents facts about the user.
"""

from __future__ import annotations

import json
import os

KNOWLEDGE_FILENAME = "knowledge.json"
KNOWLEDGE_EXAMPLE_FILENAME = "knowledge.example.json"
PRIVATE_FILENAME = "my_info_private.json"

#: Environment variable overriding the per-user profile directory
#: (default ``~/.peter/profile``). Tests point it at a temp dir.
PROFILE_ENV_VAR = "PETER_PROFILE_DIR"


def profile_dir() -> str:
    """Per-user local profile directory (outside the repo)."""
    override = os.environ.get(PROFILE_ENV_VAR)
    if override:
        return os.path.expanduser(override)
    return os.path.join(os.path.expanduser("~"), ".peter", "profile")


def candidate_paths(
    project_root: str | None, filename: str, example_filename: str | None = None
) -> list[str]:
    """Ordered locations to look for ``filename`` (first hit wins)."""
    paths = [os.path.join(profile_dir(), filename)]
    if project_root:
        paths.append(os.path.join(project_root, filename))
        if example_filename:
            paths.append(os.path.join(project_root, example_filename))
    return paths


def _load_json(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _load_first(paths: list[str]) -> dict:
    """Load the first candidate that exists and parses to a non-empty dict."""
    for path in paths:
        if os.path.exists(path):
            data = _load_json(path)
            if data:
                return data
    return {}


def load_knowledge(project_root: str) -> dict:
    """Load the profile facts ({} if no profile, local file or example)."""
    return _load_first(
        candidate_paths(project_root, KNOWLEDGE_FILENAME, KNOWLEDGE_EXAMPLE_FILENAME)
    )


def load_private_info(project_root: str) -> dict:
    """Load the local-only private facts ({} if the file is absent)."""
    return _load_first(candidate_paths(project_root, PRIVATE_FILENAME))


def short_bio(knowledge: dict) -> str:
    """One line about Alex, built only from loaded facts ('' if unknown)."""
    if not knowledge.get("name") or not knowledge.get("college"):
        return ""
    name = knowledge.get("name", "Alex")
    course = knowledge.get("course", "")
    semester = knowledge.get("semester", "")
    college = knowledge.get("college", "")
    hometown = knowledge.get("hometown", "")
    return (
        f"{name} is a {course} student ({semester}) at {college}, "
        f"from {hometown}."
    )


def _full_bio(knowledge: dict) -> str:
    bio = short_bio(knowledge)
    goal = knowledge.get("career_goal", "")
    if goal:
        goal_text = goal[0].lower() + goal[1:] if goal[0].isupper() else goal
        bio += f" His goal is to {goal_text}."
    return bio


def answer_about_user(query: str, knowledge: dict, private: dict | None = None) -> str | None:
    """Answer a question about Alex from loaded facts, or None if unknown.

    Returns None when the question matches no known topic — the caller must
    say it does not know, never invent an answer.
    """
    q = query.lower()
    private = private or {}
    name = knowledge.get("name", "Alex")

    if any(k in q for k in ("who is alex", "tell me about alex", "alex kaun", "about alex")):
        bio = _full_bio(knowledge)
        return bio if bio else None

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
        return (
            f"Your Telegram AI bot is {knowledge.get('telegram_bot', '')}. "
            "You also built a WhatsApp Business bot and me, Peter."
        )

    if any(k in q for k in ("kahan se", "hometown", "example town", "bihar")):
        return f"You are from {knowledge.get('hometown', '')}."

    if any(k in q for k in ("mera interest", "my interests", "kis cheez me interest")):
        interests = knowledge.get("interests", [])
        return f"You are interested in {', '.join(interests)}."

    if any(k in q for k in ("training", "training program")):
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
