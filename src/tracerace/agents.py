"""The three controller architectures.

All three share one system prompt (map, tools, rules), one model and one budget.
They differ only in what happens around the model call:

  Planner   one call -> full plan -> open-loop execution
  Reactor   loop: observe -> model picks one action -> execute
  Verifier  Reactor loop + controller-side postcondition checks, a checklist
            built from its own observations, and a gate in front of finish()
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from .episode import Episode, Stop
from .schema import MAX_PLAN_ACTIONS, parse_action, parse_plan
from .world import CAPACITY, LOCATIONS, ToolResult, neighbours

PLAN_TOKENS = 900
STEP_TOKENS = 120
MAX_RECOVERIES = 4  # consecutive failed verifications before the Verifier gives up
MAX_FINISH_REJECTIONS = 2

SYSTEM = f"""You control one robot in a small simulated warehouse.

MAP (direct connections, usable in both directions):
{chr(10).join(f"- {loc}: {', '.join(neighbours(loc))}" for loc in LOCATIONS)}
Dispatch bays: {', '.join(k for k, v in LOCATIONS.items() if v[0] == 'dispatch')}.

TOOLS:
- move {{"to": location}}: go to a directly connected location. One move covers one connection.
- pick_up {{"item": package}}: take a package that is at your current location. You can carry {CAPACITY}.
- deliver {{"item": package}}: put down a carried package at your current location, which must be its dispatch bay.
- inspect_location {{"location": location}}: camera view of any location: its packages and open routes.
- inspect_inventory {{"item": package}}: look up where a package currently is.
- finish {{}}: end the mission. Only use it when every package is delivered.

MOVING: one move only reaches a location listed next to your current location in the MAP. To go further, chain moves. Example: from base to hub is two moves, packing then hub.
Typical order: move step by step to the package, pick_up, move step by step to its bay, deliver, finish."""


def describe(obs: dict) -> str:
    def names(xs):
        return ", ".join(xs) or "none"
    text = (f"location: {obs['location']}\ncarrying: {names(obs['carrying'])}\n"
            f"packages here: {names(obs['items_here'])}\nyou can move to: {names(obs['open_routes'])}")
    if obs["closed_routes"]:
        text += f"\nblocked, do not use: {names(obs['closed_routes'])}"
    return text


def call_text(tool: str, args: dict) -> str:
    return f"{tool}({', '.join(args.values())})"


def _mission(ep: Episode) -> str:
    return f"MISSION:\n{ep.scenario.mission()}"


# ---- A: Planner ----------------------------------------------------------
def planner(ep: Episode) -> None:
    prompt = f"""{_mission(ep)}

CURRENT OBSERVATION:
{describe(ep.observation)}

Write the complete ordered list of actions for the whole mission, ending with finish. It will be executed exactly as written. Every move must go to a location listed in the MAP next to the location reached by the previous move, so include each location on the way. At most {MAX_PLAN_ACTIONS} actions.
Reply with only a JSON object in this shape:
{{"summary": "route in at most 12 words", "actions": [{{"tool": "move", "args": {{"to": "..."}}}}, {{"tool": "finish", "args": {{}}}}]}}"""
    plan = ep.ask([{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
                  PLAN_TOKENS, parse_plan, "plan")
    ep.log("plan", summary=plan.summary, actions=[{"tool": a.tool, "args": a.args} for a in plan.actions])
    for a in plan.actions:  # open loop: results are recorded but never acted upon
        ep.act(a.tool, a.args, by="plan")


# ---- shared step prompt for the two adaptive controllers -----------------
def _choose(ep: Episode, history: list[str], extra: str, purpose: str):
    steps = "\n".join(f"{i}. {h}" for i, h in enumerate(history, 1)) or "none yet"
    prompt = f"""{_mission(ep)}

ACTIONS SO FAR:
{steps}

CURRENT OBSERVATION:
{describe(ep.observation)}
{extra}
Choose the single next action. A move must go to one of: {', '.join(ep.observation['open_routes'])}. If the last action failed, do not repeat it; choose a different one.
Reply with only a JSON object in this shape:
{{"summary": "why, in at most 12 words", "tool": "...", "args": {{...}}}}"""
    return ep.ask([{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
                  STEP_TOKENS, parse_action, purpose)


def _history_line(tool: str, args: dict, r: ToolResult) -> str:
    return f"{call_text(tool, args)} -> {'ok' if r.ok else 'ERROR ' + r.code}: {r.message}"


# ---- B: Reactor ----------------------------------------------------------
def reactor(ep: Episode) -> None:
    history: list[str] = []
    while True:
        a = _choose(ep, history, "", "act")
        r = ep.act(a.tool, a.args, summary=a.summary)
        history.append(_history_line(a.tool, a.args, r))


# ---- C: Verifier ---------------------------------------------------------
def postcondition(tool: str, args: dict, obs: dict) -> tuple[str, bool] | None:
    """Expected effect of an action and whether the returned observation shows it."""
    if tool == "move":
        return f"robot is at {args['to']}", obs["location"] == args["to"]
    if tool == "pick_up":
        return f"robot carries {args['item']}", args["item"] in obs["carrying"]
    if tool == "deliver":
        return (f"{args['item']} is at {obs['location']} and no longer carried",
                args["item"] in obs["items_here"] and args["item"] not in obs["carrying"])
    return None  # inspections change nothing


class Checklist:
    """Goal status inferred only from observations this agent has received."""

    def __init__(self, ep: Episode):
        self.goals = ep.scenario.goals  # public: stated in the mission text
        self.status = {p: f"not collected, last known at {ep.scenario.items[p]}" for p in self.goals}
        self.done: set[str] = set()

    def update(self, obs: dict, data: dict) -> None:
        for p, bay in self.goals.items():
            if p in obs["carrying"]:
                self._set(p, "carried, not delivered")
            elif p in obs["items_here"]:
                self._seen(p, obs["location"], bay)
            elif f"at {obs['location']}" in self.status[p] and p not in self.done:
                self._set(p, f"not collected, not found at {obs['location']}")
            if data.get("item") == p and data["location"] in LOCATIONS:
                self._seen(p, data["location"], bay)
            if p in data.get("items", ()):
                self._seen(p, data["location"], bay)

    def _seen(self, p: str, where: str, bay: str) -> None:
        self._set(p, f"DELIVERED at {bay}" if where == bay else f"not delivered, last seen at {where}", where == bay)

    def _set(self, p: str, text: str, done: bool = False) -> None:
        self.status[p] = text
        (self.done.add if done else self.done.discard)(p)

    def text(self) -> str:
        return "\n".join(f"- {p} to {bay}: {self.status[p]}" for p, bay in self.goals.items())


def verifier(ep: Episode) -> None:
    history: list[str] = []
    checks = Checklist(ep)
    alert, failures, rejections = "", 0, 0

    def verify(subject: str, expected: str, passed: bool, observed: str) -> None:
        ep.n["verifications"] += 1
        ep.n["verification_failures"] += not passed
        ep.log("verification", subject=subject, expected=expected, passed=passed, observed=observed)

    while True:
        extra = f"\nVERIFIED CHECKLIST:\n{checks.text()}\n{alert}"
        a = _choose(ep, history, extra, "recover" if alert else "act")

        if a.tool == "finish" and rejections < MAX_FINISH_REJECTIONS:
            # Gate: look at every required bay with the public camera tool first.
            missing = []
            for bay in sorted(set(checks.goals.values())):
                r = ep.act("inspect_location", {"location": bay}, by="controller",
                           summary="check the bay before finishing")
                history.append(_history_line("inspect_location", {"location": bay}, r))
                want = [p for p, b in checks.goals.items() if b == bay]
                lost = [p for p in want if p not in r.data["items"]]
                missing += lost
                checks.update(r.observation, r.data)
                verify("finish", f"{', '.join(want)} at {bay}", not lost,
                       f"{bay} holds {', '.join(r.data['items']) or 'nothing'}")
            if missing:
                rejections += 1
                alert = (f"\nFINISH REJECTED: {', '.join(missing)} not at the required bay. "
                         "Continue the mission.\n")
                ep.log("finish_rejected", missing=missing, count=rejections)
                continue
        r = ep.act(a.tool, a.args, summary=a.summary)
        history.append(_history_line(a.tool, a.args, r))
        checks.update(r.observation, r.data)

        post = postcondition(a.tool, a.args, r.observation)
        if post is None:
            # An inspection neither confirms nor clears a failed postcondition.
            continue
        expected, passed = post
        observed = f"at {r.observation['location']}, carrying {', '.join(r.observation['carrying']) or 'nothing'}"
        verify(call_text(a.tool, a.args), expected, passed, observed if r.ok else f"{r.code}; {observed}")
        if passed:
            alert, failures = "", 0
            continue
        failures += 1
        if failures > MAX_RECOVERIES:
            raise Stop("recovery_exhausted")
        alert = (f"\nVERIFICATION FAILED: {call_text(a.tool, a.args)} should have resulted in "
                 f"\"{expected}\", but observed: {observed}. {r.message if not r.ok else ''} "
                 "Choose a corrective action.\n")


CONTROLLERS = {"planner": planner, "reactor": reactor, "verifier": verifier}


def _sha(name: str) -> str:
    return hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()[:16]


def prompt_fingerprint() -> str:
    """Ties a result set to the exact prompts and control loops that produced it."""
    return _sha("agents.py")


def scenario_fingerprint() -> str:
    """Shows whether the scenario definitions changed between two runs."""
    return _sha("scenarios.py")
