# Architecture

## Overview

```
 Browser (apps/web, static)                 LiveKit (SFU, WebRTC)              apps/agent (Python)
┌─────────────────────────┐   audio   ┌──────────────────────┐  audio   ┌──────────────────────────────┐
│ Mic / speaker           │◄────────► │  Room per session    │◄───────► │ Silero VAD + turn detector   │
│ React Flow whiteboard   │           │                      │          │ STT (Groq Whisper / Deepgram)│
│  └ state ─► graph       │──data────►│  data channel        │──data───►│ Interviewer LLM (Groq)       │
│ Transcript / captions   │◄──data────│  (board, captions,   │◄──data───│ TTS (Kokoro / Cartesia)      │
└──────────┬──────────────┘           │   phase, timer)      │          │ Board Observer (async LLM)   │
           │ REST                     └──────────────────────┘          └──────────────┬───────────────┘
           ▼                                                                            │ REST
┌─────────────────────────────────────────────────────────────────────────────────────▼─────────────┐
│ apps/api (FastAPI): sessions · problem bank · LiveKit token minting + agent dispatch ·              │
│   transcript/board persistence · scoring job (Procrastinate → DeepSeek) · debrief API · serves web  │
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
  monotonically increasing `rev`.
- Message/graph TS types are generated from `packages/core` JSON Schema.

### apps/agent (Python, LiveKit Agents)
- **Voice pipeline**: Silero VAD → turn detector → STT → Interviewer LLM → TTS, LLM output streamed
  sentence by sentence into TTS.
- **Interviewer LLM**: fast open model (e.g. on Groq). Its context is a stable system prompt (persona + level policy +
  problem + hidden rubric) followed by the conversation, with board deltas appended as context on the next turn.
- **Board Observer**: an async task that runs on each `board.updated`. It diffs the graph against the last observed
  revision and asks the LLM (JSON, Pydantic-validated) for `{notable, observation, suggested_question, priority}`.
  Notable observations go into an **observation queue**. They are never spoken directly.
- **Turn policy**: a queued observation is raised either (a) inside the next normal reply, or (b) proactively,
  if the user has been silent ≥ N s (level-dependent) and priority is high. It never interrupts the user.
- **Phase controller**: a deterministic state machine (`intro → requirements → estimation → high_level →
  deep_dive → wrap_up`) driven by the timer and by LLM-reported phase signals.
- Streams transcript segments and board revisions to the API (batched, idempotent by `(session_id, seq)`).

### apps/api (FastAPI)
- Owns Postgres (SQLAlchemy 2.0 async, Alembic).
- Mints LiveKit access tokens and dispatches the agent to the room.
- Serves problems/rubrics from `content/` (validated by `packages/core` models at startup).
- On session end, enqueues a **scoring job** (Procrastinate): reasoning model over the full transcript,
  board history and rubric, JSON output validated against the `Debrief` model.
- Serves `apps/web/dist` as static files (or put a CDN in front later).

### packages/core
- Pydantic models: `DesignGraph`, data-channel messages (discriminated union on `type`), `Problem`, `Rubric`, `Debrief`.
- `llm_config.yaml` + a small factory that returns an OpenAI-compatible client for a call site.
- `prompts/` (inside the package, loaded via `importlib.resources`): `interviewer.system.md`, `levels.yaml`; later `observer.system.md`, `scoring.system.md`.
- `telemetry.py`: agent → API records (`LLMCall`, `TurnLatency`), posted to `POST /api/internal/sessions/{id}/telemetry` (Bearer `AGENT_API_TOKEN`).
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
users(id, email, created_at)
sessions(id, user_id, problem_id, level, status, started_at, ended_at, livekit_room)
transcript_segments(session_id, seq, speaker, text, started_ms, ended_ms)      PK(session_id, seq)
board_revisions(session_id, rev, graph jsonb, scene jsonb, created_ms)          PK(session_id, rev)
observations(session_id, id, rev, text, priority, spoken_at)
llm_calls(session_id, request_id, call_site, provider, model, input_tokens, cached_input_tokens,
          output_tokens, ttft_ms, duration_ms, cancelled, cost_usd)               PK(session_id, request_id)
turn_latencies(session_id, seq, end_of_turn_ms, transcription_ms, llm_ttft_ms, tts_ttfb_ms,
               voice_to_voice_ms, interrupted, stt, llm, tts)                    PK(session_id, seq)
debriefs(session_id, scores jsonb, summary jsonb, model, created_at)
```

`scene` (React Flow state incl. positions) is kept for replay. `graph` is what the models saw.
`llm_calls` makes cost per session and per call site visible from day one.

## Failure modes to design for

- **Provider outage / rate limit**: secondary provider per call site in `llm_config.yaml`; one retry, then fail over.
- **STT/TTS failure**: fall back to text chat mode (captions + typed input) and tell the user.
- **Agent crash mid-session**: the API re-dispatches an agent to the same room, and the new agent rebuilds context from the DB.
- **Invalid JSON from the observer/scoring model**: Pydantic validation → one retry with the error → skip (observer) or mark failed (scoring).
- **Board spam**: debounce, plus semantic diff (positions ignored).
