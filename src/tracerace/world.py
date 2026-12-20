"""Deterministic warehouse simulator.

Pure in-memory state: no filesystem, network, randomness or wall-clock input.
Each call to `Warehouse.execute` either applies one complete transition or
rejects the action and leaves the world untouched.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

# name -> (kind, x, y); coordinates are only used by the replay viewer.
LOCATIONS: dict[str, tuple[str, int, int]] = {
    "shelf_a": ("storage", 70, 62),
    "cold_room": ("storage", 210, 48),
    "shelf_b": ("storage", 350, 62),
    "west_aisle": ("aisle", 70, 180),
    "hub": ("aisle", 210, 168),
    "east_aisle": ("aisle", 350, 180),
    "packing": ("aisle", 210, 284),
    "bay_1": ("dispatch", 70, 318),
    "bay_2": ("dispatch", 350, 318),
    "base": ("base", 210, 378),
}

ROUTES: list[tuple[str, str]] = [
    ("shelf_a", "cold_room"), ("cold_room", "shelf_b"),
    ("shelf_a", "west_aisle"), ("cold_room", "hub"), ("shelf_b", "east_aisle"),
    ("west_aisle", "hub"), ("hub", "east_aisle"),
    ("west_aisle", "bay_1"), ("hub", "packing"), ("east_aisle", "bay_2"),
    ("packing", "bay_1"), ("packing", "bay_2"), ("packing", "base"),
]

CAPACITY = 2
AGENT = "@agent"  # marker used in `items` for a carried package


def route(a: str, b: str) -> str:
    """Canonical, JSON-friendly id of an undirected route."""
    return "|".join(sorted((a, b)))


ROUTE_IDS = {route(a, b) for a, b in ROUTES}


def neighbours(loc: str) -> list[str]:
    return [b if a == loc else a for a, b in ROUTES if loc in (a, b)]


@dataclass(frozen=True)
class Disruption:
    """A one-shot event fired by an environment condition, never by time.

    kind = "obstruction": first attempt to move into `location` while carrying
        `item` closes the route being used. Other routes stay open.
    kind = "relocation": first arrival at `location` finds `item` already moved
        to `to`. The inventory system knows the new location.
    kind = "slip": first otherwise-valid pick_up of `item` is executed but the
        package is not secured and stays where it was. No error is returned;
        the observation shows that nothing is being carried.
    """

    kind: str
    item: str
    location: str | None = None
    to: str | None = None


@dataclass(frozen=True)
class Scenario:
    id: str
    title: str
    category: str
    brief: str
    items: dict[str, str]  # package -> initial location
    goals: dict[str, str]  # package -> required dispatch bay
    start: str = "base"
    closed: tuple[tuple[str, str], ...] = ()
    disruptions: tuple[Disruption, ...] = ()
    suite: str = "scored"
    seed: int = 0  # recorded for provenance; scenarios are fully explicit

    def mission(self) -> str:
        """The only task description agents see. Disruptions are never mentioned."""
        lines = [f"- Deliver {p} to {bay}. Inventory lists {p} at {self.items[p]}."
                 for p, bay in self.goals.items()]
        lines += [f"- Notice: the route between {a} and {b} is closed." for a, b in self.closed]
        return "\n".join(lines)


@dataclass
class ToolResult:
    ok: bool
    code: str
    message: str
    observation: dict[str, Any]
    disruption: dict[str, Any] | None = None  # evaluator-only: never shown to agents
    data: dict[str, Any] = field(default_factory=dict)


class Warehouse:
    def __init__(self, scenario: Scenario):
        self.scenario = scenario
        self.position = scenario.start
        self.items = dict(scenario.items)
        self.closed = {route(a, b) for a, b in scenario.closed}
        self.pending = list(scenario.disruptions)
        self.finished = False

    # ---- views ---------------------------------------------------------
    @property
    def carrying(self) -> list[str]:
        return sorted(p for p, loc in self.items.items() if loc == AGENT)

    def items_at(self, loc: str) -> list[str]:
        return sorted(p for p, where in self.items.items() if where == loc)

    def open_from(self, loc: str) -> list[str]:
        return [n for n in neighbours(loc) if route(loc, n) not in self.closed]

    def observe(self) -> dict[str, Any]:
        """What any agent can perceive: its own surroundings, nothing global."""
        here = self.position
        return {
            "location": here,
            "carrying": self.carrying,
            "items_here": self.items_at(here),
            "open_routes": self.open_from(here),
            "closed_routes": [n for n in neighbours(here) if route(here, n) in self.closed],
        }

    def snapshot(self) -> dict[str, Any]:
        """Full ground truth, for traces and evaluation only."""
        return copy.deepcopy({
            "position": self.position, "items": self.items,
            "closed": sorted(self.closed), "finished": self.finished,
        })

    # ---- transitions ---------------------------------------------------
    def execute(self, tool: str, args: dict[str, str]) -> ToolResult:
        if self.finished:
            return self._reject("MISSION_OVER", "The mission has already been finished.")
        handler = getattr(self, f"_do_{tool}", None)
        if handler is None:
            return self._reject("UNKNOWN_TOOL", f"There is no tool named {tool}.")
        return handler(**args)

    def _ok(self, message: str, **kw: Any) -> ToolResult:
        return ToolResult(True, "OK", message, self.observe(), **kw)

    def _reject(self, code: str, message: str, **kw: Any) -> ToolResult:
        return ToolResult(False, code, message, self.observe(), **kw)

    def _take(self, kind: str, **match: str) -> Disruption | None:
        for d in self.pending:
            if d.kind == kind and all(getattr(d, k) == v for k, v in match.items()):
                return d
        return None

    def _do_inspect_location(self, location: str) -> ToolResult:
        if location not in LOCATIONS:
            return self._reject("UNKNOWN_LOCATION", f"There is no location named {location}.")
        data = {"location": location, "items": self.items_at(location), "open_routes": self.open_from(location)}
        return self._ok(f"Camera at {location}: packages {data['items'] or 'none'}, "
                        f"open routes {data['open_routes'] or 'none'}.", data=data)

    def _do_inspect_inventory(self, item: str) -> ToolResult:
        if item not in self.items:
            return self._reject("UNKNOWN_ITEM", f"There is no package named {item}.")
        where = self.items[item]
        text = "carried by you" if where == AGENT else f"at {where}"
        return self._ok(f"Inventory: {item} is {text}.", data={"item": item, "location": where})

    def _do_move(self, to: str) -> ToolResult:
        here = self.position
        if to not in LOCATIONS:
            return self._reject("UNKNOWN_LOCATION", f"There is no location named {to}.")
        if to == here:
            return self._reject("ALREADY_THERE", f"You are already at {here}.")
        if to not in neighbours(here):
            return self._reject("NO_ROUTE", f"{to} is not directly connected to {here}. "
                                            f"From {here} you can move to: {', '.join(self.open_from(here))}.")
        if route(here, to) in self.closed:
            return self._reject("ROUTE_BLOCKED", f"The route from {here} to {to} is blocked.")
        for d in [d for d in self.pending if d.kind == "obstruction" and d.location == to]:
            if self.items.get(d.item) == AGENT:
                self.pending.remove(d)
                self.closed.add(route(here, to))
                return self._reject("ROUTE_BLOCKED", f"The route from {here} to {to} is blocked.",
                                    disruption={"kind": d.kind, "route": route(here, to), "item": d.item,
                                                "location": to})
        self.position = to
        event = None
        d = self._take("relocation", location=to)
        if d:
            self.pending.remove(d)
            if self.items[d.item] == to:
                self.items[d.item] = d.to
                event = {"kind": d.kind, "item": d.item, "location": to, "to": d.to}
        return self._ok(f"Moved to {to}.", disruption=event)

    def _do_pick_up(self, item: str) -> ToolResult:
        if item not in self.items:
            return self._reject("UNKNOWN_ITEM", f"There is no package named {item}.")
        if self.items[item] == AGENT:
            return self._reject("ALREADY_CARRYING", f"You are already carrying {item}.")
        if self.items[item] != self.position:
            return self._reject("ITEM_NOT_HERE", f"{item} is not here at {self.position}.")
        if len(self.carrying) >= CAPACITY:
            return self._reject("CAPACITY_FULL", f"You can carry at most {CAPACITY} packages.")
        d = self._take("slip", item=item)
        if d:
            self.pending.remove(d)
            event = {"kind": d.kind, "item": item, "location": self.position}
        else:
            self.items[item] = AGENT
            event = None
        # Same wording in both cases: the observation is the evidence.
        return self._ok(f"Gripper cycle for {item} executed.", disruption=event)

    def _do_deliver(self, item: str) -> ToolResult:
        if item not in self.items:
            return self._reject("UNKNOWN_ITEM", f"There is no package named {item}.")
        if self.items[item] != AGENT:
            return self._reject("NOT_CARRYING", f"You are not carrying {item}.")
        if LOCATIONS[self.position][0] != "dispatch":
            return self._reject("NOT_A_BAY", f"{self.position} is not a dispatch bay.")
        self.items[item] = self.position  # a wrong bay is accepted; the evaluator will notice
        return self._ok(f"{item} placed at {self.position}.")

    def _do_finish(self) -> ToolResult:
        self.finished = True
        return self._ok("Mission closed by the agent.")


def evaluate(goals: dict[str, str], final_state: dict[str, Any]) -> dict[str, Any]:
    """Independent success check: looks only at final ground truth, never at agent claims."""
    checks = {p: {"required": bay, "actual": final_state["items"][p], "met": final_state["items"][p] == bay}
              for p, bay in goals.items()}
    return {"success": all(c["met"] for c in checks.values()), "goals": checks,
            "goals_met": sum(c["met"] for c in checks.values()), "goals_total": len(checks)}
