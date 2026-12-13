# Tech stack

## Summary

| Concern | Choice | Notes |
|---|---|---|
| Server language | **Python 3.12+** everywhere (uv workspace) | One language for API, agent, shared models, prompts, evals |
| Frontend | **Vite + React + TypeScript + Tailwind**, built to static files | Node only at build time; FastAPI (or a CDN) serves `dist/` |
| Whiteboard | **React Flow (`@xyflow/react`, MIT)** | Matches the typed node/edge mock (DESIGN.md) |
| Voice transport | **LiveKit** (WebRTC) | Cloud or self-hosted; agent joins the room |
| Voice agent | **LiveKit Agents (Python)** | VAD, turn detection, barge-in, streaming pipeline |
| VAD / turn-taking | Silero VAD + LiveKit turn-detector | Both open models, run locally in the agent |
| LLM | **Open-weight models via OpenAI-compatible providers** (Groq, DeepSeek, …) | Per-call-site choice, see below |
| STT | Candidates: **Whisper on Groq** (open, cheap) vs Deepgram (streaming) | Decided by Phase 1 latency test |
| TTS | Candidates: **Kokoro** (open, self-hosted) vs Cartesia | Decided by Phase 1 latency/quality test |
| API | **FastAPI** + Pydantic v2 | |
| DB | **PostgreSQL**, SQLAlchemy 2.0 async + Alembic | JSONB for board graphs |
| Jobs | `debriefs` table as the job record, run in the API process (D10) | No queue or worker to run; Procrastinate when volume needs workers |
| Contracts | Pydantic → JSON Schema → generated TS types | Python is the single source of truth |
| Observability | OpenTelemetry (LiveKit Agents emits per-turn metrics) | Track latency + tokens + cost per session |

## Why this shape

- **Python on every server**: the agent must be Python (LiveKit Agents' most mature SDK). Putting the
  API in Python too means one set of Pydantic models for problems, rubric, design graph and debrief.
  It also means one prompts folder and one eval harness, used by both the live agent and the scoring job.
- **TS only in the browser**: the whiteboard and the WebRTC client are JS libraries, so some JS always reaches the
  browser. A typed React app is the most robust way to build a drag-heavy UI. It ships as static files,
  so there's no Node server to run.

## LLM strategy: cheap open models, chosen per call site by eval

All providers are called through the OpenAI-compatible API. The agent uses LiveKit's OpenAI plugin
pointed at the provider; the API's scoring job uses the `openai` Python SDK with `base_url`. Switching
provider or model is a config change in `packages/core/llm_config.yaml`:

```yaml
interviewer: { provider: groq,     model: openai/gpt-oss-120b, reasoning_effort: low }
observer:    { provider: groq,     model: openai/gpt-oss-120b, reasoning_effort: medium }
scoring:     { provider: deepseek, model: deepseek-v4-pro }
```

Each provider also lists **prices** per model; config validation refuses a call-site model without one.

| Call site | Calls / 45-min session | What matters | Starting candidates |
|---|---|---|---|
| Interviewer (live turns) | ~80 | **Time-to-first-token**, persona/level discipline, not leaking answers | Groq-hosted open models (very fast inference); Cerebras as alternative |
| Board Observer | ~40 | Judgment on design relevance, said-vs-drawn contradictions | Same as interviewer; a larger open model if it misses eval scenarios |
| Debrief scoring | 1 | Calibrated, evidence-cited judgment. Latency doesn't matter | DeepSeek reasoning model (strong and cheap) |

Cost: open models on these providers should put LLM spend at **cents per session**. Phase 1 logs real
tokens × current prices per call site. Don't trust estimates until then. STT/TTS will probably
cost more than the LLM, which is why open STT/TTS candidates are in the Phase 1 test.

Things to handle with open models:
- **Structured output**: JSON-mode support and quality vary by provider/model. Always validate with
  Pydantic and retry once with the validation error.
- **Instruction discipline**: smaller models are more likely to over-help (give the design away) or ramble.
  The eval set has explicit "didn't leak the answer" and "≤ 3 sentences" checks.
- **Data handling**: DeepSeek's first-party API processes data in China. Interview transcripts are user data,
  so check this against your privacy policy. The same open weights are also served by US/EU hosts
  (Groq, Together, Fireworks…), which is the fallback if that's a concern.
- **Rate limits**: free/low tiers can be hit by a single live session. Load-test before launch.
- **Fallback**: per call site `fallbacks` in `llm_config.yaml` (e.g. Groq → Together). Outages, timeouts and 429s
  fail over; other 4xx don't. The interviewer uses LiveKit's `FallbackAdapter` (3 s to first token); observer and
  scoring walk the route in `structured_call`. Costs are logged against whichever provider answered.

Premium closed models (Anthropic, OpenAI, Google) stay out of the default config. They're only worth
considering for scoring if no open model reaches the eval bar there.

## Decision log

| # | Decision | Status |
|---|---|---|
| D1 | Agent joins the LiveKit room; board updates over LiveKit text streams (topic `kai.data`) | Accepted (Phase 2) |
| D2 | Whiteboard is React Flow; the LLM sees typed graph state (no screenshots) | Accepted (from mock) |
| D3 | Observer is a separate async LLM call feeding a queue; the interviewer decides when to speak | **Accepted** (Phase 2 eval 5/5, 2026-12-13) |
| D4 | Problems and rubrics are versioned YAML in-repo | Proposed |
| D5 | Python on all servers (FastAPI API + agent), shared `packages/core` | **Accepted** |
| D6 | Frontend: Vite + React + TS, static build; Node only at build time | **Accepted** |
| D7 | LLMs: open-weight models via cheap OpenAI-compatible providers; model per call site picked by eval | **Accepted** (models TBD in Phase 1–2) |
| D8 | STT/TTS: open (Groq Whisper, Kokoro) vs commercial (Deepgram, Cartesia) | Open, decided by the Phase 1 test |
| D9 | Starting models: `openai/gpt-oss-120b` on Groq (interviewer, observer, and scoring at high effort since 2026-12-13; `deepseek-v4-pro` was the scoring plan) | Interviewer + observer **confirmed by text evals** (2026-12-13); voice p50 still to measure |
| D10 | Scoring jobs: the `debriefs` row is the job record (pending → running → done/failed), run in-process by the API, resumed on startup. One job type, about one per interview, latency irrelevant: a queue + worker (Procrastinate) adds a process and a schema for nothing yet | Accepted (2026-12-13) |

**D9 notes (2026-12-07).** The Phase 0 placeholders were stale. Groq now lists
`llama-3.3-70b-versatile` without a public price, and DeepSeek has retired `deepseek-reasoner`. gpt-oss-120b
is $0.33 / $0.71 per 1M tokens on Groq; gpt-oss-20b ($0.17 / $0.36) is the cheaper challenger. Both are
reasoning models: the interviewer runs at `reasoning_effort: low`, because hidden reasoning tokens are dead air
before the first spoken word. The bake-off measures time to first *content* token, not first token.
DeepSeek prices are logged at the peak rate (off-peak is half), so session cost is an upper bound.

**D9 results (2026-12-13), Groq free tier.** Text bake-off over `evals/conversations.yaml`
(`reasoning_effort: low`, rate-limit waits excluded from latency):

| model | turns ok | errors | first content token p50 / p90 | words/reply | cost |
|---|---|---|---|---|---|
| gpt-oss-120b | 23 | 0 | 309 / 650 ms | 34 | $0.0098 |
| gpt-oss-20b | 14 | 2 | 427 / 736 ms | 25 | $0.0031 |

gpt-oss-20b is rejected for the interviewer: it sometimes calls a tool that was never offered (Groq returns
"Tool choice is none, but model called a tool"), which kills the turn, and it was not faster. The observer on
gpt-oss-120b passes all 5 board scenarios in 5/5 runs for about $0.013 per eval run. The free tier's 8k
tokens/min is too low for a live session (one bake-off hit 21 rate-limit waits), so production needs a paid tier.
