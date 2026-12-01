"""Tool: knowledge_ask — Personal Knowledge Assistant (Phase 6, 3E.34).

Answers from the user's own notes (the second brain) and always
cites the source note/file. When nothing matches, it says so
instead of guessing from memory.
"""

from __future__ import annotations

import re

from ..proactive.service import ProactiveService
from .registry import Tool, register


def _knowledge_handler(ctx, query):
    service = ProactiveService(
        store=getattr(ctx, "store", None),
        project_root=getattr(ctx, "project_root", None),
        history_path=getattr(ctx, "history_path", None),
    )
    low = (query or "").strip()
    question = re.sub(
        r"(?i)^(?:ask my notes|what do my notes say|answer from my notes|"
        r"knowledge assistant)\s*(?:about|for)?\s*",
        "", low).strip()
    if not question:
        ctx.say("Ask me something about your notes — for example, "
                "'ask my notes about DBMS'.")
        return
    ctx.say(service.ask_knowledge(question))


TOOL = register(
    Tool(
        name="knowledge_ask",
        description="Knowledge assistant: answers from your own notes, always with sources cited",
        keywords=("ask my notes", "what do my notes say",
                  "answer from my notes", "knowledge assistant"),
        examples=("ask my notes about DBMS",),
        permissions=("read",),
        handler=_knowledge_handler,
    )
)

__all__ = ["TOOL"]
