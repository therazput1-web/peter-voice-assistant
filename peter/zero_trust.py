"""Zero-trust tool execution (PETER 5.0, 10.21).

No tool call is trusted implicitly: every call is checked against
an explicit permission before it runs.

- **Allow-list per context** — a :class:`ZeroTrustGate` carries the
  tools its context may call. Default-deny: a tool that is not on
  the list is refused, even when it is a perfectly ordinary tool.
  A different context gets a different gate (a workflow, a custom
  agent, a proactive nudge each have their own allow-list).
- **Confirmation gate** — a ``write`` / ``execute`` / ``sensitive``
  tool additionally needs ``confirmed=True``. This gate NEVER
  weakens the loop's own confirmation / PIN gates: it runs after
  them, as defence in depth, and a refusal here is independent of
  them.
- **Argument validation** — the call's arguments must be a JSON
  object of JSON scalars (nested at most 3 deep), within a size
  cap, with string keys and no dunder keys. Structured data that
  does not fit that shape is refused, not coerced.
- **Refusals are logged** — every refusal is recorded (tool, reason,
  context, arg keys — never arg VALUES, which may be sensitive) on
  the gate's ``refusals`` list and on the ``peter.zero_trust``
  logger, so a denied call leaves an audit trail.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass

log = logging.getLogger("peter.zero_trust")

#: Permission tokens that need an explicit confirmation to execute.
CONFIRMATION_REQUIRED = frozenset({"write", "execute", "sensitive"})

#: Largest single string argument value (chars).
DEFAULT_MAX_ARG_CHARS = 10000
#: Largest whole arguments object, as JSON (bytes).
DEFAULT_MAX_ARGS_BYTES = 65536
#: Deepest allowed nesting for argument values.
MAX_ARG_DEPTH = 3


@dataclass(frozen=True)
class ZeroTrustPolicy:
    """The explicit permission for one context.

    ``allowed_tools`` is the allow-list: only these tools may be
    called in this context. Empty means nothing is allowed
    (default-deny). ``require_confirmation_for`` names the
    permission tokens that need ``confirmed=True``.
    """

    allowed_tools: frozenset = frozenset()
    require_confirmation_for: frozenset = CONFIRMATION_REQUIRED
    max_arg_chars: int = DEFAULT_MAX_ARG_CHARS
    max_args_bytes: int = DEFAULT_MAX_ARGS_BYTES

    def __post_init__(self) -> None:
        if self.max_arg_chars < 1:
            raise ValueError("max_arg_chars must be >= 1")
        if self.max_args_bytes < 1:
            raise ValueError("max_args_bytes must be >= 1")


def _validate_args(args, policy: ZeroTrustPolicy) -> tuple[bool, str]:
    """(True, "") when ``args`` fits the allowed shape, else (False, reason)."""
    if not isinstance(args, dict):
        return False, "arguments must be a JSON object"
    try:
        encoded = json.dumps(args)
    except (TypeError, ValueError):
        return False, "arguments are not JSON-serialisable"
    if len(encoded.encode("utf-8")) > policy.max_args_bytes:
        return False, (
            f"arguments exceed {policy.max_args_bytes} bytes as JSON"
        )

    def _walk(value, depth: int) -> tuple[bool, str]:
        if depth > MAX_ARG_DEPTH:
            return False, f"arguments nested deeper than {MAX_ARG_DEPTH}"
        if isinstance(value, dict):
            for key, item in value.items():
                if not isinstance(key, str):
                    return False, "argument keys must be strings"
                if key.startswith("__"):
                    return False, f"argument key {key!r} is not allowed"
                ok, reason = _walk(item, depth + 1)
                if not ok:
                    return False, reason
            return True, ""
        if isinstance(value, list):
            for item in value:
                ok, reason = _walk(item, depth + 1)
                if not ok:
                    return False, reason
            return True, ""
        if isinstance(value, str):
            if len(value) > policy.max_arg_chars:
                return False, (
                    f"argument string exceeds {policy.max_arg_chars} chars"
                )
            return True, ""
        if isinstance(value, (int, float, bool)) or value is None:
            return True, ""
        return False, (
            f"argument value of type {type(value).__name__} is not allowed"
        )

    return _walk(args, 0)


class ZeroTrustGate:
    """Enforce a :class:`ZeroTrustPolicy` on tool calls."""

    def __init__(self, policy: ZeroTrustPolicy | None = None):
        self.policy = policy if policy is not None else ZeroTrustPolicy()
        #: Refusal records, in order: {"tool", "reason", "context",
        #: "arg_keys", "at"}. Arg VALUES are never recorded.
        self.refusals: list[dict] = []

    def check(self, tool, args=None, *, confirmed: bool = False,
              context: str = "") -> tuple[bool, str]:
        """(True, "") when ``tool`` may be called here, else (False, reason).

        ``tool`` is a :class:`peter.tools.registry.Tool` or a tool
        name (resolved against the registry). ``args`` are the call's
        arguments (default ``{}``). ``confirmed`` says whether the
        user already confirmed this call. Every refusal is recorded
        and logged.
        """
        name = getattr(tool, "name", None) or str(tool)
        permissions = getattr(tool, "permissions", None)
        if permissions is None:
            from .tools.registry import get_tool

            resolved = get_tool(name)
            if resolved is None:
                return self._refuse(
                    name, f"unknown tool {name!r}", context, args)
            tool = resolved
            permissions = tool.permissions
        if name not in self.policy.allowed_tools:
            return self._refuse(
                name, f"tool {name!r} is not permitted in this context",
                context, args)
        needed = set(permissions) & set(self.policy.require_confirmation_for)
        if needed and not confirmed:
            return self._refuse(
                name,
                f"tool {name!r} needs confirmation "
                f"(permissions: {', '.join(sorted(needed))})",
                context, args)
        ok, reason = _validate_args(
            args if args is not None else {}, self.policy)
        if not ok:
            return self._refuse(name, reason, context, args)
        return True, ""

    def _refuse(self, tool_name: str, reason: str, context: str,
                args) -> tuple[bool, str]:
        """Record + log a refusal; returns (False, reason)."""
        arg_keys = [str(k) for k in sorted(args, key=str)] \
            if isinstance(args, dict) else []
        record = {
            "tool": tool_name,
            "reason": reason,
            "context": context,
            "arg_keys": arg_keys,
            "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        self.refusals.append(record)
        log.warning("zero-trust refusal: tool=%s context=%s reason=%s "
                    "arg_keys=%s", tool_name, context or "-",
                    reason, ",".join(arg_keys) or "-")
        return False, reason
