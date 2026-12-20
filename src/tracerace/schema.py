"""Tool schemas and strict parsing of model output.

Parsing removes surrounding whitespace and one Markdown code fence. Nothing else
is repaired: anything that is not exactly the requested JSON shape raises
`OutputError` with a kind that gets recorded in the trace.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

# tool -> required string arguments
TOOLS: dict[str, tuple[str, ...]] = {
    "move": ("to",),
    "pick_up": ("item",),
    "deliver": ("item",),
    "inspect_location": ("location",),
    "inspect_inventory": ("item",),
    "finish": (),
}
MAX_PLAN_ACTIONS = 24
MAX_SUMMARY_CHARS = 240


class OutputError(ValueError):
    def __init__(self, kind: str, detail: str):
        super().__init__(detail)
        self.kind = kind  # "malformed_json" | "invalid_schema"


@dataclass(frozen=True)
class Action:
    tool: str
    args: dict[str, str]
    summary: str = ""


@dataclass(frozen=True)
class Plan:
    actions: list[Action]
    summary: str = ""


def _load(text: str) -> dict[str, Any]:
    body = text.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*\n(.*?)\n?```", body, re.DOTALL)
    if fenced:
        body = fenced.group(1)
    try:
        obj = json.loads(body)
    except json.JSONDecodeError as e:
        raise OutputError("malformed_json", f"Output is not valid JSON ({e.msg} at char {e.pos}).") from None
    if not isinstance(obj, dict):
        raise OutputError("invalid_schema", "Output must be a JSON object.")
    return obj


def validate_call(tool: Any, args: Any) -> None:
    if not isinstance(tool, str) or tool not in TOOLS:
        raise OutputError("invalid_schema", f"Unknown tool {tool!r}. Valid tools: {', '.join(TOOLS)}.")
    want = TOOLS[tool]
    if not isinstance(args, dict) or set(args) != set(want):
        raise OutputError("invalid_schema", f"{tool} requires exactly these args: {list(want)}.")
    if not all(isinstance(v, str) and v for v in args.values()):
        raise OutputError("invalid_schema", f"{tool} args must be non-empty strings.")


def _summary(obj: dict[str, Any]) -> str:
    s = obj.get("summary", "")
    if not isinstance(s, str):
        raise OutputError("invalid_schema", "summary must be a string.")
    return s[:MAX_SUMMARY_CHARS]


def _action(obj: Any, allowed: set[str]) -> Action:
    if not isinstance(obj, dict):
        raise OutputError("invalid_schema", "Each action must be a JSON object.")
    if extra := set(obj) - allowed:
        raise OutputError("invalid_schema", f"Unexpected keys: {sorted(extra)}.")
    args = obj.get("args", {})
    validate_call(obj.get("tool"), args)
    return Action(obj["tool"], dict(args), _summary(obj))


def parse_action(text: str) -> Action:
    return _action(_load(text), {"summary", "tool", "args"})


def parse_plan(text: str) -> Plan:
    obj = _load(text)
    if extra := set(obj) - {"summary", "actions"}:
        raise OutputError("invalid_schema", f"Unexpected keys: {sorted(extra)}.")
    raw = obj.get("actions")
    if not isinstance(raw, list) or not raw:
        raise OutputError("invalid_schema", "actions must be a non-empty list.")
    if len(raw) > MAX_PLAN_ACTIONS:
        raise OutputError("invalid_schema", f"A plan may contain at most {MAX_PLAN_ACTIONS} actions.")
    return Plan([_action(a, {"tool", "args"}) for a in raw], _summary(obj))
