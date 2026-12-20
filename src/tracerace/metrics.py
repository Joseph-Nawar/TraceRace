"""Aggregation. Incomplete episodes (run budget, Ctrl-C) are counted but never averaged."""

from __future__ import annotations

from statistics import mean, median
from typing import Any

from .scenarios import ALL, reference_solution

COST_FIELDS = ("duration_s", "model_calls", "input_tokens", "output_tokens", "tool_calls", "invalid_actions")


def _costs(rows: list[dict]) -> dict[str, Any] | None:
    if not rows:
        return None
    out: dict[str, Any] = {"n": len(rows), **{f"mean_{k}": round(mean(r[k] for r in rows), 2) for k in COST_FIELDS}}
    out["median_duration_s"] = round(median(r["duration_s"] for r in rows), 2)
    return out


def aggregate(episodes: list[dict[str, Any]]) -> dict[str, Any]:
    """Per-architecture summary.

    recovery_rate = recovered disruptions / disruptions that actually fired.
    An obstruction counts as recovered once the robot reaches the blocked
    destination with the package; a relocation or slip once it holds the package.
    """
    sources = {e["source"] for e in episodes}
    if len(sources) > 1:
        raise ValueError(f"refusing to aggregate mixed real and simulated data: {sorted(sources)}")
    out: dict[str, Any] = {"source": sources.pop() if sources else None, "architectures": {}}
    for arch in dict.fromkeys(e["architecture"] for e in episodes):
        rows = [e for e in episodes if e["architecture"] == arch]
        done = [r for r in rows if r["complete"]]
        wins, losses = [r for r in done if r["success"]], [r for r in done if not r["success"]]
        fired = [d for r in done for d in r["disruptions"]]
        recovered = [d for d in fired if d["recovered_at"] is not None]
        overhead = [r["tool_calls"] / len(reference_solution(ALL[r["scenario"]])) for r in wins]
        out["architectures"][arch] = {
            "episodes": len(done), "incomplete": len(rows) - len(done),
            "successes": len(wins), "success_rate": round(len(wins) / len(done), 4) if done else None,
            "goals_met": sum(r["verdict"]["goals_met"] for r in done),
            "goals_total": sum(r["verdict"]["goals_total"] for r in done),
            "false_claims": sum(r["false_claim"] for r in done),
            "disruptions_fired": len(fired), "disruptions_recovered": len(recovered),
            "recovery_rate": round(len(recovered) / len(fired), 4) if fired else None,
            "disrupted_episodes": sum(bool(r["disruptions"]) for r in done),
            "disrupted_successes": sum(bool(r["disruptions"]) for r in wins),
            "format_errors": sum(r["format_errors"] for r in done),
            "verifications": sum(r["verifications"] for r in done),
            "verification_failures": sum(r["verification_failures"] for r in done),
            "terminations": {t: sum(r["termination"] == t for r in done)
                             for t in sorted({r["termination"] for r in done})},
            "steps_vs_reference": round(mean(overhead), 2) if overhead else None,
            "all": _costs(done), "successful": _costs(wins), "failed": _costs(losses),
        }
    return out


def markdown(summary: dict[str, Any], episodes: list[dict[str, Any]]) -> str:
    """Results tables for the terminal, README and results.md."""
    def v(x, spec=""):
        return "–" if x is None else format(x, spec)

    lines = []
    if summary["source"] != "mlx":
        lines += ["**SIMULATED TEST DATA: not a benchmark result.**", ""]
    lines += ["| Architecture | Success | Goals met | Recovered / fired | False finish | Invalid actions | Steps vs reference (wins) |",
              "|---|---|---|---|---|---|---|"]
    for a, m in summary["architectures"].items():
        inv = sum(e["invalid_actions"] for e in episodes if e["architecture"] == a and e["complete"])
        lines.append(f"| {a.title()} | {m['successes']}/{m['episodes']} | {m['goals_met']}/{m['goals_total']} | "
                     f"{m['disruptions_recovered']}/{m['disruptions_fired']} | {m['false_claims']} | {inv} | "
                     f"{v(m['steps_vs_reference'], '.2f')}{'' if m['steps_vs_reference'] is None else '×'} |")
    lines += ["", "| Architecture | Outcome | n | Mean time (s) | Model calls | Input tokens | Output tokens | Tool calls |",
              "|---|---|---|---|---|---|---|---|"]
    for a, m in summary["architectures"].items():
        for label in ("successful", "failed"):
            c = m[label]
            if c:
                lines.append(f"| {a.title()} | {label} | {c['n']} | {c['mean_duration_s']:.1f} | {c['mean_model_calls']:.1f} | "
                             f"{c['mean_input_tokens']:.0f} | {c['mean_output_tokens']:.0f} | {c['mean_tool_calls']:.1f} |")
    archs = list(summary["architectures"])
    lines += ["", "| Scenario | " + " | ".join(a.title() for a in archs) + " |", "|---|" + "---|" * len(archs)]
    for sid in dict.fromkeys(e["scenario"] for e in episodes):
        cells = []
        for a in archs:
            e = next((e for e in episodes if e["scenario"] == sid and e["architecture"] == a), None)
            if e is None:
                cells.append("not run")
            else:
                tag = "incomplete" if not e["complete"] else "success" if e["success"] else "failed"
                cells.append(f"{tag} ({e['termination']}, {e['tool_calls']} actions, {e['duration_s']:.1f}s)")
        lines.append(f"| {sid} {ALL[sid].title} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"
