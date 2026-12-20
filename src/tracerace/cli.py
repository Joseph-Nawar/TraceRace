"""Command line: doctor, run, report."""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from .episode import Budget
from .runner import ARCHITECTURES, PROFILES, run_benchmark, system_info
from .scenarios import ALL

RUNS = Path("runs")


def doctor(_: argparse.Namespace) -> int:
    from .adapter import MODEL_REPO, MODEL_REVISION, find_cached_model

    ok = True

    def check(label: str, passed: bool, detail: str) -> None:
        nonlocal ok
        ok &= passed
        print(f"  {'ok  ' if passed else 'FAIL'} {label:<14} {detail}")

    info = system_info()
    print("TraceRace doctor")
    check("hardware", info["chip"].startswith("Apple"), f"{info['chip']}, {info['memory_gb']} GB, macOS {info['macos']}")
    check("python", sys.version_info >= (3, 11), info["python"])
    check("mlx-lm", info["mlx-lm"] is not None, f"mlx-lm {info['mlx-lm']}, mlx {info['mlx']}")
    try:
        find_cached_model()
        check("model", True, f"{MODEL_REPO}@{MODEL_REVISION[:8]} in local cache")
    except Exception as e:  # any lookup failure means: not usable offline
        check("model", False, f"{type(e).__name__}: pinned snapshot not cached. TraceRace never downloads weights; see README.")
    print("  ok   cost           local inference only, no network calls")
    return 0 if ok else 1


def run(a: argparse.Namespace) -> int:
    prof = PROFILES[a.profile]
    scenarios = a.scenarios.split(",") if a.scenarios else prof["scenarios"]
    archs = a.agents.split(",") if a.agents else ARCHITECTURES
    if bad := [s for s in scenarios if s not in ALL] + [x for x in archs if x not in ARCHITECTURES]:
        print(f"unknown scenario or agent: {', '.join(bad)}", file=sys.stderr)
        return 2
    overrides = {k: v for k, v in (("tool_calls", a.max_actions), ("model_calls", a.max_calls),
                                   ("output_tokens", a.max_tokens)) if v is not None}
    budget = replace(Budget(), **overrides)
    from .adapter import MLXAdapter

    print("Loading model from local cache...")
    adapter = MLXAdapter()
    run_dir = RUNS / f"{datetime.now():%Y%m%d-%H%M%S}_{a.profile}"
    run_benchmark(adapter, run_dir, a.profile, scenarios, archs, budget, a.minutes or prof["minutes"])
    print(f"\n{(run_dir / 'results.md').read_text()}\nSaved to {run_dir}")
    return 0


def report(a: argparse.Namespace) -> int:
    from .report import build_report

    run_dir = Path(a.run) if a.run else latest_run()
    if run_dir is None:
        print("No run found. Try: uv run tracerace run --profile smoke", file=sys.stderr)
        return 2
    out = Path(a.out) if a.out else run_dir / "replay.html"
    build_report(run_dir, out)
    print(f"Replay viewer: {out}  (self-contained, open it in any browser)")
    return 0


def latest_run() -> Path | None:
    """Newest standard run, otherwise the newest run of any profile."""
    import json

    runs = sorted((p.parent for p in RUNS.glob("*/manifest.json")),
                  key=lambda p: json.loads((p / "manifest.json").read_text())["started"])
    standard = [p for p in runs if json.loads((p / "manifest.json").read_text())["profile"] == "standard"]
    return (standard or runs or [None])[-1]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="tracerace", description=__doc__)
    sub = p.add_subparsers(required=True)
    sub.add_parser("doctor", help="check hardware, packages and the cached model").set_defaults(fn=doctor)
    r = sub.add_parser("run", help="run a benchmark profile with real local inference")
    r.add_argument("--profile", choices=PROFILES, default="smoke")
    r.add_argument("--scenarios", help="comma-separated ids, e.g. S1,S4")
    r.add_argument("--agents", help=f"comma-separated, from: {','.join(ARCHITECTURES)}")
    r.add_argument("--minutes", type=float, help="wall-clock budget for the whole run")
    r.add_argument("--max-actions", type=int)
    r.add_argument("--max-calls", type=int)
    r.add_argument("--max-tokens", type=int, help="output tokens per episode")
    r.set_defaults(fn=run)
    q = sub.add_parser("report", help="build the self-contained replay viewer")
    q.add_argument("--run", help="run directory (default: newest standard run)")
    q.add_argument("--out", help="output file (default: <run>/replay.html)")
    q.set_defaults(fn=report)
    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
