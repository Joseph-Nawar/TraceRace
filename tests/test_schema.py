import json

import pytest

from tracerace.schema import MAX_PLAN_ACTIONS, OutputError, parse_action, parse_plan


def test_valid_action_and_fence():
    raw = '{"summary": "go", "tool": "move", "args": {"to": "hub"}}'
    assert parse_action(raw) == parse_action(f"```json\n{raw}\n```")
    assert parse_action('{"tool": "finish"}').args == {}


@pytest.mark.parametrize("raw,kind", [
    ("move to hub", "malformed_json"),
    ('{"tool": "move", "args": {"to": "hub"}', "malformed_json"),
    ('Sure! {"tool": "finish", "args": {}}', "malformed_json"),
    ("[]", "invalid_schema"),
    ('{"tool": "fly", "args": {}}', "invalid_schema"),
    ('{"tool": ["move"], "args": {}}', "invalid_schema"),
    ('{"tool": "move", "args": {}}', "invalid_schema"),
    ('{"tool": "move", "args": {"to": "hub", "fast": "yes"}}', "invalid_schema"),
    ('{"tool": "move", "args": {"to": 3}}', "invalid_schema"),
    ('{"tool": "finish", "args": {}, "extra": 1}', "invalid_schema"),
])
def test_bad_actions_are_classified_not_repaired(raw, kind):
    with pytest.raises(OutputError) as e:
        parse_action(raw)
    assert e.value.kind == kind


def test_plan_bounds():
    step = {"tool": "move", "args": {"to": "hub"}}
    assert len(parse_plan(json.dumps({"actions": [step] * MAX_PLAN_ACTIONS})).actions) == MAX_PLAN_ACTIONS
    for bad in ([], [step] * (MAX_PLAN_ACTIONS + 1), [{"tool": "fly"}], "x"):
        with pytest.raises(OutputError):
            parse_plan(json.dumps({"actions": bad}))
