# apps/api — FastAPI

Sessions, problem bank, LiveKit token minting + agent dispatch, transcript/board persistence,
scoring jobs, debrief API. Serves `apps/web/dist` as static files.

Planned layout:
```
src/api/
  main.py            app + lifespan (DB engine, shared HTTP/LLM clients, closed on shutdown)
  routes/            sessions.py, problems.py, debriefs.py, internal.py (agent → api ingest)
  livekit.py         token minting, agent dispatch
  jobs/scoring.py    Procrastinate task → scoring model → Debrief
  db/                SQLAlchemy 2.0 async models + session dependency
migrations/          Alembic
```
Models, prompts and LLM config come from `packages/core`.
