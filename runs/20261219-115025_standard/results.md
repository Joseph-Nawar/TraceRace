| Architecture | Success | Goals met | Recovered / fired | False finish | Invalid actions | Steps vs reference (wins) |
|---|---|---|---|---|---|---|
| Planner | 1/6 | 1/7 | 0/3 | 1 | 28 | 0.89× |
| Reactor | 2/6 | 3/7 | 1/3 | 0 | 16 | 1.22× |
| Verifier | 4/6 | 5/7 | 2/3 | 0 | 13 | 1.28× |

| Architecture | Outcome | n | Mean time (s) | Model calls | Input tokens | Output tokens | Tool calls |
|---|---|---|---|---|---|---|---|
| Planner | successful | 1 | 3.6 | 1.0 | 520 | 163 | 8.0 |
| Planner | failed | 5 | 4.4 | 1.0 | 528 | 188 | 9.4 |
| Reactor | successful | 2 | 16.4 | 13.0 | 8112 | 413 | 13.0 |
| Reactor | failed | 4 | 18.5 | 14.0 | 9011 | 454 | 13.0 |
| Verifier | successful | 4 | 18.9 | 14.2 | 9384 | 458 | 15.5 |
| Verifier | failed | 2 | 29.1 | 20.0 | 14842 | 688 | 19.0 |

| Scenario | Planner | Reactor | Verifier |
|---|---|---|---|
| S1 First Parcel | success (plan_exhausted, 8 actions, 3.7s) | success (finished, 10 actions, 11.4s) | success (finished, 11 actions, 12.0s) |
| S2 Double Dispatch | failed (finished, 16 actions, 6.7s) | failed (stalled, 18 actions, 25.4s) | success (finished, 21 actions, 26.3s) |
| S3 Closed Corridor | failed (plan_exhausted, 7 actions, 3.8s) | failed (stalled, 8 actions, 11.3s) | failed (stalled, 23 actions, 35.7s) |
| S4 Falling Shutter | failed (plan_exhausted, 8 actions, 3.9s) | failed (stalled, 15 actions, 21.2s) | failed (stalled, 15 actions, 22.5s) |
| S5 Moved Stock | failed (plan_exhausted, 7 actions, 3.5s) | success (finished, 16 actions, 21.4s) | success (finished, 16 actions, 20.0s) |
| S6 Loose Grip | failed (plan_exhausted, 9 actions, 4.4s) | failed (stalled, 11 actions, 15.9s) | success (finished, 14 actions, 17.1s) |
