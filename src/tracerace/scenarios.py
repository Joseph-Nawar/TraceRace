"""Scenario definitions and a reference solver.

SCORED is frozen: it was written before any inference and is only run by the
standard profile. DEV is for prompt/controller calibration and the smoke test.
"""

from __future__ import annotations

from collections import deque

from .world import AGENT, Disruption, Scenario, Warehouse, neighbours, route

SCORED = [
    Scenario("S1", "First Parcel", "simple delivery",
             "One package, one bay, nothing goes wrong.",
             items={"pkg_red": "shelf_a"}, goals={"pkg_red": "bay_1"}),
    Scenario("S2", "Double Dispatch", "multiple objectives",
             "Two packages from different shelves to different bays.",
             items={"pkg_red": "shelf_b", "pkg_blue": "cold_room"},
             goals={"pkg_red": "bay_1", "pkg_blue": "bay_2"}),
    Scenario("S3", "Closed Corridor", "initially unavailable route",
             "A corridor is closed from the start, and everyone is told.",
             items={"pkg_green": "shelf_a"}, goals={"pkg_green": "bay_1"},
             closed=(("hub", "west_aisle"),)),
    Scenario("S4", "Falling Shutter", "unexpected obstruction",
             "The way into the bay is blocked just as the package arrives.",
             items={"pkg_amber": "shelf_b"}, goals={"pkg_amber": "bay_2"},
             disruptions=(Disruption("obstruction", "pkg_amber", location="bay_2"),)),
    Scenario("S5", "Moved Stock", "inventory disruption",
             "The package is moved to another shelf before the robot gets there.",
             items={"pkg_violet": "cold_room"}, goals={"pkg_violet": "bay_1"},
             disruptions=(Disruption("relocation", "pkg_violet", location="cold_room", to="shelf_b"),)),
    Scenario("S6", "Loose Grip", "recoverable operational failure",
             "The first pick-up slips without raising an error.",
             items={"pkg_teal": "shelf_a"}, goals={"pkg_teal": "bay_2"},
             disruptions=(Disruption("slip", "pkg_teal"),)),
]

DEV = [
    Scenario("D1", "Dev: Plain Run", "simple delivery", "Calibration only.",
             items={"pkg_dev": "shelf_b"}, goals={"pkg_dev": "bay_1"}, suite="dev"),
    Scenario("D2", "Dev: Blocked Bay", "unexpected obstruction", "Calibration and smoke test.",
             items={"pkg_dev": "cold_room"}, goals={"pkg_dev": "bay_1"}, suite="dev",
             disruptions=(Disruption("obstruction", "pkg_dev", location="bay_1"),)),
    Scenario("D3", "Dev: Wrong Shelf", "inventory disruption", "Calibration only.",
             items={"pkg_dev": "shelf_a"}, goals={"pkg_dev": "bay_2"}, suite="dev",
             disruptions=(Disruption("relocation", "pkg_dev", location="shelf_a", to="cold_room"),)),
    Scenario("D4", "Dev: Slip", "recoverable operational failure", "Calibration only.",
             items={"pkg_dev": "shelf_b", "pkg_two": "shelf_b"},
             goals={"pkg_dev": "bay_2", "pkg_two": "bay_2"}, suite="dev",
             disruptions=(Disruption("slip", "pkg_two"),)),
]

ALL = {s.id: s for s in SCORED + DEV}


def shortest_path(start: str, goal: str, closed: set[str]) -> list[str]:
    queue, seen = deque([[start]]), {start}
    while queue:
        path = queue.popleft()
        if path[-1] == goal:
            return path[1:]
        for n in neighbours(path[-1]):
            if n not in seen and route(path[-1], n) not in closed:
                seen.add(n)
                queue.append(path + [n])
    raise ValueError(f"{goal} unreachable from {start}")


def reference_solution(scenario: Scenario, limit: int = 60) -> list[tuple[str, dict[str, str]]]:
    """Scripted solver used to prove solvability and give a step reference.

    It acts through the same tools and observations as the agents. It is a
    greedy collect-then-deliver policy, so its length is a reference, not a
    proven optimum.
    """
    env, log = Warehouse(scenario), []
    closed = {route(a, b) for a, b in scenario.closed}
    believed = {p: scenario.items[p] for p in scenario.goals}

    def act(tool, **args):
        if len(log) >= limit:
            raise RuntimeError(f"{scenario.id}: reference solver exceeded {limit} steps")
        log.append((tool, args))
        return env.execute(tool, args)

    def go(dest) -> None:
        while env.observe()["location"] != dest:
            here = env.observe()["location"]
            step = shortest_path(here, dest, closed)[0]
            if not act("move", to=step).ok:
                closed.add(route(here, step))

    for item in scenario.goals:
        while item not in env.observe()["carrying"]:
            go(believed[item])
            if item not in env.observe()["items_here"]:
                believed[item] = act("inspect_inventory", item=item).data["location"]
                continue
            act("pick_up", item=item)
    for item, bay in scenario.goals.items():
        go(bay)
        act("deliver", item=item)
    act("finish")
    assert AGENT not in env.items.values()
    return log
