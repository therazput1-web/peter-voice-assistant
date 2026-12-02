"""Tool: model_selector — list models / select provider (Phase 7, 3H.61).

"list models" shows downloaded local models and which providers are
available. "select model local" / "select provider gemini" changes
the selection — cloud selection is refused unless the Phase 2
opt-in gate passes (explicit opt-in + the user's own key), and
selecting a local model that is not downloaded is refused too.
"best model" asks the hardware-aware selector (PETER 5.0 Phase 3,
task 3.7) which downloaded local model fits this machine and the
task best, and records the decision for diagnostics — it never
picks a cloud model and never changes the stored selection.
This tool is ``write``: the agent loop confirms before changing
the selection.
"""

from __future__ import annotations

import re

from .. import model_selector as _ms
from .registry import Tool, register


def _handler(ctx, query):
    low = (query or "").strip().lower()
    config = getattr(ctx, "config", None)
    project_root = getattr(ctx, "project_root", None) or "."
    if "list models" in low or "model status" in low or "which models" in low:
        info = _ms.status(config, project_root)
        lines = [f"Selected: {info['selection']['provider']}"
                 + (f" ({info['selection']['model']})"
                    if info['selection']['model'] else " (default model)")]
        if info["local_models"]:
            lines.append("Downloaded local models: " + ", ".join(
                m["name"] for m in info["local_models"]))
        else:
            lines.append("No local model downloaded yet "
                         "(see README for the one-time download).")
        for provider in info["providers"]:
            lines.append(f"Provider {provider['name']}: "
                         + ("available. " if provider["available"]
                            else "not available. ")
                         + provider["note"])
        ctx.say("\n".join(lines))
        return
    if ("best model" in low or "recommend model" in low
            or "which model should" in low):
        # Hardware-aware recommendation (PETER 5.0 Phase 3, task 3.7):
        # best DOWNLOADED local model for this machine. Local-only by
        # construction — never a cloud model — and it does not change
        # the stored selection; the decision is recorded for diagnostics.
        decision = _ms.select_hardware_aware()
        _ms.record_selection_decision(decision)
        if decision["model"] is None:
            ctx.say("No local model downloaded yet "
                    "(see README for the one-time download).")
            return
        lines = [f"Best local model for this machine: {decision['model']}."]
        lines.append(f"Why: {decision['reason']}.")
        if not decision["fits"]:
            lines.append("Warning: it does not fully fit the free RAM "
                         "right now — close other apps or use a smaller "
                         "model if answers are slow.")
        if decision["fallback"]:
            lines.append(f"Fallback if it fails to load: "
                         f"{decision['fallback']}.")
        ctx.say("\n".join(lines))
        return
    select = re.search(r"select (?:model|provider) ([a-z0-9._-]+)", low)
    if select:
        name = select.group(1)
        provider = name if name in ("local", "gemini") else "local"
        model = None if name in ("local", "gemini") else name
        try:
            chosen = _ms.select(provider, model, config=config,
                                project_root=project_root)
        except ValueError as exc:
            ctx.say(str(exc))
            return
        ctx.say(f"Model selection: {chosen['provider']}"
                + (f" ({chosen['model']})" if chosen["model"] else ""))
        return
    ctx.say("Model selector: say 'list models' to see what is available, "
            "'best model' for the hardware-aware recommendation, "
            "or 'select model local' / 'select provider gemini' to change it. "
            "Cloud providers need your explicit opt-in and your own key.")


TOOL = register(
    Tool(
        name="model_selector",
        description="List available AI models, recommend the best local model "
                    "for this hardware, and select the local model or a cloud provider",
        keywords=("list models", "model status", "select model",
                  "select provider", "which models", "best model"),
        examples=("list models", "select model local", "best model"),
        permissions=("read", "write"),
        handler=_handler,
    )
)

__all__ = ["TOOL"]
