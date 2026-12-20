# LinkedIn demo: 47 seconds

The video is rendered frame by frame from `docs/replay.html`, so every robot movement comes from run `20261219-115025_standard`. A bar at the bottom says throughout that this is a replay of recorded runs and that the agents ran one after another. There is no sound. The video file is not part of the repository.

| Time | Screen | Caption |
|---|---|---|
| 0–4 s | Title card | Same AI model. Three ways to control it. |
| 4–8 s | Loose Grip (S6), actions 1–4, three agents side by side | Can the robot get the package to bay 2? |
| 8–12 s | Action 5 | The gripper slips. No error is raised. |
| 12–19 s | Actions 6–13 | The Verifier checks, notices, and tries again. |
| 19–22 s | Action 14 | Only the Verifier completes this mission. |
| 22–24 s | Title card | But checking each action is not enough. |
| 24–29 s | Falling Shutter (S4), actions 6–9 | The way in is blocked. |
| 29–34 s | Actions 10–14 | The Verifier goes back and forth. So does the Reactor. |
| 34–37 s | Action 15 | All three fail. |
| 37–44 s | Missions completed: 1, 2 and 4 of 6 | A small experiment, not a general ranking. |
| 44–47 s | Repository address | |

Playback speed is edited for reading and does not reflect the agents' real speed. Still images: `docs/replay.png` and `docs/outcome.png`.

## Suggested post

> I gave the same small language model three different control loops and sent them into a simulated warehouse.
>
> Planner: plans everything up front. 1 of 6 missions.
> Reactor: decides after every step. 2 of 6.
> Verifier: also checks that each action really worked. 4 of 6.
>
> The clearest moment: a gripper slips, and no error is raised. The Reactor is told it is carrying nothing, and drives off anyway. The Verifier checks, notices, and tries again.
>
> The most useful failure: when a door was blocked, the Verifier went back and forth between two locations until it was stopped. Every single check in that loop passed. Checking that an action worked is not the same as checking that you are getting anywhere.
>
> It is a small experiment: six hand-written missions, one run each, one 4B model. It says something about these loops, not about agents in general.
>
> The video replays recorded runs. Everything ran on my MacBook, with no paid APIs. Code, traces and an interactive replay: https://github.com/Joseph-Nawar/TraceRace

## Claims to avoid

- "Verification doubles agent performance." It is 4 against 2, on six missions.
- "Agents competing live." They ran one after another, and this is a replay.
- "The Planner is the most efficient." It was the cheapest, and it failed five missions out of six.
