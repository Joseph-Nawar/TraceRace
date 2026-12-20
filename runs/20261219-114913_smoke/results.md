| Architecture | Success | Goals met | Recovered / fired | False finish | Invalid actions | Steps vs reference (wins) |
|---|---|---|---|---|---|---|
| Planner | 0/1 | 0/1 | 0/0 | 0 | 3 | – |
| Reactor | 0/1 | 0/1 | 0/1 | 0 | 4 | – |
| Verifier | 0/1 | 0/1 | 0/1 | 0 | 2 | – |

| Architecture | Outcome | n | Mean time (s) | Model calls | Input tokens | Output tokens | Tool calls |
|---|---|---|---|---|---|---|---|
| Planner | failed | 1 | 3.3 | 1.0 | 520 | 140 | 7.0 |
| Reactor | failed | 1 | 31.8 | 24.0 | 18036 | 845 | 23.0 |
| Verifier | failed | 1 | 35.3 | 25.0 | 20976 | 884 | 24.0 |

| Scenario | Planner | Reactor | Verifier |
|---|---|---|---|
| D2 Dev: Blocked Bay | failed (plan_exhausted, 7 actions, 3.3s) | failed (stalled, 23 actions, 31.8s) | failed (stalled, 24 actions, 35.3s) |
