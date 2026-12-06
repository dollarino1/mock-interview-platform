# packages/core — shared Python

Single source of truth for contracts and LLM setup, imported by `apps/api` and `apps/agent`.

- `models/`: Pydantic v2 — `DesignGraph`, data-channel messages (discriminated union on `type`),
  `Problem`, `Rubric`, `Debrief`.
- `llm_config.yaml` + `llm.py`: per-call-site provider/model, returns an OpenAI-compatible client
  (Groq, DeepSeek, …) with a fallback provider.
- `prompts/`: `interviewer.system.md`, `observer.system.md`, `scoring.system.md`.
- `graph_diff.py`: semantic diff between design-graph revisions (positions ignored).
- `scripts/gen_ts_types.py`: JSON Schema → `apps/web/src/generated/`.
