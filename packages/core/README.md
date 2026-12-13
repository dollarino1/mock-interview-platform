# packages/core — shared Python

Single source of truth for contracts and LLM setup, imported by `apps/api` and `apps/agent`.

| Module | What |
|---|---|
| `problem.py`, `content.py` | `Problem` / `Rubric` models; loads and validates `content/` (all errors at once) |
| `graph.py`, `messages.py` | Design graph and browser ↔ agent data-channel messages (discriminated union on `type`) |
| `api_schema.py`, `dispatch.py` | Browser ↔ API request/response; API → agent dispatch metadata |
| `telemetry.py` | Agent → API records: per-call LLM usage, per-turn voice latency |
| `llm_config.yaml`, `llm.py` | Provider + model per call site, list prices, `cost_usd()`, OpenAI-compatible client factory |
| `prompts/`, `prompts.py` | Prompt templates and their rendering |
| `scripts/export_schema.py` | JSON Schema for TS type generation (`npm run gen:types` in `apps/web`) |
| `scripts/bakeoff_llm.py` | Interviewer-model bake-off over `evals/conversations.yaml` |
