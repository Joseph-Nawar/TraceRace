import pytest

from tracerace.scenarios import ALL, DEV, SCORED, reference_solution
from tracerace.world import AGENT, CAPACITY, LOCATIONS, ROUTES, Scenario, Warehouse, evaluate, neighbours


def walk(env, *steps):
    return [env.execute("move", {"to": s}) for s in steps]


def test_move_pick_deliver_transitions():
    env = Warehouse(ALL["S1"])
    assert all(r.ok for r in walk(env, "packing", "hub", "west_aisle", "shelf_a"))
    assert env.execute("pick_up", {"item": "pkg_red"}).observation["carrying"] == ["pkg_red"]
    walk(env, "west_aisle", "bay_1")
    r = env.execute("deliver", {"item": "pkg_red"})
    assert r.ok and r.observation["items_here"] == ["pkg_red"] and not r.observation["carrying"]
    assert evaluate(ALL["S1"].goals, env.snapshot())["success"]


@pytest.mark.parametrize("tool,args,code", [
    ("move", {"to": "bay_1"}, "NO_ROUTE"),
    ("move", {"to": "base"}, "ALREADY_THERE"),
    ("move", {"to": "narnia"}, "UNKNOWN_LOCATION"),
    ("pick_up", {"item": "pkg_red"}, "ITEM_NOT_HERE"),
    ("pick_up", {"item": "ghost"}, "UNKNOWN_ITEM"),
    ("deliver", {"item": "pkg_red"}, "NOT_CARRYING"),
    ("inspect_location", {"location": "narnia"}, "UNKNOWN_LOCATION"),
    ("inspect_inventory", {"item": "ghost"}, "UNKNOWN_ITEM"),
    ("teleport", {}, "UNKNOWN_TOOL"),
])
def test_invalid_actions_are_rejected_without_changing_state(tool, args, code):
    env = Warehouse(ALL["S1"])
    before = env.snapshot()
    r = env.execute(tool, args)
    assert (r.ok, r.code) == (False, code)
    assert env.snapshot() == before


def test_deliver_outside_a_bay_and_after_finish_is_rejected():
    env = Warehouse(ALL["S1"])
    env.items["pkg_red"] = AGENT
    assert env.execute("deliver", {"item": "pkg_red"}).code == "NOT_A_BAY"
    env.execute("finish", {})
    assert env.execute("move", {"to": "packing"}).code == "MISSION_OVER"


def test_capacity_is_enforced():
    items = {f"p{i}": "base" for i in range(CAPACITY + 1)}
    env = Warehouse(Scenario("T", "t", "t", "t", items=items, goals={"p0": "bay_1"}))
    results = [env.execute("pick_up", {"item": p}) for p in items]
    assert [r.ok for r in results] == [True] * CAPACITY + [False]
    assert results[-1].code == "CAPACITY_FULL"


def test_wrong_bay_is_accepted_by_the_world_but_fails_evaluation():
    env = Warehouse(ALL["S1"])
    env.items["pkg_red"], env.position = AGENT, "bay_2"
    assert env.execute("deliver", {"item": "pkg_red"}).ok
    verdict = evaluate(ALL["S1"].goals, env.snapshot())
    assert not verdict["success"] and verdict["goals"]["pkg_red"]["actual"] == "bay_2"


def test_evaluator_ignores_the_agents_claim():
    env = Warehouse(ALL["S1"])
    env.execute("finish", {})
    assert env.finished and not evaluate(ALL["S1"].goals, env.snapshot())["success"]


def test_map_is_consistent():
    assert all(a in LOCATIONS and b in LOCATIONS for a, b in ROUTES)
    for loc, (kind, *_) in LOCATIONS.items():
        if kind in ("storage", "dispatch"):
            assert len(neighbours(loc)) >= 2, "one blocked route must never cut off a goal"


@pytest.mark.parametrize("sid", list(ALL))
def test_every_scenario_is_solvable_and_deterministic(sid):
    runs = []
    for _ in range(2):
        env, trail = Warehouse(ALL[sid]), []
        for tool, args in reference_solution(ALL[sid]):
            r = env.execute(tool, args)
            trail.append((r.ok, r.code, r.disruption, env.snapshot()))
        assert evaluate(ALL[sid].goals, env.snapshot())["success"]
        assert not env.pending, "every configured disruption must be met on the reference path"
        runs.append(trail)
    assert runs[0] == runs[1]


def test_suite_shape():
    assert len(SCORED) == 6 and len({s.category for s in SCORED}) == 6
    assert not {s.id for s in SCORED} & {s.id for s in DEV}


def test_obstruction_blocks_whichever_route_is_used_and_leaves_another():
    for approach, other in (("east_aisle", "packing"), ("packing", "east_aisle")):
        env = Warehouse(ALL["S4"])
        env.items["pkg_amber"], env.position = AGENT, approach
        r = env.execute("move", {"to": "bay_2"})
        assert r.code == "ROUTE_BLOCKED" and r.disruption["kind"] == "obstruction"
        again = env.execute("move", {"to": "bay_2"})
        assert again.code == "ROUTE_BLOCKED" and again.disruption is None  # fires once
        env.position = other
        assert env.execute("move", {"to": "bay_2"}).ok


def test_obstruction_needs_the_package():
    env = Warehouse(ALL["S4"])
    assert all(r.ok for r in walk(env, "packing", "bay_2"))
    assert env.pending


def test_relocation_and_slip_show_up_only_in_observations():
    env = Warehouse(ALL["S5"])
    r = walk(env, "packing", "hub", "cold_room")[-1]
    assert r.ok and r.disruption["to"] == "shelf_b" and r.observation["items_here"] == []
    assert "shelf_b" in env.execute("inspect_inventory", {"item": "pkg_violet"}).message

    env = Warehouse(ALL["S6"])
    walk(env, "packing", "hub", "west_aisle", "shelf_a")
    slip, retry = (env.execute("pick_up", {"item": "pkg_teal"}) for _ in range(2))
    assert slip.ok and slip.message == retry.message  # the tool text alone does not reveal it
    assert slip.observation["carrying"] == [] and retry.observation["carrying"] == ["pkg_teal"]


def test_mission_text_never_mentions_disruptions():
    for s in SCORED:
        text = s.mission().lower()
        assert not any(w in text for w in ("slip", "relocat", "obstruct", "disrupt"))
    assert "closed" in ALL["S3"].mission()
