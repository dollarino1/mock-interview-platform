# Architecture

## Overview

```
 Browser (apps/web, static)                 LiveKit (SFU, WebRTC)              apps/agent (Python)
┌─────────────────────────┐   audio   ┌──────────────────────┐  audio   ┌──────────────────────────────┐
│ Mic / speaker           │◄────────► │  Room per session    │◄───────► │ Silero VAD + turn detector   │
│ React Flow whiteboard   │           │                      │          │ STT (Groq Whisper / Deepgram)│
│  └ state ─► graph       │──text────►│  text streams        │──text───►│ Interviewer LLM (Groq)       │
│ Transcript / captions   │◄──data────│  (board, captions,   │◄──data───│ TTS (Kokoro / Cartesia)      │
└──────────┬──────────────┘           │   phase, timer)      │          │ Board Observer (async LLM)   │
           │ REST                     └──────────────────────┘          └──────────────┬───────────────┘
           ▼                                                                            │ REST
┌─────────────────────────────────────────────────────────────────────────────────────▼─────────────┐
│ apps/api (FastAPI): sessions · problem bank · LiveKit token minting + agent dispatch ·              │
│   transcript/board persistence · scoring job (in-process → Groq)   · debrief API · serves web  │
└───────────────────────────────────────┬────────────────────────────────────────────────────────────┘
                                        ▼
                                   PostgreSQL
              packages/core (Pydantic models, LLM config, prompts) ← imported by api + agent
```

### Why the agent is a room participant

The agent joins the same LiveKit room as the user. Audio and board updates then share a single
transport, ordering, and auth model. There is no second WebSocket to secure and reconnect.
LiveKit Agents provides VAD, turn detection, barge-in and the streaming STT/LLM/TTS pipeline.
Turn-taking is the hardest part of a voice product to build yourself, so we take it from the framework.

## Components

### apps/web (Vite + React + TS → static files)
- Session setup (level, problem) → `POST /api/sessions` → `{session_id, livekit_token, problem}`.
- Joins the room with `livekit-client` / `@livekit/components-react`, publishes the mic, plays the agent's audio.
- **Board**: React Flow with typed custom nodes (DESIGN.md). Its node/edge state, with positions dropped,
  *is* the **design graph**. Debounced (~1.5 s after the last edit), it's published as `board.updated` with a
  monotonically increasing `rev`, plus node positions (`layout`, for replay only) as a LiveKit **text stream**
  on topic `kai.data` (chunked, so board size isn't capped by the ~15 KB data-packet limit). Resent when the
  agent (re)joins. Typed replies (`chat.message`) use the same topic.
- The agent talks back on topic `kai.events`: `phase.updated` (phase, step, phase and session time remaining,
  finished) on every phase change, at the end, and when the browser (re)joins. Times are durations, not timestamps,
  so the browser counts down locally without clock sync. Drives the timer badge.
- Message/graph TS types are generated from `packages/core` JSON Schema.

### apps/agent (Python, LiveKit Agents)
- **Voice pipeline**: Silero VAD → turn detector → STT → Interviewer LLM → TTS, LLM output streamed
  sentence by sentence into TTS.
- **Interviewer LLM**: fast open model (e.g. on Groq). Its context is a stable system prompt (persona + level policy +
  problem + hidden rubric) followed by the conversation, with board deltas appended as context on the next turn.
- **Board Observer** (`observer_runner.py`): runs off the audio path, one call at a time, always on the *latest*
  board, once it has been still for 12 s (a burst of edits costs one call, and a box is judged after it is wired
  up). It diffs the graph against the last observed revision; an empty
  diff (pure moves) makes no call. The LLM returns JSON (`json_object` mode), validated by Pydantic with one retry
  carrying the error, else skipped. Medium/high findings go into an **observation queue** (newest wins, expire after
  2 min). They are never spoken directly.
- **Board context for the interviewer** (`interviewer.py`): before each reply, a `[Board]` system message with the delta
  (the whole board on the first look and every 5th update) is appended to the conversation and kept there; the
  system prompt never changes.
- **Turn policy** (`observations.py`): a queued observation is offered to Kai as a private `[Observer note]` for the
  next reply only (not kept in history), or said proactively if it's high priority, nobody has spoken for N s
  (easy 8, medium 6, hard 5), the board has been idle for 20 s, the finding is about the current board revision
  and the last proactive comment was ≥ 120 s ago. It never interrupts the user. **Drawing mode**: while the board
  changed in the last 10 s, turns not addressed to Kai get no reply (kept in history); Kai catches up once the
  candidate pauses.
- **Phase controller** (`phase_controller.py` + `phase_director.py`): a deterministic state machine (`intro →
  requirements → estimation → high_level → deep_dive → wrap_up`) driven by per-level time budgets and by Kai's
  `phase_done` tool calls. Phase changes become `[Phase]` messages in the conversation; forced moves are spoken at
  the next pause; at the end Kai says goodbye and the job shuts down. One `steer()` loop in `main.py` runs
  everything Kai does unprompted: phase events, owed replies, then high-priority observations.
- `SessionRecorder` ships transcript segments, board revisions, observations, LLM calls and turn latencies to the
  API every 5 s (`POST /api/internal/sessions/{id}/records`), idempotent by natural key; observations are upserted
  so the "used" fields survive a resend.

### apps/api (FastAPI)
- Owns Postgres (SQLAlchemy 2.0 async, Alembic).
- Mints LiveKit access tokens and dispatches the agent to the room.
- Serves problems/rubrics from `content/` (validated by `packages/core` models at startup).
- On session end (the agent's final flush, then `POST /api/internal/sessions/{id}/finished`), creates a pending
  `debriefs` row and runs the **scoring job** in-process (`scoring_jobs.py`; pending/running rows resume on
  startup): one reasoning-model call over the numbered transcript, board revisions, phase timeline and revealed
  requirements, validated as a `Debrief` and checked against the session (every dimension once, every cited
  T<line>/B<revision> real, every quote really said), one retry, then `failed` with the reason.
- Serves `apps/web/dist` as static files (or put a CDN in front later).

### packages/core
- Pydantic models: `DesignGraph` (size-capped, referentially checked), browser → agent messages (discriminated union
  on `type`), `Problem`, `Rubric`, `Debrief`.
- `board_diff.py`: semantic diff between graphs and their text renderings for prompts.
- `observer.py`: the observer's output model, prompt rendering and the validated call with one retry.
- `llm_config.yaml` + a small factory that returns an OpenAI-compatible client for a call site.
- `prompts/` (inside the package, loaded via `importlib.resources`): `interviewer.system.md`, `levels.yaml`; later `observer.system.md`, `scoring.system.md`.
- `records.py`: agent → API records (`SessionRecords`), posted to `POST /api/internal/sessions/{id}/records` (Bearer `AGENT_API_TOKEN`).
- `scripts/export_schema.py`: exports JSON Schema → `apps/web/src/generated/` (via `npm run gen:types`).
- `scripts/bakeoff_llm.py`: replays `evals/conversations.yaml` against candidate interviewer models.

## The design graph (what the LLM "sees")

```jsonc
{
  "components": [
    { "id": "c1", "kind": "gateway", "label": "API Gateway",  "tags": ["rate limit 18K RPS"] },
    { "id": "c2", "kind": "service", "label": "Check-In Svc", "tags": ["stateless", "gRPC"] },
    { "id": "c3", "kind": "cache",   "label": "Geo Index",    "tags": ["Redis GEO", "5km TTL"] }
  ],
  "connections": [
    { "source": "c1", "target": "c2", "label": "HTTPS" },
    { "source": "c2", "target": "c3", "label": "GEOADD/GEOSEARCH" }
  ],
  "notes": ["Sharding key = geohash prefix"]
}
```

- `kind` is the React Flow node type chosen from the tool rail. A generic `box` kind covers anything else
  and is understood by its label. Free text is a `note` node.
- The agent renders the **delta** since the last revision the model saw ("+ added cache 'Geo Index';
  + edge Check-In Svc → Geo Index"), plus the full graph every K revisions to correct drift.
- Positions are ignored, so dragging nodes around never triggers the observer.

## Latency budget (voice-to-voice, target p50 ≤ 1.5 s)

| Stage | Budget |
|---|---|
| End-of-turn detection (VAD + turn model) | 300–500 ms |
| STT final transcript | streaming: ~100 ms; Whisper on Groq per utterance: measure (likely 200–400 ms) |
| LLM time-to-first-token | 200–500 ms on fast hosts (measure) |
| TTS first audio byte | 100–300 ms (Kokoro v0.3.0 on RTX 4080 Laptop: ~140 ms warm, ~325 ms on the first request of a session (with the framework's connection prewarm); each sentence comes back whole, not streamed) |
| Network/WebRTC | ~100 ms |

Observer and scoring calls are off the critical path.

## Data model (Postgres)

```
users(id, email unique, name, avatar_url, created_at)
user_identities(provider, subject, user_id)                                      PK(provider, subject)
interview_sessions(id, user_id, problem_id, level, status, created_at, started_at, ended_at, livekit_room)
transcript_segments(session_id, seq, speaker, text, interrupted, created_ms)    PK(session_id, seq)
board_revisions(session_id, rev, graph jsonb, layout jsonb, created_ms)         PK(session_id, rev)
observations(session_id, id, rev, priority, observation, suggested_question,
             rubric_dimension, created_ms, used_ms, used_how)                   PK(session_id, id)
llm_calls(session_id, request_id, call_site, provider, model, input_tokens, cached_input_tokens,
          output_tokens, ttft_ms, duration_ms, cancelled, cost_usd)               PK(session_id, request_id)
turn_latencies(session_id, seq, end_of_turn_ms, transcription_ms, llm_ttft_ms, tts_ttfb_ms,
               voice_to_voice_ms, interrupted, stt, llm, tts)                    PK(session_id, seq)
phase_events(session_id, seq, phase, event, reason, at_ms)                      PK(session_id, seq)
revealed_requirements(session_id, number, text, revealed_ms)                    PK(session_id, number)
debriefs(session_id, scores jsonb, summary jsonb, model, created_at)
```

`layout` (node positions) is kept for replay. `graph` is what the models saw.
`llm_calls` makes cost per session and per call site visible from day one.

## Failure modes to design for

- **Provider outage / rate limit**: secondary provider per call site in `llm_config.yaml`; one retry, then fail over.
- **STT/TTS failure**: fall back to text chat mode (captions + typed input) and tell the user.
- **Agent crash mid-session**: the API re-dispatches an agent to the same room, and the new agent rebuilds context from the DB.
- **Invalid JSON from the observer/scoring model**: Pydantic validation → one retry with the error → skip (observer) or mark failed (scoring).
- **Board spam**: debounce, plus semantic diff (positions ignored).
