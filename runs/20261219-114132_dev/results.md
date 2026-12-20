| Architecture | Success | Goals met | Recovered / fired | False finish | Invalid actions | Steps vs reference (wins) |
|---|---|---|---|---|---|---|
| Planner | 0/4 | 0/5 | 0/0 | 1 | 33 | – |
| Reactor | 0/4 | 0/5 | 0/0 | 0 | 16 | – |
| Verifier | 0/4 | 0/5 | 0/0 | 0 | 20 | – |

| Architecture | Outcome | n | Mean time (s) | Model calls | Input tokens | Output tokens | Tool calls |
|---|---|---|---|---|---|---|---|
| Planner | failed | 4 | 3.8 | 1.0 | 455 | 164 | 8.5 |
| Reactor | failed | 4 | 4.8 | 5.0 | 2285 | 146 | 4.0 |
| Verifier | failed | 4 | 5.3 | 5.0 | 2603 | 162 | 5.0 |

| Scenario | Planner | Reactor | Verifier |
|---|---|---|---|
| D1 Dev: Plain Run | failed (plan_exhausted, 7 actions, 3.3s) | failed (stalled, 4 actions, 4.6s) | failed (recovery_exhausted, 5 actions, 5.1s) |
| D2 Dev: Blocked Bay | failed (plan_exhausted, 6 actions, 2.9s) | failed (stalled, 4 actions, 4.6s) | failed (recovery_exhausted, 5 actions, 5.5s) |
| D3 Dev: Wrong Shelf | failed (plan_exhausted, 6 actions, 2.9s) | failed (stalled, 4 actions, 5.1s) | failed (recovery_exhausted, 5 actions, 5.4s) |
| D4 Dev: Slip | failed (finished, 15 actions, 6.3s) | failed (stalled, 4 actions, 4.7s) | failed (recovery_exhausted, 5 actions, 5.2s) |
