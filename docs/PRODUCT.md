# Product

## Problem

System design interviews are conversational and visual. Reading articles doesn't train the skills
that matter: clarifying requirements out loud, estimating scale, drawing a coherent architecture
while you talk, and defending trade-offs under follow-up questions. Human mock interviews are
expensive and hard to schedule.

## Core experience

1. **Pick a level** (Easy / Medium / Hard) and optionally a problem, or get a random one.
2. **Join the call.** Kai (the interviewer) introduces the problem by voice. The Requirements tab
   holds the written prompt and any constraints Kai reveals.
3. **Talk and draw.** The candidate speaks freely and builds the design on the whiteboard. Kai:
   - answers clarifying questions (revealing constraints only when asked, as a real interviewer would),
   - **notices board changes** ("You added a cache in front of the DB. What's the invalidation strategy?"),
   - pushes the session through phases and keeps time,
   - can be interrupted mid-sentence (barge-in).
4. **Wrap-up.** Kai closes the interview. Within about a minute a **debrief** appears: a score per
   rubric dimension, strengths, gaps, missed requirements, and a "what a strong answer includes"
   section, plus the transcript and the final board.

## Levels

| | Easy | Medium | Hard |
|---|---|---|---|
| Example problems | URL shortener, paste bin, rate limiter | News feed, chat, notification system | Global payments ledger, ride matching, distributed KV store |
| Duration | 35 min | 45 min | 60 min |
| Scale given | Explicit numbers up front | Some numbers; candidate must ask | Vague; candidate must drive estimation |
| Interviewer stance | Supportive, offers hints | Neutral, hints only when stuck > ~2 min | Skeptical, no unsolicited hints, presses on failure modes |
| Deep-dive depth | 1 component | 2 components | 2–3 components + failure/consistency scenarios |
| Bar for "hire" | Coherent working design | Sound trade-offs + scaling | Explicit consistency model, failure handling, cost awareness |

Full behaviour spec: [INTERVIEWER.md](INTERVIEWER.md).

## UI (from the reference mock)

- Top bar: problem title, countdown timer, tabs **Whiteboard** / **Requirements**, **Chat** toggle, **End**.
- Center: the whiteboard canvas with a component palette.
- Interviewer card: avatar, status pill (Listening / Thinking / Speaking), live caption of what Kai is saying.
- Mic state indicator ("Mic live"), mute toggle.
- Drawer: transcript and text chat (typing is always available as a fallback to voice).

## Non-goals (v1)

- Coding interviews or behavioural interviews. The architecture shouldn't block adding them later.
- Multi-candidate / human-interviewer sessions.
- Mobile layout for the whiteboard (desktop-first; mobile shows the debrief only).
- Interpreting free-hand sketches with vision. v1 relies on labelled shapes and palette components (vision comes in Phase 3).

## Success metrics

- Voice-to-voice response latency p50 ≤ 1.5 s, p95 ≤ 2.5 s.
- ≥ 70% of sessions reach the wrap-up phase (users don't bail out).
- Board comments: ≥ 1 relevant, board-grounded question per 5 min of drawing; < 10% judged irrelevant in eval.
- Debrief agreement with a human reviewer on the overall level within ±1 point (5-point scale) on the eval set.
