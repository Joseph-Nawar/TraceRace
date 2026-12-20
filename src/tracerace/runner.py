"""Sequential benchmark runner with incremental persistence."""

from __future__ import annotations

import json
import platform
import subprocess
import time
from dataclasses import asdict
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
from typing import Any, Callable

from .adapter import Adapter
from .agents import CONTROLLERS, prompt_fingerprint, scenario_fingerprint
from .episode import Budget, Episode
from .metrics import aggregate, markdown
from .scenarios import ALL, DEV, SCORED
from .traces import JsonlWriter

ARCHITECTURES = list(CONTROLLERS)
PROFILES: dict[str, dict[str, Any]] = {
    "smoke": {"scenarios": ["D2"], "minutes": 5},  # a dev scenario, so the scored suite stays unseen
    "dev": {"scenarios": [s.id for s in DEV], "minutes": 15},
    "standard": {"scenarios": [s.id for s in SCORED], "minutes": 30},
}


def _sysctl(key: str) -> str:
    try:
        return subprocess.run(["sysctl", "-n", key], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def system_info() -> dict[str, Any]:
    """Hardware and versions only: no hostnames, usernames or paths."""
    mem = _sysctl("hw.memsize")
    versions = {}
    for pkg in ("mlx", "mlx-lm", "transformers"):
        try:
            versions[pkg] = metadata.version(pkg)
        except metadata.PackageNotFoundError:
            versions[pkg] = None
    return {"chip": _sysctl("machdep.cpu.brand_string"), "model_id": _sysctl("hw.model"),
            "memory_gb": round(int(mem) / 2**30) if mem.isdigit() else None,
            "macos": platform.mac_ver()[0], "python": platform.python_version(), **versions}


def schedule(scenarios: list[str], architectures: list[str]) -> list[tuple[str, str]]:
    """Rotate architecture order per scenario so none always runs first or last."""
    k = len(architectures)
    return [(s, architectures[(i + j) % k]) for i, s in enumerate(scenarios) for j in range(k)]


def run_benchmark(adapter: Adapter, run_dir: Path, profile: str, scenarios: list[str], architectures: list[str],
                  budget: Budget, minutes: float, say: Callable[[str], None] = print) -> dict[str, Any]:
    run_dir.mkdir(parents=True, exist_ok=False)
    plan = schedule(scenarios, architectures)
    manifest = {
        "run_id": run_dir.name, "source": adapter.source, "profile": profile, "status": "running",
        "started": datetime.now(timezone.utc).isoformat(timespec="seconds"), "model": adapter.info,
        "system": system_info(), "budget": asdict(budget), "wall_clock_budget_min": minutes,
        "prompt_fingerprint": prompt_fingerprint(),
        "scenario_fingerprint": scenario_fingerprint(), "scenarios": scenarios, "architectures": architectures,
        "execution": "sequential", "order": [f"{s}-{a}" for s, a in plan],
    }

    def save_manifest() -> None:
        (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

    save_manifest()
    events, results = JsonlWriter(run_dir / "events.jsonl"), JsonlWriter(run_dir / "episodes.jsonl")
    meta = {"run_id": run_dir.name, "source": adapter.source, "model_revision": adapter.info["revision"]}
    episodes: list[dict[str, Any]] = []
    status = "completed"
    adapter.warm_up()
    start = time.monotonic()
    deadline = start + minutes * 60
    try:
        for i, (sid, arch) in enumerate(plan, 1):
            if time.monotonic() > deadline:
                status = "run_budget_reached"
                say("Wall-clock budget reached; keeping partial results.")
                break
            ep = Episode(ALL[sid], arch, adapter, budget, events.write, deadline)
            rec = ep.run(CONTROLLERS[arch], meta)
            results.write(rec)
            episodes.append(rec)
            mark = "SUCCESS" if rec["success"] else "failed "
            say(f"[{i:>2}/{len(plan)}] {sid} {arch:<8} {mark} {rec['termination']:<19} "
                f"{rec['tool_calls']:>2} actions {rec['model_calls']:>2} calls {rec['output_tokens']:>4} out-tok "
                f"{rec['duration_s']:6.1f}s")
            if rec.get("interrupted"):
                status = "interrupted"
                break
            if rec["termination"] == "run_budget":
                status = "run_budget_reached"
                break
    except KeyboardInterrupt:
        status = "interrupted"
    finally:
        events.close()
        results.close()
        manifest.update(status=status, wall_clock_s=round(time.monotonic() - start, 1),
                        finished=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        save_manifest()
        summary = aggregate(episodes)
        (run_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        (run_dir / "results.md").write_text(markdown(summary, episodes))
    return summary
