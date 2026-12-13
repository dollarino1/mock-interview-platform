# packages/core — shared Python

Single source of truth for contracts and LLM setup, imported by `apps/api` and `apps/agent`.

| Module | What |
|---|---|
| `problem.py`, `content.py` | `Problem` / `Rubric` models; loads and validates `content/` (all errors at once) |
| `graph.py`, `messages.py` | Design graph (size caps, edge checks) and browser → agent messages (discriminated union on `type`, text-stream topic `kai.data`) |
| `board_diff.py` | Semantic graph diff (moves ignored) and text renderings for prompts |
| `observer.py` | Board Observer output model, prompts, validated call with one retry |
| `api_schema.py`, `dispatch.py` | Browser ↔ API request/response; API → agent dispatch metadata |
| `records.py` | Agent → API records: transcript, board revisions, observations, LLM usage, turn latency |
| `llm_config.yaml`, `llm.py` | Provider + model per call site, list prices, `cost_usd()`, OpenAI-compatible client factory |
| `prompts/`, `prompts.py` | Prompt templates and their rendering |
| `scripts/export_schema.py` | JSON Schema for TS type generation (`npm run gen:types` in `apps/web`) |
| `scripts/bakeoff_llm.py` | Interviewer-model bake-off over `evals/conversations.yaml` |
| `scripts/eval_observer.py` | Observer eval over `evals/board_scenarios.yaml` (Phase 2 exit check) |
