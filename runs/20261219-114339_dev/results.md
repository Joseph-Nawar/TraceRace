| Architecture | Success | Goals met | Recovered / fired | False finish | Invalid actions | Steps vs reference (wins) |
|---|---|---|---|---|---|---|
| Planner | 0/4 | 0/5 | 0/1 | 0 | 19 | – |
| Reactor | 0/4 | 0/5 | 1/1 | 0 | 13 | – |
| Verifier | 3/4 | 4/5 | 2/3 | 0 | 7 | 1.37× |

| Architecture | Outcome | n | Mean time (s) | Model calls | Input tokens | Output tokens | Tool calls |
|---|---|---|---|---|---|---|---|
| Planner | failed | 4 | 3.8 | 1.0 | 495 | 163 | 8.0 |
| Reactor | failed | 4 | 9.3 | 8.5 | 5164 | 264 | 7.5 |
| Verifier | successful | 3 | 17.1 | 15.0 | 9544 | 477 | 16.0 |
| Verifier | failed | 1 | 16.6 | 14.0 | 9156 | 476 | 13.0 |

| Scenario | Planner | Reactor | Verifier |
|---|---|---|---|
| D1 Dev: Plain Run | failed (plan_exhausted, 8 actions, 3.7s) | failed (stalled, 3 actions, 3.9s) | success (finished, 14 actions, 14.8s) |
| D2 Dev: Blocked Bay | failed (plan_exhausted, 7 actions, 3.4s) | failed (stalled, 3 actions, 3.8s) | failed (stalled, 13 actions, 16.6s) |
| D3 Dev: Wrong Shelf | failed (plan_exhausted, 8 actions, 3.9s) | failed (stalled, 21 actions, 25.6s) | success (finished, 19 actions, 21.0s) |
| D4 Dev: Slip | failed (plan_exhausted, 9 actions, 4.1s) | failed (stalled, 3 actions, 3.9s) | success (finished, 15 actions, 15.5s) |
