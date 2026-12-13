# apps/agent — LiveKit Agents (Python)

Joins the session's LiveKit room as the interviewer "Kai" when the candidate joins (dispatch rides
on the candidate's token; see `apps/api/src/interview_api/livekit_tokens.py`).

```sh
uv run python -m interview_agent.main dev      # from repo root, with .env loaded
```

- Phase 0: validates dispatch metadata + incoming browser messages.
- Phase 1: Silero VAD → turn detector → STT → interviewer LLM (streaming) → TTS.
  Provider/model per call site comes from `packages/core` (`llm_config.yaml`).
- Phase 2: board tracking (`board.py`), Board Observer (`observer_runner.py`), observation queue + turn policy
  (`observations.py`), board context and observer notes in Kai's replies (`interviewer.py`), session records to
  the API (`recorder.py`).
