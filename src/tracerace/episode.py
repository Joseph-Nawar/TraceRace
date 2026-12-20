"""One agent attempting one scenario: shared budget, tool access and tracing.

Controllers only ever touch the world through `Episode.ask` (model call) and
`Episode.act` (tool call), so every architecture is metered identically.
"""

from __future__ import annotations

import time
from collections import Counter
from dataclasses import asdict, dataclass
from typing import Any, Callable, TypeVar

from .adapter import Adapter
from .schema import OutputError
from .world import Scenario, ToolResult, Warehouse, evaluate

T = TypeVar("T")


@dataclass(frozen=True)
class Budget:
    tool_calls: int = 30
    model_calls: int = 34
    output_tokens: int = 2000
    episode_seconds: float = 240.0
    format_retries: int = 2  # per decision; retries consume model calls and tokens
    stall_repeats: int = 4  # same action in the same world state this many times = stalled


class Stop(Exception):
    """Ends an episode with a termination reason."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class Episode:
    def __init__(self, scenario: Scenario, architecture: str, adapter: Adapter, budget: Budget,
                 emit: Callable[[dict], None], run_deadline: float | None = None):
        self.scenario, self.architecture = scenario, architecture
        self.adapter, self.budget = adapter, budget
        self.env = Warehouse(scenario)
        self.id = f"{scenario.id}-{architecture}"
        self._emit, self._seq = emit, 0
        self._t0 = time.monotonic()
        self._run_deadline = run_deadline
        self._deadline = self._t0 + budget.episode_seconds
        if run_deadline is not None:
            self._deadline = min(self._deadline, run_deadline)
        self.n = Counter()
        self.disruptions: list[dict[str, Any]] = []
        self._seen: Counter = Counter()
        self.observation = self.env.observe()

    # ---- trace ---------------------------------------------------------
    def log(self, type_: str, **data: Any) -> None:
        self._emit({"episode": self.id, "seq": self._seq, "t": round(time.monotonic() - self._t0, 4),
                    "type": type_, **data})
        self._seq += 1

    def _check_time(self) -> None:
        now = time.monotonic()
        if self._run_deadline is not None and now > self._run_deadline:
            raise Stop("run_budget")  # incomplete: excluded from aggregates
        if now > self._deadline:
            raise Stop("episode_timeout")

    # ---- model ---------------------------------------------------------
    def ask(self, messages: list[dict], max_tokens: int, parse: Callable[[str], T], purpose: str) -> T:
        """One decision. Malformed output is recorded and retried a bounded number of times."""
        messages = list(messages)
        for attempt in range(self.budget.format_retries + 1):
            self._check_time()
            if self.n["model_calls"] >= self.budget.model_calls:
                raise Stop("model_call_budget")
            left = self.budget.output_tokens - self.n["output_tokens"]
            if left <= 0:
                raise Stop("output_token_budget")
            g = self.adapter.generate(messages, min(max_tokens, left), self._deadline)
            self.n["model_calls"] += 1
            self.n["input_tokens"] += g.input_tokens
            self.n["output_tokens"] += g.output_tokens
            self.n["model_ms"] += round(g.duration_s * 1000)
            error, result = None, None
            try:
                result = parse(g.text)
            except OutputError as e:
                error = {"kind": e.kind, "detail": str(e)}
                self.n["format_errors"] += 1
            self.log("model_call", purpose=purpose, attempt=attempt, input_tokens=g.input_tokens,
                     output_tokens=g.output_tokens, duration_s=round(g.duration_s, 4),
                     ttft_s=round(g.ttft_s, 4), finish_reason=g.finish_reason, output=g.text, error=error)
            if g.finish_reason == "cancelled":
                self._check_time()
                raise Stop("cancelled")
            if error is None:
                return result  # type: ignore[return-value]
            messages += [{"role": "assistant", "content": g.text},
                         {"role": "user", "content": f"{error['detail']} Reply again with only the JSON object."}]
        raise Stop("malformed_output")

    # ---- tools ---------------------------------------------------------
    def act(self, tool: str, args: dict[str, str], by: str = "model", summary: str = "") -> ToolResult:
        self._check_time()
        if self.n["tool_calls"] >= self.budget.tool_calls:
            raise Stop("tool_call_budget")
        key = (repr(self.env.snapshot()), tool, tuple(sorted(args.items())))
        self._seen[key] += 1
        if self._seen[key] >= self.budget.stall_repeats:
            raise Stop("stalled")
        result = self.env.execute(tool, args)
        self.n["tool_calls"] += 1
        self.observation = result.observation
        if not result.ok and result.disruption is None:
            self.n["invalid_actions"] += 1  # the agent's own mistake, not a fresh disruption
        self.log("action", index=self.n["tool_calls"], tool=tool, args=args, by=by, summary=summary,
                 ok=result.ok, code=result.code, message=result.message, observation=result.observation,
                 state=self.env.snapshot())
        self._track_disruptions(result)
        if self.env.finished:
            raise Stop("finished")
        return result

    def _track_disruptions(self, result: ToolResult) -> None:
        """Evaluator-side bookkeeping; nothing here is visible to controllers."""
        for d in self.disruptions:
            if d["recovered_at"] is None and self._recovered(d):
                d["recovered_at"] = self.n["tool_calls"]
                self.log("recovery", disruption=d["kind"], item=d["item"],
                         actions=d["recovered_at"] - d["at"])
        if result.disruption:
            self.disruptions.append({**result.disruption, "at": self.n["tool_calls"], "recovered_at": None})
            self.log("disruption", **result.disruption)

    def _recovered(self, d: dict[str, Any]) -> bool:
        if d["kind"] == "obstruction":  # reached the place it was kept out of, still with the package
            return self.env.position == d["location"] and d["item"] in self.env.carrying
        return d["item"] in self.env.carrying  # relocation / slip: actually holds the package

    # ---- lifecycle -----------------------------------------------------
    def run(self, controller: Callable[["Episode"], None], meta: dict[str, Any]) -> dict[str, Any]:
        s = self.scenario
        self.log("episode_start", architecture=self.architecture, scenario=s.id, mission=s.mission(),
                 goals=s.goals, state=self.env.snapshot(), budget=asdict(self.budget))
        interrupted = False
        try:
            controller(self)
            reason = "plan_exhausted"  # only the Planner returns without finish()
        except Stop as e:
            reason = e.reason
        except KeyboardInterrupt:
            reason, interrupted = "interrupted", True
        final = self.env.snapshot()
        verdict = evaluate(s.goals, final)
        record = {
            **meta, "episode": self.id, "architecture": self.architecture, "scenario": s.id, "seed": s.seed,
            "suite": s.suite, "complete": reason not in ("run_budget", "interrupted", "cancelled"),
            "success": verdict["success"], "verdict": verdict, "final_state": final,
            "termination": reason, "claimed_done": self.env.finished,
            "false_claim": self.env.finished and not verdict["success"],
            "duration_s": round(time.monotonic() - self._t0, 4), "model_s": self.n["model_ms"] / 1000,
            **{k: self.n[k] for k in ("model_calls", "input_tokens", "output_tokens", "tool_calls",
                                      "invalid_actions", "format_errors", "verifications",
                                      "verification_failures")},
            "disruptions": self.disruptions,
        }
        self.log("episode_end", success=record["success"], termination=reason, verdict=verdict,
                 claimed_done=record["claimed_done"], complete=record["complete"])
        if interrupted:
            record["interrupted"] = True
        return record
