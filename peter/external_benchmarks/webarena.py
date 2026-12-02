"""WebArena adapter (PETER 5.0 Section 11, item 11.2).

Maps the official WebArena harness to Peter's browser automation
(:mod:`peter.computer.browser`) and back. Pure interface/mapping
code: it parses WebArena task configs, translates WebArena's
id-based browser actions into calls on a ``BrowserDriver``, and
re-implements the ``string_match`` reference checks locally so the
mapping can be unit-tested without the harness.

It does NOT run WebArena. A real run needs the self-hosted sites
(Docker), the harness checkout, and auto-login cookies — see
``docs/external-benchmarks/webarena-setup.md``. The local
``string_match`` re-implementation is for tests only; an official
score comes only from the harness's own evaluators.

Task schema verified against the harness repo's
``config_files/test.raw.json`` at commit
``dce04686a56253aefba7b18a4fa0937cf1dc987b`` (checked 2026-12-02):
a task is ``{"sites": [...], "task_id": int, "require_login": bool,
"storage_state": str | None, "start_url": "__SHOPPING_ADMIN__" |
..., "intent": str, "intent_template": str,
"instantiation_dict": {...}, "require_reset": bool,
"eval": {"eval_types": ["string_match"], "reference_answers":
{"exact_match": str} | {"must_include": [...]} |
{"fuzzy_match": [...]}, "reference_url": str, "program_html": [],
...}}``. Per-task config files produced by
``scripts/generate_test_data.py`` use ``"id"`` for ``"task_id"`` and
an ``"evaluators"`` list; both spellings are accepted.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from ..computer.browser import BrowserDriver, validate_url

#: Official harness (ICLR 2024). Apache-2.0.
WEBARENA_REPO = "https://github.com/web-arena-x/webarena"
WEBARENA_COMMIT = "dce04686a56253aefba7b18a4fa0937cf1dc987b"
WEBARENA_VERSION = "v0.2.0"
WEBARENA_LICENSE = "Apache-2.0"
WEBARENA_TASK_COUNT = 812
WEBARENA_PAPER = "https://arxiv.org/abs/2307.13854"

#: ``start_url`` placeholders in task configs -> the environment
#: variable the harness README tells the operator to export.
SITE_PLACEHOLDERS = {
    "__SHOPPING__": "SHOPPING",
    "__SHOPPING_ADMIN__": "SHOPPING_ADMIN",
    "__REDDIT__": "REDDIT",
    "__GITLAB__": "GITLAB",
    "__MAP__": "MAP",
    "__WIKIPEDIA__": "WIKIPEDIA",
    "__HOMEPAGE__": "HOMEPAGE",
}

#: Eval types seen in the shipped task set (``eval.eval_types``).
KNOWN_EVAL_TYPES = ("string_match", "url_match", "program_html")

#: Reference-answer keys inside ``eval.reference_answers``.
KNOWN_REFERENCE_KEYS = ("exact_match", "must_include", "fuzzy_match")


class WebArenaError(ValueError):
    """Bad task config, unresolvable URL, or unsupported action."""


class UnsupportedActionError(WebArenaError):
    """A WebArena action Peter's BrowserDriver cannot express.

    Raised (never silently mapped) so a run cannot pretend an
    action happened: ``scroll``/``hover``/``press`` and tab
    management have no counterpart in
    :class:`peter.computer.browser.BrowserDriver`.
    """


@dataclass(frozen=True)
class WebArenaTask:
    """One parsed WebArena task (raw dict kept for audit)."""

    task_id: int
    intent: str
    start_url: str
    sites: tuple[str, ...] = ()
    require_login: bool = False
    require_reset: bool = False
    storage_state: str | None = None
    intent_template: str = ""
    instantiation_dict: dict = field(default_factory=dict)
    eval_types: tuple[str, ...] = ()
    reference_answers: dict = field(default_factory=dict)
    reference_url: str = ""
    program_html: list = field(default_factory=list)
    raw: dict = field(default_factory=dict, repr=False)


def parse_task(data: dict) -> WebArenaTask:
    """Parse one WebArena task dict (raw or generated config).

    Raises :class:`WebArenaError` when the task id, the intent, or
    the start URL is missing or the wrong type. Unknown fields are
    kept verbatim in ``raw``; unknown eval types are kept, not
    rejected, so a newer harness revision fails loudly at scoring
    time instead of silently here.
    """
    if not isinstance(data, dict):
        raise WebArenaError(f"a WebArena task must be a dict, got {type(data).__name__}")
    task_id = data.get("task_id", data.get("id"))
    if isinstance(task_id, bool) or not isinstance(task_id, int):
        raise WebArenaError(f"task is missing an integer task_id/id: {data!r:.120}")
    intent = data.get("intent", data.get("instruction", ""))
    if not isinstance(intent, str) or not intent.strip():
        raise WebArenaError(f"task {task_id} is missing a non-empty intent")
    start_url = data.get("start_url", data.get("url", ""))
    if not isinstance(start_url, str) or not start_url.strip():
        raise WebArenaError(f"task {task_id} is missing a start_url")
    eval_block = data.get("eval", {})
    if not isinstance(eval_block, dict):
        raise WebArenaError(f"task {task_id}: 'eval' must be a dict")
    evaluators = data.get("evaluators", [])
    eval_types = list(eval_block.get("eval_types", []))
    if evaluators and not eval_types:
        eval_types = [
            str(item.get("func", item.get("type", "")))
            for item in evaluators
            if isinstance(item, dict)
        ]
    reference_answers = eval_block.get("reference_answers", {})
    if not isinstance(reference_answers, dict):
        raise WebArenaError(f"task {task_id}: 'eval.reference_answers' must be a dict")
    sites = data.get("sites", [])
    return WebArenaTask(
        task_id=task_id,
        intent=intent.strip(),
        start_url=start_url.strip(),
        sites=tuple(str(site) for site in sites if isinstance(site, str)),
        require_login=bool(data.get("require_login", False)),
        require_reset=bool(data.get("require_reset", False)),
        storage_state=data.get("storage_state"),
        intent_template=str(data.get("intent_template", "")),
        instantiation_dict=dict(data.get("instantiation_dict", {}) or {}),
        eval_types=tuple(str(item) for item in eval_types),
        reference_answers=dict(reference_answers),
        reference_url=str(eval_block.get("reference_url", "") or ""),
        program_html=list(eval_block.get("program_html", []) or []),
        raw=dict(data),
    )


def resolve_start_url(task: WebArenaTask, env: dict | None = None) -> str:
    """Resolve a task's ``start_url`` placeholder to a real URL.

    Placeholders (``__SHOPPING_ADMIN__`` etc.) come from the
    environment variables the harness README exports; a literal URL
    passes through unchanged. Raises :class:`WebArenaError` when a
    placeholder has no value, and :class:`ValueError` (from
    :func:`peter.computer.browser.validate_url`) when the result is
    not an http(s) URL with a host.
    """
    source = env if env is not None else dict(os.environ)
    url = task.start_url
    placeholder = SITE_PLACEHOLDERS.get(url)
    if placeholder is not None:
        value = str(source.get(placeholder, "")).strip()
        if not value:
            raise WebArenaError(
                f"task {task.task_id}: start_url placeholder {url!r} needs "
                f"environment variable {placeholder} (see "
                "docs/external-benchmarks/webarena-setup.md)"
            )
        url = value
    return validate_url(url)


#: WebArena id-based actions, as used by ``browser_env``. Only
#: ``click``, ``type``, ``goto`` and ``stop`` have a Peter
#: ``BrowserDriver`` counterpart; the rest raise/report
#: unsupported (see :func:`map_action_to_driver`).
_UNSUPPORTED_ACTIONS = (
    "scroll", "hover", "press", "new_tab", "tab_focus", "close_tab",
    "go_back", "go_forward",
)

_ACTION_RE = re.compile(
    r"^(?P<verb>click|type|scroll|hover|press|goto|go_back|go_forward|stop"
    r"|new_tab|tab_focus|close_tab)"
    r"(?:\s+\[(?P<first>[^\]]*)\])?"
    r"(?:\s+\[(?P<second>[^\]]*)\])?\s*$"
)


@dataclass(frozen=True)
class WebArenaAction:
    """One parsed WebArena action string, e.g. ``click [12]``."""

    verb: str
    element_id: int | None = None
    text: str | None = None
    url: str | None = None


def parse_action(action: str) -> WebArenaAction:
    """Parse a WebArena action string into its parts.

    ``click [12]`` / ``type [12] [hello]`` / ``goto [url]`` /
    ``stop [answer]`` are mapped; ``scroll`` / ``hover`` / ``press`` /
    ``go_back`` / ``go_forward`` / tab actions parse but are
    reported unsupported by :func:`map_action_to_driver` — they are
    never silently dropped. Anything else raises
    :class:`WebArenaError`.
    """
    if not isinstance(action, str) or not action.strip():
        raise WebArenaError("a WebArena action must be a non-empty string")
    match = _ACTION_RE.match(action.strip())
    if match is None:
        raise WebArenaError(f"unrecognised WebArena action: {action!r}")
    verb = match.group("verb")
    first = match.group("first")
    second = match.group("second")
    if verb == "click":
        if first is None or not first.strip().isdigit():
            raise WebArenaError(f"click needs a numeric element id: {action!r}")
        return WebArenaAction(verb=verb, element_id=int(first))
    if verb == "type":
        if first is None or not first.strip().isdigit():
            raise WebArenaError(f"type needs a numeric element id: {action!r}")
        if second is None:
            raise WebArenaError(f"type needs text: {action!r}")
        return WebArenaAction(verb=verb, element_id=int(first), text=second)
    if verb == "goto":
        if not first:
            raise WebArenaError(f"goto needs a URL: {action!r}")
        return WebArenaAction(verb=verb, url=first)
    if verb == "stop":
        return WebArenaAction(verb=verb, text=first or "")
    if verb in ("go_back", "go_forward"):
        return WebArenaAction(verb=verb)
    # scroll / hover / press / tab actions: parsed, unsupported.
    return WebArenaAction(verb=verb, element_id=int(first) if first and first.strip().isdigit() else None,
                           text=second)


def map_action_to_driver(
    action: WebArenaAction,
    driver: BrowserDriver,
    resolve_element: object = None,
) -> dict:
    """Execute a parsed WebArena action on a Peter ``BrowserDriver``.

    ``resolve_element`` maps a WebArena accessibility-tree element
    id to a driver selector (``"#search-box"``); it is supplied by
    the runner, which builds it from the live accessibility tree —
    the harness's ids are tree positions, not DOM ids, so no fixed
    mapping can exist here. When it is ``None`` or returns ``None``,
    the result reports the action as unmapped instead of guessing.
    ``stop`` returns the final answer and touches no driver.
    Unsupported verbs return ``{"ok": False, "unsupported": ...}``
    instead of raising, so a trajectory can record the gap.
    """
    if action.verb in _UNSUPPORTED_ACTIONS:
        return {
            "ok": False,
            "unsupported": action.verb,
            "error": (
                f"WebArena action {action.verb!r} has no counterpart in "
                "peter.computer.browser.BrowserDriver "
                "(see docs/external-benchmarks/webarena-setup.md §adapter gaps)"
            ),
        }
    if action.verb == "stop":
        return {"ok": True, "stopped": True, "answer": action.text or ""}
    if action.verb == "goto":
        return driver.open_url(validate_url(action.url or ""))
    # click / type need an element selector from the runner.
    resolver = resolve_element
    selector = None
    if callable(resolver) and action.element_id is not None:
        selector = resolver(action.element_id)
    if not selector:
        return {
            "ok": False,
            "error": (
                f"no selector for accessibility-tree element id "
                f"{action.element_id} (the runner must resolve it from "
                "the live accessibility tree)"
            ),
        }
    if action.verb == "click":
        return driver.click(selector)
    if action.verb == "type":
        return driver.fill(selector, action.text or "")
    return {"ok": False, "error": f"unmapped WebArena verb: {action.verb!r}"}


def evaluate_string_match(answer: str, reference_answers: dict) -> dict:
    """Local re-implementation of WebArena's ``string_match`` checks.

    Applies, in order, the reference keys the shipped task set
    uses: ``exact_match`` (equality after stripping), then
    ``must_include`` (every listed string appears in the answer),
    then ``fuzzy_match`` (any listed candidate appears, case
    insensitive). For tests only — the official per-task score is
    whatever the harness's own ``evaluation_harness`` returns.
    """
    answer = answer or ""
    checks: dict[str, bool] = {}
    if "exact_match" in reference_answers:
        checks["exact_match"] = answer.strip() == str(
            reference_answers["exact_match"]
        ).strip()
    if "must_include" in reference_answers:
        wanted = reference_answers["must_include"]
        wanted = [wanted] if isinstance(wanted, str) else list(wanted or [])
        checks["must_include"] = all(str(item) in answer for item in wanted)
    if "fuzzy_match" in reference_answers:
        candidates = reference_answers["fuzzy_match"]
        candidates = [candidates] if isinstance(candidates, str) else list(candidates or [])
        lowered = answer.lower()
        checks["fuzzy_match"] = any(
            str(item).lower() in lowered for item in candidates
        )
    passed = bool(checks) and all(checks.values())
    return {"passed": passed, "checks": checks}


def summarize_results(results: list[dict]) -> dict:
    """Success rate over per-task ``{"task_id": int, "passed": bool}`` rows.

    Pure arithmetic over caller-supplied rows — it never invents
    rows. Raises :class:`WebArenaError` on an empty list or a row
    without a boolean ``passed``.
    """
    if not results:
        raise WebArenaError("cannot summarize zero WebArena results")
    passed = 0
    for row in results:
        if not isinstance(row, dict) or not isinstance(row.get("passed"), bool):
            raise WebArenaError(f"each result needs a boolean 'passed': {row!r:.120}")
        passed += 1 if row["passed"] else 0
    total = len(results)
    return {
        "benchmark": "webarena",
        "tasks_run": total,
        "passed": passed,
        "failed": total - passed,
        "success_rate": passed / total,
    }
