"""Trace persistence (append-only JSONL) and replay verification."""

from __future__ import annotations

import json
import os
from collections import defaultdict
from pathlib import Path
from typing import Any

from .scenarios import ALL
from .world import Warehouse, evaluate


class JsonlWriter:
    """Appends one JSON object per line and flushes it to disk immediately."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._f = path.open("a", encoding="utf-8")

    def write(self, obj: dict[str, Any]) -> None:
        self._f.write(json.dumps(obj, ensure_ascii=False) + "\n")
        self._f.flush()
        os.fsync(self._f.fileno())

    def close(self) -> None:
        self._f.close()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Read a JSONL file, ignoring a truncated final line left by a hard kill."""
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    out = []
    for i, line in enumerate(lines):
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            if i != len(lines) - 1:
                raise
    return out


def load_run(run_dir: Path) -> dict[str, Any]:
    events: dict[str, list[dict]] = defaultdict(list)
    for e in read_jsonl(run_dir / "events.jsonl"):
        events[e["episode"]].append(e)
    return {"manifest": json.loads((run_dir / "manifest.json").read_text()),
            "episodes": read_jsonl(run_dir / "episodes.jsonl"), "events": dict(events)}


def verify_replay(record: dict[str, Any], events: list[dict[str, Any]]) -> list[str]:
    """Re-run the recorded actions in a fresh simulator and report any mismatch."""
    scenario = ALL[record["scenario"]]
    env, problems = Warehouse(scenario), []
    if [e["seq"] for e in events] != list(range(len(events))):
        problems.append("event sequence has gaps")
    for e in events:
        if e["type"] == "episode_start" and e["state"] != env.snapshot():
            problems.append("initial state differs")
        if e["type"] == "action":
            r = env.execute(e["tool"], e["args"])
            if (r.ok, r.code, r.observation) != (e["ok"], e["code"], e["observation"]):
                problems.append(f"action {e['index']}: result differs")
            if env.snapshot() != e["state"]:
                problems.append(f"action {e['index']}: state differs")
    if env.snapshot() != record["final_state"]:
        problems.append("final state differs")
    if evaluate(scenario.goals, env.snapshot())["success"] != record["success"]:
        problems.append("success verdict differs")
    return problems
