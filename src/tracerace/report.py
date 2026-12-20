"""Build the self-contained replay viewer from persisted traces.

Every trace is re-simulated first; a run whose actions do not reproduce the
recorded states is refused rather than rendered.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .metrics import aggregate
from .scenarios import ALL, reference_solution
from .traces import load_run, verify_replay
from .world import LOCATIONS, ROUTES, route

TEMPLATE = Path(__file__).with_name("viewer.html")


def _beats(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Group the event stream by tool action: one action is one beat of the replay."""
    beats: list[dict[str, Any]] = []
    cost = {"calls": 0, "tokens": 0}
    start, plan, tail = None, None, []
    for e in events:
        kind = e["type"]
        if kind == "episode_start":
            start = e["state"]
        elif kind == "model_call":
            cost["calls"] += 1
            cost["tokens"] += e["output_tokens"]
            if e["error"]:
                tail.append({"type": "format_error", "detail": e["error"]["detail"]})
        elif kind == "plan":
            plan = {"summary": e["summary"], "length": len(e["actions"]), "t": e["t"]}
        elif kind == "action":
            beats.append({k: e[k] for k in ("tool", "args", "by", "summary", "ok", "code", "message",
                                            "observation", "state", "t")} | cost | {"notes": tail})
            tail = []
        elif kind in ("verification", "disruption", "recovery", "finish_rejected") and beats:
            beats[-1]["notes"].append({k: v for k, v in e.items() if k not in ("episode", "seq", "t")})
    return {"start": start, "plan": plan, "beats": beats}


def viewer_data(run_dir: Path) -> dict[str, Any]:
    run = load_run(run_dir)
    if not run["episodes"]:
        raise ValueError(f"{run_dir} contains no finished episodes")
    for rec in run["episodes"]:
        if problems := verify_replay(rec, run["events"].get(rec["episode"], [])):
            raise ValueError(f"{rec['episode']} does not replay faithfully: {problems[0]}")
    scenarios = {}
    for sid in dict.fromkeys(r["scenario"] for r in run["episodes"]):
        s = ALL[sid]
        scenarios[sid] = {"title": s.title, "category": s.category, "brief": s.brief, "goals": s.goals,
                          "items": s.items, "closed": [route(a, b) for a, b in s.closed],
                          "reference": len(reference_solution(s))}
    keep = ("architecture", "scenario", "success", "complete", "termination", "claimed_done", "false_claim",
            "verdict", "duration_s", "model_calls", "input_tokens", "output_tokens", "tool_calls",
            "invalid_actions", "verifications", "verification_failures", "disruptions")
    m = run["manifest"]
    return {
        "source": m["source"],
        "run": {k: m.get(k) for k in ("run_id", "profile", "status", "started", "model", "system", "budget",
                                      "wall_clock_s")},
        "map": {"locations": {k: {"kind": v[0], "x": v[1], "y": v[2]} for k, v in LOCATIONS.items()},
                "routes": [route(a, b) for a, b in ROUTES]},
        "architectures": m["architectures"], "scenarios": scenarios,
        "episodes": {r["episode"]: {k: r[k] for k in keep} | _beats(run["events"][r["episode"]])
                     for r in run["episodes"]},
        "summary": aggregate(run["episodes"]),
    }


def build_report(run_dir: Path, out: Path) -> None:
    data = viewer_data(run_dir)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    banner = "" if data["source"] == "mlx" else '<div class="mock">SIMULATED TEST DATA: not a benchmark result</div>'
    html = TEMPLATE.read_text(encoding="utf-8").replace("<!--BANNER-->", banner).replace("__DATA__", payload)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
