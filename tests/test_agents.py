import ast
import inspect
import itertools

import pytest
from conftest import action, plan, solution_replies

from tracerace import agents
from tracerace.agents import CONTROLLERS
from tracerace.scenarios import ALL, SCORED, reference_solution


def types(events):
    return [e["type"] for e in events]


def test_planner_calls_the_model_once_and_never_replans(play):
    naive = [("move", {"to": s}) for s in ("packing", "hub", "east_aisle", "shelf_b")]
    naive += [("pick_up", {"item": "pkg_amber"}), ("move", {"to": "east_aisle"}), ("move", {"to": "bay_2"}),
              ("deliver", {"item": "pkg_amber"}), ("finish", {})]
    rec, events, _ = play("S4", "planner", [plan(naive)])
    assert rec["model_calls"] == 1 and rec["tool_calls"] == len(naive)
    assert not rec["success"] and rec["false_claim"]
    assert rec["disruptions"][0]["recovered_at"] is None
    assert [(e["tool"], e["args"]) for e in events if e["type"] == "action"] == naive


def test_planner_without_finish_ends_as_plan_exhausted(play):
    rec, *_ = play("S1", "planner", [plan([("move", {"to": "packing"})])])
    assert rec["termination"] == "plan_exhausted" and not rec["claimed_done"]


@pytest.mark.parametrize("sid", [s.id for s in SCORED])
@pytest.mark.parametrize("arch", ["reactor", "verifier"])
def test_adaptive_controllers_can_complete_every_scenario(play, sid, arch):
    rec, events, _ = play(sid, arch, solution_replies(sid))
    assert rec["success"] and rec["termination"] == "finished"
    assert all(d["recovered_at"] for d in rec["disruptions"])
    assert len(rec["disruptions"]) == len(ALL[sid].disruptions)
    assert types(events).count("recovery") == len(rec["disruptions"])


def test_reactor_sees_results_but_gets_no_verification_help(play):
    _, events, adapter = play("S6", "reactor", solution_replies("S6"))
    assert "verification" not in types(events)
    assert "Gripper cycle for pkg_teal executed." in adapter.prompts[-1][-1]["content"]
    assert not any(w in p[-1]["content"] for p in adapter.prompts for w in ("VERIFI", "CHECKLIST"))


def test_verifier_flags_a_silent_slip_and_prompts_for_recovery(play):
    rec, events, adapter = play("S6", "verifier", solution_replies("S6"))
    failed = [e for e in events if e["type"] == "verification" and not e["passed"]]
    assert len(failed) == rec["verification_failures"] == 1
    assert any("VERIFICATION FAILED: pick_up(pkg_teal)" in p[-1]["content"] for p in adapter.prompts)
    assert any(e["type"] == "model_call" and e["purpose"] == "recover" for e in events)


def test_verifier_rejects_a_premature_finish_then_gives_in(play):
    rec, events, _ = play("S1", "verifier", [action("finish")] * 3)
    assert types(events).count("finish_rejected") == 2
    assert rec["false_claim"] and rec["tool_calls"] == 3  # two camera checks + the real finish


def test_verifier_recovery_is_bounded(play):
    moves = (action("move", to=x) for x in ("bay_1", "bay_2", "shelf_a", "shelf_b", "cold_room", "hub"))
    rec, *_ = play("S1", "verifier", list(moves))
    assert rec["termination"] == "recovery_exhausted" and rec["verification_failures"] == 5


@pytest.mark.parametrize("arch", list(CONTROLLERS))
def test_no_controller_prompt_leaks_hidden_disruptions(play, arch):
    replies = [plan(reference_solution(ALL["S5"]))] if arch == "planner" else solution_replies("S5")
    *_, adapter = play("S5", arch, replies)
    assert "shelf_b" not in adapter.prompts[0][-1]["content"]


def test_controllers_use_public_information_only():
    tree = ast.parse(inspect.getsource(agents))
    used = {ast.unparse(n) for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert {u for u in used if u.startswith("ep.scenario.")} <= {
        "ep.scenario.mission", "ep.scenario.goals", "ep.scenario.items"}  # all stated in the mission text
    assert {u.split(".")[1] for u in used if u.startswith("ep.")} <= {"ask", "act", "observation", "log", "n", "scenario"}
    assert not {u.split(".")[-1] for u in used} & {"env", "disruption", "disruptions", "snapshot", "pending"}
    assert "evaluate" not in {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}


@pytest.mark.parametrize("arch", ["reactor", "verifier"])
@pytest.mark.parametrize("limit,reason", [
    ({"tool_calls": 5}, "tool_call_budget"),
    ({"model_calls": 5}, "model_call_budget"),
    ({"output_tokens": 12}, "output_token_budget"),
])
def test_budgets_stop_adaptive_loops(play, arch, limit, reason):
    pace = itertools.cycle([action("move", to="packing"), action("move", to="base")])
    rec, *_ = play("S1", arch, lambda _: next(pace), **limit)
    assert rec["termination"] == reason and not rec["success"]
    assert all(rec[k] <= v for k, v in limit.items())


def test_budget_applies_to_planner_tool_calls(play):
    rec, *_ = play("S1", "planner", [plan(reference_solution(ALL["S1"]))], tool_calls=3)
    assert rec["termination"] == "tool_call_budget" and rec["tool_calls"] == 3


def test_repeating_an_action_in_the_same_state_is_a_stall(play):
    rec, *_ = play("S1", "reactor", lambda _: action("inspect_inventory", item="pkg_red"))
    assert rec["termination"] == "stalled" and rec["tool_calls"] == 3


def test_malformed_output_is_recorded_retried_and_charged(play):
    rec, events, adapter = play("S1", "reactor", ["oops", *solution_replies("S1")])
    assert rec["success"] and rec["format_errors"] == 1
    assert rec["model_calls"] == len(solution_replies("S1")) + 1
    bad = next(e for e in events if e["type"] == "model_call")
    assert bad["output"] == "oops" and bad["error"]["kind"] == "malformed_json"
    assert adapter.prompts[1][-2] == {"role": "assistant", "content": "oops"}


@pytest.mark.parametrize("arch", list(CONTROLLERS))
def test_persistent_garbage_terminates(play, arch):
    rec, *_ = play("S1", arch, lambda _: "nope")
    assert rec["termination"] == "malformed_output" and rec["model_calls"] == 3 and rec["tool_calls"] == 0


def test_ctrl_c_yields_an_incomplete_record(play):
    def boom(_):
        raise KeyboardInterrupt
    rec, events, _ = play("S1", "reactor", boom)
    assert rec["interrupted"] and not rec["complete"] and events[-1]["type"] == "episode_end"
