"""Tests for Peter's personal knowledge base (knowledge.json).

Run:  python -m pytest tests/test_knowledge.py -q
No microphone, speaker or internet is needed.
"""

import json
import os
import re

import pytest

from peter.assistant import Assistant
from peter.config import Config
from peter.knowledge import answer_about_user, load_knowledge, short_bio

PROJECT_ROOT = os.path.join(os.path.dirname(__file__), "..")


def test_knowledge_file_has_real_facts():
    knowledge = load_knowledge(PROJECT_ROOT)
    assert knowledge["name"] == "Alex Sharma"
    assert knowledge["college"] == "Example University"
    assert knowledge["course"] == "BCA"
    assert knowledge["semester"] == "III Sem"
    assert knowledge["youtube_channel"]["name"] == "alex-plays"
    assert knowledge["youtube_channel"]["handle"] == "@alex-plays"
    assert knowledge["telegram_bot"] == "@alex_bot"
    assert knowledge["gemini_ambassador_gid"] == "00000"


def test_knowledge_file_has_no_sensitive_data():
    """knowledge.json is pushed to the repo, so it must never hold the
    phone number, date of birth or email addresses.

    Checked with patterns, not literals, so the sensitive values never
    appear in the repo at all — not even in the tests.
    """
    path = os.path.join(PROJECT_ROOT, "knowledge.json")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    assert not re.search(r"\d{10}", text), "phone number in knowledge.json"
    assert not re.search(
        r"\d{1,2} (January|February|March|April|May|June|July|August|September|October|November|December) \d{4}",
        text,
    ), "date of birth in knowledge.json"
    assert not re.search(
        r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text
    ), "email address in knowledge.json"
    assert "gmail.com" not in text


def test_answer_about_user_returns_real_facts():
    knowledge = load_knowledge(PROJECT_ROOT)
    assert "Alex Sharma" in answer_about_user("mera naam kya hai", knowledge)
    assert "Example University" in answer_about_user(
        "main kahan padhta hoon", knowledge
    )
    assert "alex-plays" in answer_about_user("mera youtube channel kaunsa hai", knowledge)
    assert "successful career in the IT industry" in answer_about_user(
        "mera goal kya hai", knowledge
    )
    assert "@alex_bot" in answer_about_user("mere bots kaunse hain", knowledge)


def test_answer_about_user_never_invents():
    knowledge = load_knowledge(PROJECT_ROOT)
    assert answer_about_user("what is my favourite food", knowledge) is None
    assert answer_about_user("mera favourite colour kya hai", knowledge) is None


def test_short_bio_is_empty_without_facts():
    assert short_bio({}) == ""
    assert short_bio({"name": "Alex Sharma"}) == ""  # college missing
    bio = short_bio(load_knowledge(PROJECT_ROOT))
    assert "Alex Sharma" in bio and "Example University" in bio


def test_private_file_is_gitignored():
    path = os.path.join(PROJECT_ROOT, ".gitignore")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    assert "my_info_private.json" in text
    assert "peter_config.json" in text
    assert "payees.json" in text


def test_assistant_answers_about_user_in_text_mode(capsys):
    assistant = Assistant(Config.load(None), project_root=PROJECT_ROOT, text_mode=True)
    assistant.handle("mera naam kya hai")
    out = capsys.readouterr().out
    assert "Alex Sharma" in out


def test_assistant_introduces_itself(capsys):
    assistant = Assistant(Config.load(None), project_root=PROJECT_ROOT, text_mode=True)
    assistant.handle("who are you")
    out = capsys.readouterr().out
    assert "I am Peter" in out
    assert "Alex" in out


def test_assistant_hindi_time_command(capsys):
    assistant = Assistant(Config.load(None), project_root=PROJECT_ROOT, text_mode=True)
    assistant.handle("samay kya hai")
    out = capsys.readouterr().out
    assert "It is" in out
