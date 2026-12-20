| Architecture | Success | Goals met | Recovered / fired | False finish | Invalid actions | Steps vs reference (wins) |
|---|---|---|---|---|---|---|
| Planner | 0/4 | 1/5 | 0/2 | 0 | 11 | – |
| Reactor | 1/4 | 1/5 | 0/3 | 0 | 17 | 1.27× |
| Verifier | 3/4 | 4/5 | 2/3 | 0 | 7 | 1.26× |

| Architecture | Outcome | n | Mean time (s) | Model calls | Input tokens | Output tokens | Tool calls |
|---|---|---|---|---|---|---|---|
| Planner | failed | 4 | 3.8 | 1.0 | 524 | 166 | 8.2 |
| Reactor | successful | 1 | 15.6 | 14.0 | 8909 | 447 | 14.0 |
| Reactor | failed | 3 | 25.8 | 20.7 | 14971 | 695 | 19.7 |
| Verifier | successful | 3 | 15.8 | 13.7 | 8948 | 434 | 14.7 |
| Verifier | failed | 1 | 34.5 | 25.0 | 20976 | 884 | 24.0 |

| Scenario | Planner | Reactor | Verifier |
|---|---|---|---|
| D1 Dev: Plain Run | failed (plan_exhausted, 8 actions, 3.6s) | success (finished, 14 actions, 15.6s) | success (finished, 13 actions, 13.1s) |
| D2 Dev: Blocked Bay | failed (plan_exhausted, 7 actions, 3.3s) | failed (stalled, 23 actions, 30.8s) | failed (stalled, 24 actions, 34.5s) |
| D3 Dev: Wrong Shelf | failed (plan_exhausted, 8 actions, 3.7s) | failed (stalled, 24 actions, 31.6s) | success (finished, 16 actions, 17.8s) |
| D4 Dev: Slip | failed (plan_exhausted, 10 actions, 4.5s) | failed (stalled, 12 actions, 15.1s) | success (finished, 15 actions, 16.6s) |
