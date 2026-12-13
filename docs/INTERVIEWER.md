# AI interviewer design

## Persona: Kai

Principal engineer running a system design round. Speaks briefly (1–3 sentences per turn: it's
voice, and monologues kill the conversation). Asks one question at a time. Never lectures during the
interview. Teaching happens in the debrief.

## Phases

Deterministic state machine in the agent (`phase_controller.py`, budgets in `interview_core.phases`).
Kai *signals* that a phase is complete by calling the `phase_done` tool; the controller decides,
also using time, and the tool result is the next phase's `[Phase]` message (`prompts/phases.yaml`).
`[Phase]` messages are appended to the conversation, never the system prompt. A move forced by time
makes Kai owe a short transition, spoken at the next pause (never over the candidate or while they
draw). Once the time is up Kai says goodbye and the session ends; finishing wrap-up early ends it early.

| Phase | Goal | Easy | Medium | Hard | Kai's moves |
|---|---|---|---|---|---|
| intro | Present the problem | 1 min | 1 min | 1 min | Read the prompt, invite clarifying questions |
| requirements | Functional + non-functional reqs | 5 | 7 | 8 | Reveal hidden constraints only when asked |
| estimation | QPS, storage, bandwidth | 3 (optional) | 5 | 7 | Check the arithmetic, challenge assumptions |
| high_level | Core components + data flow on board | 12 | 14 | 16 | React to board changes, probe each new component |
| deep_dive | 1–3 components in depth | 10 | 14 | 22 | Failure modes, consistency, hot keys, scaling |
| wrap_up | Bottlenecks, what you'd do next | 4 | 4 | 6 | "What breaks first at 10×?" |

Time is a soft budget. At 80% of a phase's time Kai nudges. At 120% Kai moves on explicitly
("Let's park that and look at…").

## Level policy (injected into the system prompt)

Implemented in `prompts/levels.yaml` (validated by `interview_core.levels.LevelPolicy`): `reveal_requirements`
(upfront | on_ask), `hint_after_s` (silent and not drawing this long = stuck; Kai offers a hint as an owed reply;
null = never), `proactive_silence_s`, and the prose `prompt`. Follow-up depth and pushback live in the prose.
When Kai tells the candidate a hidden requirement it calls `requirement_revealed(number)`, and the requirement
appears in the Requirements tab. The sketch below was the original design:

```yaml
easy:
  hints: proactive          # offer a hint after ~60s of silence/stuck
  reveal_constraints: upfront
  follow_up_depth: 1        # one follow-up per topic
  pushback: gentle
  proactive_comment_silence_s: 8
medium:
  hints: on_stuck           # only after ~2 min stuck, phrased as a question
  reveal_constraints: on_ask
  follow_up_depth: 2
  pushback: neutral
  proactive_comment_silence_s: 6
hard:
  hints: none               # redirects, never solutions
  reveal_constraints: on_ask
  follow_up_depth: 3
  pushback: skeptical       # "What happens when that node dies mid-write?"
  proactive_comment_silence_s: 5
```

## Observing the board

1. The web app publishes `board.updated {rev, graph, layout}` after a 1.5 s debounce (LiveKit text stream, topic `kai.data`).
2. The agent computes a **semantic diff** (added/removed/renamed components and edges, new notes) and ignores pure moves.
3. **Observer call** (async, structured output):
   ```json
   { "notable": true,
     "observation": "Cache added between Check-In Svc and DB; no invalidation noted",
     "suggested_question": "How do you keep the Geo Index consistent with the DB on writes?",
     "priority": "high",
     "rubric_dimension": "data_modeling" }
   ```
   The observer gets the problem, the hidden rubric, the full graph, and the diff. It is told to flag
   **design-relevant** issues (single points of failure, missing components the requirements imply,
   contradictions with what the candidate *said*) and not cosmetic ones.
4. The interviewer turn sees queued observations as context. Spoken only when appropriate:
   - folded into the next reply if relevant to what the user just said, or
   - proactively after `proactive_comment_silence_s` of user silence **and** 20 s without board edits, if
     priority is high and the board hasn't changed since the observation was made,
   - never while the user is speaking, and max one proactive comment per ~120 s.

   The observer itself runs only once the board has been still for 12 s, and treats work in progress
   (a box not wired up yet, one box standing for a tier) as not notable.
6. **Drawing mode.** While the candidate is drawing (board edited in the last 10 s), Kai doesn't answer
   thinking-aloud; it answers only when addressed (a question, its name, "that's it"). What was said stays
   in the history, and once the candidate pauses Kai catches up with one reply (`prompts/catch_up.md`),
   with any pending observation folded in. A real interviewer lets the candidate draw.
7. Every board delta also goes into the interviewer's context, so Kai can refer to it naturally
   ("I see you've split the write path…").

**Said vs drawn** is the most valuable signal: the observer gets the last ~2 min of transcript so it
can catch "you said the service is stateless, but the board shows sessions in local memory".

## Problem bank format

`content/problems/<level>/<slug>.yaml` — see the example files. Each problem has:
- `prompt` (read aloud), `requirements_hidden` (revealed on ask), `scale` numbers,
- `expected_components` and `deep_dive_topics` (interviewer guidance, hidden),
- `rubric` (reference to `content/rubrics/*.yaml`) plus problem-specific "strong answer includes" bullets.

## Debrief rubric (5-point scale per dimension)

| Dimension | What's assessed |
|---|---|
| requirements | Asked clarifying questions; separated functional vs non-functional |
| estimation | Reasonable numbers; used them to drive design choices |
| high_level_design | Complete, coherent components and data flow |
| data_modeling | Schema, storage choice, partitioning/sharding key |
| scalability_reliability | Bottlenecks, replication, failure handling, consistency |
| tradeoffs | Named alternatives and justified choices |
| communication | Structured, drove the conversation, used the board well |

Level changes the **bar**, not the dimensions: a 3 on Hard means more than a 3 on Easy. The scoring
prompt receives level-specific anchors per dimension.

## Prompt files (packages/core/src/interview_core/prompts/)

- `interviewer.system.md`: persona, voice style rules, level policy slot, problem, hidden requirements. ✅ Phase 1
- `levels.yaml`: per-level behaviour text injected as `$level_policy`. ✅ Phase 1 (simple prose; the structured policy above lands in Phase 3)
- `observer.system.md`: what counts as notable, output schema. ✅ Phase 2
- `scoring.system.md`: rubric anchors per level, evidence requirement (every score cites transcript/board evidence).

## Guardrails

- Kai doesn't design the system for the candidate. If asked "what should I use?", it reflects the question back,
  or on Easy offers two options to choose between.
- Off-topic requests get one polite redirect to the interview.
- Kai never reveals the hidden rubric or the expected components.
