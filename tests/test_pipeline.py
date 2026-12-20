"""Runner, persistence, replay verification, metrics and report, all on SIMULATED data."""

import json
import re

import pytest
from conftest import plan, solution_replies

from tracerace.adapter import ScriptedAdapter
from tracerace.episode import Budget
from tracerace.metrics import aggregate, markdown
from tracerace.report import build_report
from tracerace.runner import run_benchmark, schedule
from tracerace.scenarios import ALL, reference_solution
from tracerace.traces import JsonlWriter, load_run, read_jsonl, verify_replay


@pytest.fixture
def mock_run(tmp_path):
    """Planner and Reactor both follow the reference solution of S6, fed from canned text."""
    steps = iter(solution_replies("S6"))

    def reply(messages):
        if "complete ordered list" in messages[-1]["content"]:
            return plan(reference_solution(ALL["S1"]))  # wrong plan on purpose: must fail
        return next(steps)

    out = tmp_path / "run"
    summary = run_benchmark(ScriptedAdapter(reply), out, "smoke", ["S6"], ["planner", "reactor"],
                            Budget(), 5, say=lambda _: None)
    return out, summary


def test_run_persists_everything_and_is_labelled_mock(mock_run):
    out, summary = mock_run
    run = load_run(out)
    assert run["manifest"]["status"] == "completed" and run["manifest"]["source"] == "mock"
    assert {e["source"] for e in run["episodes"]} == {"mock"}
    assert summary["architectures"]["reactor"]["success_rate"] == 1
    assert summary["architectures"]["planner"]["success_rate"] == 0
    assert "SIMULATED TEST DATA" in (out / "results.md").read_text()


def test_recorded_trace_replays_exactly_and_tampering_is_caught(mock_run):
    run = load_run(mock_run[0])
    for rec in run["episodes"]:
        assert verify_replay(rec, run["events"][rec["episode"]]) == []
    rec = run["episodes"][1]
    events = run["events"][rec["episode"]]
    first = next(e for e in events if e["type"] == "action")
    first["state"]["position"] = "bay_1"
    assert "action 1: state differs" in verify_replay(rec, events)
    assert verify_replay({**rec, "success": False}, events)


def test_report_embeds_real_traces_and_marks_mock_data(mock_run, tmp_path):
    out, _ = mock_run
    html = tmp_path / "v.html"
    build_report(out, html)
    text = html.read_text()
    data = json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>', text, re.S).group(1))
    assert data["source"] == "mock" and "SIMULATED TEST DATA" in text
    run = load_run(out)
    for rec in run["episodes"]:
        recorded = [(e["tool"], e["args"], e["state"]) for e in run["events"][rec["episode"]] if e["type"] == "action"]
        shown = data["episodes"][rec["episode"]]["beats"]
        assert [(b["tool"], b["args"], b["state"]) for b in shown] == recorded
    assert not re.search(r'(?:src|href)="https?://', text)  # self-contained


def test_report_refuses_a_trace_that_does_not_replay(mock_run, tmp_path):
    out, _ = mock_run
    p = out / "events.jsonl"
    p.write_text(p.read_text().replace('"position": "hub"', '"position": "bay_2"'))
    with pytest.raises(ValueError, match="replay"):
        build_report(out, tmp_path / "v.html")


def test_jsonl_is_flushed_per_line_and_tolerates_truncation(tmp_path):
    p = tmp_path / "e.jsonl"
    w = JsonlWriter(p)
    w.write({"a": 1})
    assert read_jsonl(p) == [{"a": 1}]  # readable while still open
    w.close()
    with p.open("a") as f:
        f.write('{"a": 2')
    assert read_jsonl(p) == [{"a": 1}]
    p.write_text('{"bad\n{"a": 1}\n')
    with pytest.raises(json.JSONDecodeError):
        read_jsonl(p)


def test_run_budget_keeps_partial_results(tmp_path):
    out = tmp_path / "r"
    run_benchmark(ScriptedAdapter(lambda _: "x"), out, "smoke", ["S1"], ["reactor"], Budget(), 0, say=lambda _: None)
    run = load_run(out)
    assert run["manifest"]["status"] == "run_budget_reached"
    assert all(not e["complete"] for e in run["episodes"])


def test_schedule_rotates_architecture_order():
    order = schedule(["S1", "S2", "S3"], ["a", "b", "c"])
    assert [a for _, a in order] == list("abcbcacab") and len(set(order)) == 9


def episode(arch, success, *, complete=True, source="mock", duration=1.0, disruptions=()):
    return {"architecture": arch, "scenario": "S1", "source": source, "complete": complete, "success": success,
            "verdict": {"goals_met": int(success), "goals_total": 1}, "false_claim": not success,
            "disruptions": list(disruptions), "duration_s": duration, "model_calls": 2, "input_tokens": 10,
            "output_tokens": 5, "tool_calls": 9, "invalid_actions": 0, "format_errors": 0, "verifications": 0,
            "verification_failures": 0, "termination": "finished"}


def test_metrics_split_success_from_failure_and_define_recovery():
    hit, miss = {"recovered_at": 4}, {"recovered_at": None}
    rows = [episode("planner", True, duration=2.0, disruptions=[hit]),
            episode("planner", False, duration=10.0, disruptions=[miss, miss]),
            episode("planner", False, complete=False, duration=99.0, disruptions=[miss])]
    m = aggregate(rows)["architectures"]["planner"]
    assert (m["episodes"], m["incomplete"], m["success_rate"]) == (2, 1, 0.5)
    assert m["recovery_rate"] == round(1 / 3, 4)  # incomplete episode excluded
    assert m["successful"]["mean_duration_s"] == 2.0 and m["failed"]["mean_duration_s"] == 10.0
    assert m["steps_vs_reference"] == 1.0


def test_recovery_rate_is_undefined_without_disruptions():
    assert aggregate([episode("planner", True)])["architectures"]["planner"]["recovery_rate"] is None


def test_real_and_simulated_data_cannot_be_mixed():
    with pytest.raises(ValueError, match="mixed"):
        aggregate([episode("planner", True), episode("planner", True, source="mlx")])
    real = [episode("planner", True, source="mlx")]
    assert "SIMULATED" not in markdown(aggregate(real), real)
