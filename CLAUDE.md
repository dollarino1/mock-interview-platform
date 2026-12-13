# CLAUDE.md — project guide

AI system design mock interviewer: real-time voice + live whiteboard + 3 difficulty levels.
Read `docs/ARCHITECTURE.md` before changing anything that crosses app boundaries.

## Apps and languages

Python on every server. TypeScript only for the browser bundle (Node is a build tool, never a runtime in prod).

| Path | Language | Owns |
|---|---|---|
| `apps/web` | TypeScript (Vite, React, React Flow) | UI, whiteboard, LiveKit client. Builds to static files |
| `apps/api` | Python (FastAPI) | Sessions, problem bank, LiveKit tokens, persistence, scoring jobs, serves `apps/web/dist` |
| `apps/agent` | Python (LiveKit Agents) | Voice pipeline, interviewer + board observer LLM calls |
| `packages/core` | Python | Pydantic models, LLM provider config, prompts. Imported by api and agent |

Python workspace is managed with **uv** (one lockfile, `packages/core` as a workspace member).

## Contracts (single source of truth = Python)

- **Design graph** and browser ↔ agent messages (LiveKit text streams: browser → agent on `kai.data`, agent → browser on `kai.events`): Pydantic models in `packages/core`. TS types in
  `apps/web/src/generated/` are **generated** from their JSON Schema. Never hand-edit them; regenerate.
  Messages carry a `v` field: add fields, don't rename.
- **Problem / rubric YAML** (`content/`): validated against `packages/core` models at api and agent startup.

## LLM conventions

- Providers are OpenAI-compatible (Groq, DeepSeek, …). Model per call site lives in config
  (`packages/core`), never hard-coded at call sites. Decisions in `docs/TECH_STACK.md`.
- Every structured output is validated with Pydantic. On validation failure retry once with the error, then fail loudly.
  Exception: background calls that must never disturb the live call (the Board Observer) log a warning and
  skip that revision instead of raising.
- Prompts are files in `packages/core/src/interview_core/prompts/` (rendered by `prompts.py` with `string.Template`), not inline strings.
- Every call-site model needs a list price in `llm_config.yaml` (config validation enforces it): cost per session is logged from day one.
- Board updates are appended to the conversation, never edited into the system prompt (keeps provider prompt caching effective).
- Any prompt or model change must be run against the eval set (Phase 4) before merging.

## Python conventions

- Python 3.12+, `ruff` (lint + format), `mypy` (strict on `packages/core`). mypy, not pyright:
  the pyright PyPI package shells out to Node, and the server side is Node-free.
- Async all the way in api/agent. One shared `httpx.AsyncClient`/`AsyncOpenAI` per process, closed on shutdown (FastAPI lifespan).
- Pydantic v2 models at every boundary. No bare `dict` payloads crossing modules.
- SQLAlchemy 2.0 async + Alembic migrations. Sessions are scoped per request, never global.

## Commands (from repo root)

```sh
docker compose -f infra/docker-compose.yml up -d          # Postgres :5433, LiveKit :7880
uv sync --all-packages
uv run alembic -c apps/api/alembic.ini upgrade head
uv run uvicorn --factory interview_api.main:create_app --port 8010 --reload
uv run python -m interview_agent.main dev
cd apps/web && npm run dev                                  # :5173, proxies /api → :8010
uv run pytest -q                                            # DB tests skip without Postgres (fail in CI)
uv run ruff check . && uv run ruff format --check . && uv run mypy packages/core/src apps/api/src apps/agent/src
cd apps/web && npm run gen:types                            # after changing any contract in packages/core
docker compose -f infra/docker-compose.yml --profile tts up -d   # Kokoro TTS :8880 (GPU; tts-cpu without)
uv run python -m interview_agent.main download-files       # once: VAD + turn-detector weights
uv run python -m interview_api.reports                     # bake-off table: latency + cost per stack
uv run --env-file .env python -m interview_core.scripts.bakeoff_llm --model groq:openai/gpt-oss-120b
uv run --env-file .env python -m interview_core.scripts.eval_observer --runs 5   # Phase 2 exit check
uv run --env-file .env python -m interview_core.scripts.eval_scoring            # Phase 4 exit check (~150k tokens)
```

Ports avoid common clashes on the dev machine: Postgres on 5433, API on 8010.

## TypeScript conventions (apps/web)

- No `any`. Discriminated unions on `type` / `kind` (generated from Pydantic).
- Visual spec: `docs/DESIGN.md` + `docs/design/reference-mock.html`.
