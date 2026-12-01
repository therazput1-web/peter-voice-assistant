"""Tool: day_plan — Daily AI Planner (Phase 6, 3E.29 + G9).

Builds today's plan from the user's own deadlines and habits in
``peter.db``; calendar events are included only when the user opted
calendar in (the service enforces the gate). "study plan" builds
the study-planning mode (exam deadlines as study blocks).
"""

from __future__ import annotations

from ..proactive.service import ProactiveService
from .registry import Tool, register


def _service(ctx) -> ProactiveService:
    return ProactiveService(
        store=getattr(ctx, "store", None),
        project_root=getattr(ctx, "project_root", None),
        history_path=getattr(ctx, "history_path", None),
    )


def _day_plan_handler(ctx, query):
    service = _service(ctx)
    low = (query or "").strip().lower()
    if "study plan" in low:
        plan = service.build_study_plan()
        from ..proactive.planner import plan_summary

        ctx.say(plan_summary(plan))
        return
    ctx.say(service.plan_text())


TOOL = register(
    Tool(
        name="day_plan",
        description="Daily AI planner: today's plan from deadlines, habits and (opt-in) calendar",
        keywords=("plan my day", "daily plan", "my plan for today",
                  "plan for tomorrow", "study plan"),
        examples=("plan my day", "study plan"),
        permissions=("read",),
        handler=_day_plan_handler,
    )
)

__all__ = ["TOOL"]
