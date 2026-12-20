"""Shared helpers. Every fixture here uses ScriptedAdapter: simulated data, never a benchmark result."""

import json

import pytest

from tracerace.adapter import ScriptedAdapter
from tracerace.agents import CONTROLLERS
from tracerace.episode import Budget, Episode
from tracerace.scenarios import ALL, reference_solution

META = {"run_id": "test", "source": "mock", "model_revision": "none"}


def action(tool, **args):
    return json.dumps({"summary": "scripted", "tool": tool, "args": args})


def plan(steps):
    return json.dumps({"summary": "scripted", "actions": [{"tool": t, "args": a} for t, a in steps]})


def solution_replies(sid):
    """Canned step-by-step replies that solve a scenario."""
    return [action(t, **a) for t, a in reference_solution(ALL[sid])]


@pytest.fixture
def play():
    def _play(sid, arch, replies, **budget):
        events = []
        adapter = ScriptedAdapter(replies)
        ep = Episode(ALL[sid], arch, adapter, Budget(**budget), events.append)
        return ep.run(CONTROLLERS[arch], META), events, adapter
    return _play
