# TraceRace

**One local model, three agent architectures, the same six missions.**

TraceRace measures what changes when you keep the language model fixed and change only the control loop around it. Three agents run the same deliveries in a small simulated warehouse. Every step is recorded, and the recording plays back in a single HTML file.

Everything runs on a Mac with Apple Silicon. There are no paid APIs or cloud services.

![Mission "Loose Grip": the Planner and Reactor fail, the Verifier completes the delivery](docs/outcome.png)

**See it:** download or clone the repository and open [`docs/replay.html`](docs/replay.html) in a browser (GitHub shows its source, not the page). It needs no server and no model. Press Play, or jump to a moment with a link such as `replay.html#S6@5`.

## Results

Qwen3-4B-Instruct-2507 (4-bit MLX) on an Apple M5 with 16 GB. 18 episodes, one greedy run each, 4 min 26 s in total.

| | Planner | Reactor | Verifier |
|---|---|---|---|
| **Missions completed** | **1 of 6** | **2 of 6** | **4 of 6** |
| Packages delivered | 1 of 7 | 3 of 7 | 5 of 7 |
| Disruptions recovered (of those that fired) | 0 of 3 | 1 of 3 | 2 of 3 |
| Called `finish` on an incomplete mission | 1 | 0 | 0 |
| Rejected actions | 28 | 16 | 13 |

A mission counts as completed when every package is in its required bay at the end, whether or not the agent called `finish`. Each disruption fired once for every agent. The Planner cannot react to one, by design.

| Mission | Planner | Reactor | Verifier |
|---|---|---|---|
| S1 First Parcel: simple delivery | success | success | success |
| S2 Double Dispatch: two packages, two bays | failed | failed | success |
| S3 Closed Corridor: route closed from the start | failed | failed | failed |
| S4 Falling Shutter: bay blocked on arrival | failed | failed | failed |
| S5 Moved Stock: package moved to another shelf | failed | success | success |
| S6 Loose Grip: pick-up slips without an error | failed | failed | success |

Average cost per mission, with successes and failures kept apart:

| | Outcome | n | Time | Model calls | Input tokens | Output tokens | Tool actions |
|---|---|---|---|---|---|---|---|
| Planner | success | 1 | 3.6 s | 1 | 520 | 163 | 8 |
| Planner | failure | 5 | 4.4 s | 1 | 528 | 188 | 9.4 |
| Reactor | success | 2 | 16.4 s | 13 | 8,112 | 413 | 13 |
| Reactor | failure | 4 | 18.5 s | 14 | 9,011 | 454 | 13 |
| Verifier | success | 4 | 18.9 s | 14.3 | 9,385 | 458 | 15.5 |
| Verifier | failure | 2 | 29.1 s | 20 | 14,843 | 688 | 19 |

These averages cover different missions, so compare them with care. On the two missions that both adaptive agents completed, S1 and S5, they used almost the same number of actions: 26 for the Reactor and 27 for the Verifier.

### What the traces show

- **The silent failure separates the two loops.** In S6 the gripper reports a normal cycle but picks up nothing. The observation says so to every agent. The Reactor drove away without the package. The Verifier's check failed, and it picked the package up on the next action.
- **Nobody got past the blocked bay.** In S4 both adaptive agents went back and forth between `hub` and `east_aisle`, and never tried the open way in through `packing`.
- **Checking effects is not the same as checking progress.** During that loop every Verifier check passed, because each move did what it was meant to do. The controller has no notion of getting closer to the goal.
- **Planning is cheap and brittle here.** The Planner used one call per mission. Its plans usually skipped a location on the way, and one bad step made the rest of the plan useless.

Six hand-written missions and one run each cannot show that one architecture is better in general. [docs/METHODOLOGY.md](docs/METHODOLOGY.md) lists the limitations.

## The three agents

| | Control loop |
|---|---|
| **Planner** | One model call writes the full action list. The controller runs it in order and ignores the results. |
| **Reactor** | One model call per action, with the current observation and all earlier results. |
| **Verifier** | The Reactor loop, plus controller code that checks each action's effect, keeps a checklist from its own observations, and inspects the bays before accepting `finish`. |

All three use the same model, decoding, system prompt, tools, budget and starting conditions. Their per-step prompts differ, and [the methodology](docs/METHODOLOGY.md#what-is-identical-and-what-is-not) lists how. The Verifier's checks use only information that every agent can get. The controllers are in [`agents.py`](src/tracerace/agents.py), with no agent framework.

## Run it yourself

You need a Mac with Apple Silicon, [uv](https://docs.astral.sh/uv/), and about 2.3 GB of disk space for the model.

```bash
git clone https://github.com/Joseph-Nawar/TraceRace.git
cd TraceRace
uv sync
uv run tracerace doctor
uv run tracerace run --profile smoke
uv run tracerace run --profile standard
uv run tracerace report
uv run pytest
```

`doctor` checks that the pinned model is in the local Hugging Face cache. TraceRace never downloads weights. If the model is missing, fetch it once yourself:

```bash
uvx hf download mlx-community/Qwen3-4B-Instruct-2507-4bit --revision 50d427756c6b1b2fe0c0a10f67fbda1fc8e82c1b
```

| Option | Effect |
|---|---|
| `--scenarios S1,S4` | run selected missions |
| `--agents reactor,verifier` | run selected agents |
| `--minutes 10` | wall-clock limit for the run; partial results are kept |
| `--max-actions`, `--max-calls`, `--max-tokens` | per-episode budget |
| `report --run DIR --out FILE` | build a replay from a chosen run |

The tests need no model. They use a scripted adapter whose output is labelled `mock`, and reports mark such data as simulated.

## Where results are stored

Each run writes to `runs/<time>_<profile>/`:

- `manifest.json`: model revision, hardware, versions, budgets, hashes of the prompts and scenarios
- `events.jsonl`: every model call, action, check and disruption, written as it happens
- `episodes.jsonl`: one verified result per episode
- `summary.json`, `results.md`: aggregated metrics

`report` first replays every recorded action in a fresh simulator and refuses to build the page if any state differs. The repository includes the published run, the smoke run and all three calibration runs.

## More

- [Architecture and methodology](docs/METHODOLOGY.md)
- [Interview notes](docs/INTERVIEW_NOTES.md)
- [LinkedIn shot list](docs/LINKEDIN_SHOTLIST.md)

## Licence and attribution

The code is under the [MIT licence](LICENSE). The model is not included. It is [Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) by the Qwen team, under Apache 2.0, in the [4-bit MLX conversion](https://huggingface.co/mlx-community/Qwen3-4B-Instruct-2507-4bit) from mlx-community. Inference uses [MLX LM](https://github.com/ml-explore/mlx-lm) (MIT).
