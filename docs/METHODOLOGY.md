# Architecture and methodology

## Question

With the model, tools, world and budget held fixed, what changes when only the control loop around the model changes?

## How the code fits together

```
scenarios.py   frozen mission definitions + scripted reference solver
world.py       deterministic simulator, tool handlers, independent evaluator
schema.py      tool schemas and strict parsing of model output
adapter.py     MLXAdapter (real) and ScriptedAdapter (tests only)
episode.py     one attempt: shared budget, ask() for model calls, act() for tool calls
agents.py      shared system prompt + Planner, Reactor, Verifier
runner.py      sequential runs, rotation of agent order, manifest
traces.py      append-only JSONL, replay verification
metrics.py     aggregation
report.py      builds the self-contained viewer from a run (viewer.html)
```

Controllers can reach the world only through `Episode.ask` and `Episode.act`, so every model call and tool call is metered and traced in the same way.

## The three controllers

| | Planner | Reactor | Verifier |
|---|---|---|---|
| Model calls | 1 per mission (plus format retries) | 1 per action | 1 per action |
| What the model sees | mission, map, first observation | mission, map, current observation, all earlier actions and results | same as Reactor, plus a checklist and any failed check |
| Reaction to a failed action | none, the rest of the plan still runs | up to the model | controller flags it and asks for a corrective action |
| Before `finish` | nothing | nothing | controller inspects every required bay with the camera tool |
| Bound on recovery | not applicable | shared budget | stops at the 5th consecutive failed check; 2 rejected finishes; shared budget |

### Model-driven and controller-driven decisions

| Decision | Made by |
|---|---|
| Which action to take, with which arguments | model, in all three |
| When to call `finish` | model, in all three |
| Did the action have its intended effect? | Verifier controller, deterministic comparison with the returned observation |
| Checklist status | Verifier controller, from observations it has already received |
| `inspect_location` on each bay before finishing | Verifier controller; these calls use up the shared action budget |
| What to do after a failed check | model |
| Retrying malformed output, stopping on budgets or stalls | shared episode code |

The Verifier has no privileged access. Its checks use the mission text, the observations returned by its own tool calls, and the same camera tool that the other agents can call. `tests/test_agents.py` checks that prompts do not leak hidden disruptions, and that controller code never touches the simulator, the evaluator or the disruption records.

The Verifier is therefore not "the same agent with a better prompt". It is the same model with extra deterministic code and extra prompt text. A difference between it and the Reactor measures that whole package, not verification alone.

### What is identical and what is not

| Identical for all three | Evidence |
|---|---|
| Model revision, greedy decoding | `model_revision` in every episode record |
| Mission text, goals, starting state, hidden disruptions | `episode_start` events match within each mission |
| Budget | `episode_start` events and the manifest |
| System prompt with map, tools, rules and one worked example | one `SYSTEM` string in `agents.py` |

| Different by design | Planner | Reactor | Verifier |
|---|---|---|---|
| Output limit per model call | 900 tokens | 120 tokens | 120 tokens |
| Prompt repeats the currently possible moves before each action | first observation only | yes | yes |
| Prompt says not to repeat a failed action | no | yes | yes |
| Prompt asks for every location on the way | yes | no | no |
| Checklist and failed-check alerts in the prompt | no | no | yes |
| Actions issued by controller code | none | none | camera checks before `finish` (5 in the scored run) |

The Planner's lower score therefore reflects less guidance at the moment of acting as well as the missing feedback.

## World rules

- 10 locations, 13 two-way routes. One `move` covers one route.
- The robot carries up to 2 packages.
- A rejected action returns an error code and leaves the state unchanged.
- `deliver` accepts any dispatch bay. A wrong bay is not an error; the evaluator catches it.

| Disruption | Fires when | Effect |
|---|---|---|
| Obstruction (S4) | first move into the bay while carrying the package | the route being used closes; other routes stay open |
| Relocation (S5) | first arrival at the listed location | the package is already at another location; the inventory tool knows where |
| Slip (S6) | first otherwise valid `pick_up` | no error; the observation shows that nothing is carried |

Triggers depend on state, never on time or chance, so an agent meets the same disruption whichever path it takes.

## Budget

The same limits apply to each episode: 30 tool actions, 34 model calls, 2,000 output tokens, 240 seconds. Each decision allows 2 format retries, and those count towards the call and token budgets. An episode also ends as `stalled` when an agent asks for the same action in the same world state for the fourth time.

Input tokens are reported but not capped. The adaptive agents resend their history on every call, with no prompt caching, so their input cost grows with mission length.

## Output handling

The parser removes surrounding whitespace and one Markdown code fence, and nothing else. Malformed JSON, unknown tools and wrong arguments are recorded and sent back to the model as errors. A well-formed but wrong decision is executed as given.

## Metrics

- **Success**: every package is at its required bay in the final simulator state. The agent's own claim is ignored.
- **Finishing without saying so**: success does not require a `finish` call. In S1 the Planner delivered the package but its plan had no `finish`; this counts as a success.
- **False finish**: the agent called `finish` while the mission was not complete.
- **Recovery rate**: disruptions recovered divided by disruptions that fired, over complete episodes. An obstruction is recovered when the robot reaches the blocked bay with the package. A relocation or slip is recovered when the robot holds the package. Recovering does not imply finishing the mission. The denominator is the number of disruptions that fired for that agent, not the number of missions. In the scored run each of the three disruptions fired once for every agent, so all three denominators are 3. The Planner cannot react to a disruption, so its 0 of 3 follows from its design.
- **Invalid actions**: rejected actions, not counting the one that triggers a disruption.
- **Steps vs reference**: tool actions divided by the length of a scripted solver's solution, successful missions only. The solver is a sensible greedy policy, not a proven optimum.
- **Cost**: averaged separately for successful and failed missions. A fast failure is not efficient.

Episodes cut off by the run's wall-clock budget or by Ctrl-C are kept and marked incomplete, and are left out of averages.

## Calibration

Four development missions (D1 to D4) use different pick-up and delivery combinations from the scored suite, on the same map. Calibration took three rounds of real inference on those missions only:

1. All three agents scored 0 of 4. Almost every action was an attempt to skip the first hop out of `base`.
2. The tool error for an impossible move was changed to list the possible moves, the observation wording was made clearer, and the shared prompt gained one worked example of chaining moves. Result: Planner 0, Reactor 0, Verifier 3 of 4.
3. The step prompt was changed to repeat the possible moves and to say not to repeat a failed action, and the planning prompt to ask for every location on the way. Result: Planner 0, Reactor 1, Verifier 3 of 4.

Prompts, controllers and world rules were then frozen. The scored missions were written before any inference and were not changed. The manifests store a hash of `agents.py` and, from the second calibration round on, of `scenarios.py`. The first round's manifest lacks the scenario hash because that field was added after it.

The smoke profile uses D2, so running it does not expose the scored suite.

## Repeatability check

D2 was run twice with the final prompts: in the third calibration run (`20261219-114554_dev`) and in the smoke run (`20261219-114913_smoke`). All 50 model outputs were identical, as were their token counts (Planner 1, Reactor 24, Verifier 25). All three agents failed D2 both times.

This shows repeatability for one development mission on one machine with one set of library versions. The scored suite was run once and has not been repeated. D2 is not part of any scored figure.

## Release review

Before publication the results were checked again without new inference:

- A separate script that does not import TraceRace recomputed success, goals, disruptions, recoveries, rejected actions, calls and tokens from `events.jsonl`. All 18 episodes matched the episode records and the data inside `docs/replay.html`.
- Each controller was run again on its recorded model outputs through a wrapper that exposes only the mission text, its own observations and tool results. All 18 traces came out identical, and the prompt token count matched for all 185 model calls. The Verifier therefore did not need privileged information to behave as recorded.

## Measured and interpreted

Measured: the final states, counts, times and action sequences in the traces. For example, in S4 both adaptive agents moved between `hub` and `east_aisle` from action 10 to action 15, and all six Verifier checks on those moves passed.

Interpreted: why it happened. That verification caused the S6 recovery is the most direct reading, because the corrective pick-up followed a failed-check prompt, but the Verifier's prompt also contained a checklist and its parts were not tested separately.

## Limitations

- Six hand-written missions with one greedy run each. There are no error bars, and nothing here supports a claim of statistical significance.
- One 4-bit 4B model. A stronger model could change the order, especially for the Planner, whose weakness here is routing.
- One map. The development missions share it with the scored missions, so prompt wording may be tuned to it.
- The development missions use the same three kinds of disruption as the scored ones, so the calibrated agents had already been exercised on each kind.
- The missions, the disruptions and the controllers have the same author. The slip scenario in particular suits a controller that checks effects.
- The Planner cannot replan, by design. Many practical planners can.
- Wall-clock time comes from one laptop. Agent order rotates between missions to spread out thermal effects, but they are not eliminated.
- Greedy decoding is repeatable on the same software and hardware. Other MLX versions or chips may produce different tokens.
