"""Tool: model_selector — list models / select provider (Phase 7, 3H.61).

"list models" shows downloaded local models and which providers are
available. "select model local" / "select provider gemini" changes
the selection — cloud selection is refused unless the Phase 2
opt-in gate passes (explicit opt-in + the user's own key), and
selecting a local model that is not downloaded is refused too.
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
            "or 'select model local' / 'select provider gemini' to change it. "
            "Cloud providers need your explicit opt-in and your own key.")


TOOL = register(
    Tool(
        name="model_selector",
        description="List available AI models and select the local model or a cloud provider",
        keywords=("list models", "model status", "select model",
                  "select provider", "which models"),
        examples=("list models", "select model local"),
        permissions=("read", "write"),
        handler=_handler,
    )
)

__all__ = ["TOOL"]
