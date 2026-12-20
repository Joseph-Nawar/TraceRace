# Interview notes

## In one minute

I wanted to know how much of an agent's reliability comes from the model and how much from the code around it. So I fixed the model, a 4-bit Qwen3-4B on my laptop, and wrote three controllers: one plans once, one reacts step by step, one also verifies each effect. They ran the same six missions in a deterministic simulator. The Planner completed 1, the Reactor 2 and the Verifier 4. Two missions beat all three, and the traces show why.

## Decisions worth explaining

**Why a simulator?** Success has to be a fact, not an opinion. The evaluator compares the final world state with the goals and ignores what the agent says. In one episode the Planner called `finish` with nothing delivered, and the evaluator scored it as a failure.

**Why no agent framework?** The control loop is the thing being measured, so it has to be visible. All three controllers fit in one file.

**How is the comparison kept fair?** Controllers can only call `Episode.ask` and `Episode.act`, which count and log everything. The system prompt, model, decoding and budget are shared. Agent order rotates between missions.

**How are disruptions made deterministic?** They fire on state, such as "first move into the bay while carrying the package". A time-based or random trigger could hit one agent and miss another.

**What does the Verifier actually add?** Three pieces of ordinary code: a postcondition check after each action, a checklist built from its own observations, and a camera check before `finish`. The model still chooses every corrective action.

**How do you know the replay is honest?** The report generator runs the recorded actions through a fresh simulator and compares every state. If one differs, it refuses to build the page. A test tampers with a trace to prove that.

**What happens with malformed output?** It is logged, sent back to the model as an error, and retried at most twice, at the agent's own expense. Only a Markdown fence is stripped. In the published run there were no malformed outputs, so every failure was a decision failure.

## Findings to discuss

1. **Verification helped most with silent failure.** In S6 the Reactor was shown that it carried nothing and still drove off. The information was there; what helped was code that turned it into an explicit failure.
2. **Verification did not give the model a better sense of direction.** In S4 the Verifier went back and forth while 100% of its checks in that loop passed. It verifies effects, not progress.
3. **A failed attempt is not free.** Counting failures too, the Reactor used 53 s and about 26,100 input tokens per completed mission, and the Verifier 33 s and about 16,800. The Planner used 26 s and about 3,200, but it completed only one mission, the easy one.
4. **The interface mattered as much as the loop.** In the first calibration round all three agents scored 0 of 4. Listing the possible moves in the error message helped change that.

## Questions to expect

**Is the Verifier better?** On these six missions, with this model, it completed more. Six single runs do not support a general claim.

**Isn't the suite biased towards the Verifier?** Partly. One mission has a silent failure, which suits a controller that checks effects. Without S6 the score is 3 to 2 over the Reactor. I wrote the missions before running any inference and did not change them afterwards, but the same person designed both the missions and the agents.

**Isn't the Planner a straw man?** It is the simplest form of planning: no replanning, by design. It marks one end of the range. A planner that replans after a failure would be a fair fourth agent.

**Did you tune on the test set?** No. Calibration used four separate missions, over three rounds, and the results of all three rounds are in the repository. The manifests store hashes of the prompts and, from the second round on, of the scenarios.

**Is it reproducible?** The smoke mission was run twice under the final prompts, and all 50 model outputs were identical. That holds for the same machine and library versions; other hardware may differ. The scored suite itself was run once.

**Why does cost grow with mission length?** The adaptive agents resend their full history on every call. Prompt caching would reduce time but not the token count.

## What I would do next

- Add a progress check: flag a state that has been visited before, and measure whether that solves S4.
- Split the Verifier into its parts and test each one alone.
- Generate many missions per category, so that results can carry error bars.
- Repeat with a larger model, to see whether the gaps close.
