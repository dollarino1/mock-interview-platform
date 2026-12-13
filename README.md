# Mock Interview Platform — AI System Design Interviewer

Practice system design interviews out loud with an AI interviewer ("Kai") that **talks with you
in real time, watches your whiteboard as you draw, and asks follow-up questions** about what it sees.

## What it does

- **Voice conversation.** Speak naturally. Kai answers by voice, and you can interrupt it mid-sentence.
- **Live whiteboard.** Build your architecture from typed blocks (Service, Cache, Database, Queue…)
  and connectors. Kai reads the board as a graph and comments on it.
- **Three levels.** Easy / Medium / Hard change the problem, scale, time limit, how strict the
  interviewer is, and the hint policy.
- **Scored debrief.** A rubric-based report after the session, with transcript and board replay.
- **Cheap to run.** Open-weight models via low-cost providers (Groq, DeepSeek, …), picked per task by eval.

## Repository layout

Python on every server; TypeScript only in the browser (built to static files, no Node in production).

```
.
├── apps/
│   ├── web/      Vite + React + TS: React Flow whiteboard, call UI, transcript, debrief → static build
│   ├── api/      FastAPI: sessions, problem bank, LiveKit tokens, persistence, scoring jobs; serves web build
│   └── agent/    LiveKit Agents: VAD → STT → LLM → TTS, board observer
├── packages/
│   └── core/     Shared Python: Pydantic models (design graph, problem, rubric, debrief),
│                 LLM provider config, prompts
├── content/
│   ├── problems/ Problem bank by level (YAML)
│   └── rubrics/  Scoring rubrics
├── infra/        docker-compose for local dev (Postgres, LiveKit server)
└── docs/         Product, architecture, tech stack, interviewer, design, roadmap
                  design/reference-mock.html = UI reference
```

## Docs

| Doc | What's in it |
|---|---|
| [docs/PRODUCT.md](docs/PRODUCT.md) | Scope, user flow, levels, non-goals |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, data flows, latency budget, data model |
| [docs/TECH_STACK.md](docs/TECH_STACK.md) | Technologies, model/provider strategy, decision log |
| [docs/INTERVIEWER.md](docs/INTERVIEWER.md) | AI interviewer behaviour: phases, board observation, levels, rubric |
| [docs/DESIGN.md](docs/DESIGN.md) | UI spec mapped from the reference mock |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Phased delivery plan with exit criteria |

## Getting started

Requires: Docker, [uv](https://docs.astral.sh/uv/), Node 22+ (build tool for the web app only).
For voice: a free [Groq API key](https://console.groq.com/keys) in `.env` (speech-to-text + interviewer LLM).
TTS runs locally (Kokoro).

```sh
cp .env.example .env                                  # then set GROQ_API_KEY
docker compose -f infra/docker-compose.yml up -d     # Postgres (:5433) + LiveKit (:7880)
docker compose -f infra/docker-compose.yml --profile tts up -d   # Kokoro TTS (:8880); tts-cpu without a GPU
uv sync --all-packages
uv run alembic -c apps/api/alembic.ini upgrade head
uv run python -m interview_agent.main download-files # VAD + turn-detector weights (once)

# three terminals
uv run uvicorn --factory interview_api.main:create_app --port 8010 --reload
uv run python -m interview_agent.main dev
cd apps/web && npm install && npm run dev            # http://localhost:5173
```

Bake-off: `uv run python -m interview_api.reports` (voice latency + cost per stack, from real calls),
`uv run --env-file .env python -m interview_core.scripts.bakeoff_llm --model groq:openai/gpt-oss-120b --model groq:openai/gpt-oss-20b`.

Checks: `uv run pytest -q`, `uv run ruff check .`, `uv run mypy packages/core/src apps/api/src apps/agent/src`,
`cd apps/web && npm run lint && npm run build`.

## Status

Phase 0 (foundations) done. Phase 1 (voice) is built and waiting on a Groq key for the first live call and the bake-off. See [docs/ROADMAP.md](docs/ROADMAP.md).
