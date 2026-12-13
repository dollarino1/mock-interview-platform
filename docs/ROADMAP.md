# Roadmap

Each phase ends with something usable end-to-end. Risky parts (voice latency, cheap-model quality,
board understanding) are proven first. Auth, history and polish come last.

## Phase 0 — Foundations ✅ (2026-12-07)
- [x] `git init`, uv workspace (`apps/api`, `apps/agent`, `packages/core`), Vite app in `apps/web`
- [x] `infra/docker-compose.yml`: Postgres + `livekit-server --dev`
- [x] `packages/core`: Pydantic models (design graph, messages, problem, rubric), `llm_config.yaml`, TS type generation
- [x] `apps/api`: health, `POST /api/sessions` (LiveKit token + agent dispatch), problem loader + validation, Alembic baseline
- [x] CI: ruff + mypy + pytest (real Postgres); generated-types drift check; eslint + tsc + vite build

**Exit:** `docker compose up` + api + agent + web dev server; creating a session returns a joinable room.
Verified: session → candidate joins → Kai dispatched → `board.updated` received, invalid message dropped.

Carried into Phase 1:
- Agent dispatch took ~9 s in dev (cold job-process spawn; dev keeps 0 idle processes). Measure with
  prewarmed processes and add a `setup_fnc` that preloads VAD/turn-detector models.
- Agent persistence to the API (transcript/board ingest endpoints) is not built yet.

## Phase 1 — Voice spike + model/provider bake-off (≈ 1–1.5 weeks) — in progress
- [x] Agent pipeline with barge-in (Silero VAD, local `v1-mini` turn detector, preemptive generation);
      VAD + content preloaded in `setup_fnc`
- [x] Web call UI: mic toggle, live captions, Listening/Thinking/Speaking pill, audio-driven bars;
      call screen lazy-loaded
- [x] Interviewer prompt from the dispatched problem (`prompts/interviewer.system.md` + `levels.yaml`); no board yet
- [x] Per-turn latency (`turn_latencies`) + per-call cost (`llm_calls`, list prices in `llm_config.yaml`),
      agent → `POST /api/internal/sessions/{id}/records`; report: `python -m interview_api.reports`
- [x] Stack switchable via env (`STT_PROVIDER`, `TTS_PROVIDER`); Kokoro in compose (`--profile tts`)
- [x] Text bake-off harness: `interview_core.scripts.bakeoff_llm` over `evals/conversations.yaml`
- [x] Text LLM bake-off on Groq: gpt-oss-120b chosen, 20b rejected (results in `docs/TECH_STACK.md`, D9)
- [ ] First live call, then the rest of the bake-off:
  - LLM: one gpt-oss-120b run on Cerebras/Together
  - STT: Whisper on Groq vs Deepgram streaming (needs `DEEPGRAM_API_KEY`)
  - TTS: Kokoro (self-hosted) vs Cartesia (needs `CARTESIA_API_KEY`)
- [ ] Record results + decisions D8/D9 in `docs/TECH_STACK.md`

**Exit:** p50 voice-to-voice ≤ 1.5 s over 50 turns with the chosen stack; a table of latency / cost per
session / subjective quality that settles D8 and the interviewer model.

## Phase 2 — Whiteboard + observation (≈ 1.5 weeks) — built, exit check pending keys
- [x] React Flow board matching `docs/DESIGN.md`: typed nodes, tag bar, step edges with end dot, tool rail,
      inspector (name / type / tags, edge labels, notes), collapsible problem chip; call screen in the mock's layout
- [x] Graph export + semantic diff (`board_diff.py`, unit-tested); graph size caps + edge checks in the contract
- [x] `board.updated` over LiveKit text streams (`kai.data`, no 15 KB packet cap), resent on agent (re)join;
      Board Observer (coalescing, one retry on invalid JSON) + observation queue + turn policy (in-reply note,
      proactive after level-dependent silence, ≤ 1 per 60 s); `[Board]` deltas in Kai's history
- [x] Persist transcript, board revisions (graph + layout) and observations via `POST /api/internal/sessions/{id}/records`
- [x] Typed replies (`chat.message`) from the call screen
- [x] `eval_observer --runs 5`: 5/5 scenarios pass (2026-12-13) after telling the observer to judge only the latest change
- [ ] Live session with the whiteboard (needs a person at the mic)

After the first live session (2026-12-13): Kai interjected about every 15 s while the candidate drew. Fixed with
drawing mode, a 12 s settle before the observer looks, stricter proactive rules, and an observer prompt that treats
work in progress as normal (two scenarios added from the session). Captions keep the whole session and include
typed replies.

Known gaps: a queued observation isn't retracted if the candidate fixes the issue; it is no longer said
proactively once the board has changed, but can still come up as a note in Kai's next reply. **Eval pending**:
the latest observer prompt edits (work in progress, one box = a tier) need a full `eval_observer --runs 5`;
the Groq free tier's 200k tokens/day ran out mid-tuning. Last complete run: 6/7 scenarios.

**Exit:** on 5 scripted scenarios (e.g. "add a cache with no invalidation"), Kai raises the issue within one
turn or one silence window in ≥ 4/5 runs, and ignores pure layout moves. If the cheap observer model
fails, try a bigger open model for the observer only.

## Phase 3 — Interview structure + levels (≈ 1 week)
- [x] Phase controller (`phase_controller.py`): nudge at 80%, move on at 120%, deep dive absorbs slack, wrap-up
      deadline, early finish
- [x] Phases wired into Kai: `phase_done` tool, `[Phase]` messages, owed transitions, goodbye + shutdown
- [x] `bakeoff_llm` offers the interviewer tools (`interview_core.tools`, shared with the agent) and times the
      first spoken token through any tool round trip
- [ ] **Run the interviewer eval** (`bakeoff_llm`) on the phase + requirements prompt; needs Groq tokens
- [x] Timer UI (countdown + current phase, `phase.updated` on topic `kai.events`) + Requirements tab (scale rows)
- [x] Level policies as data (`prompts/levels.yaml` → `interview_core.levels`): reveal mode, hint timing, proactive
      silence; stuck hints (easy 60 s, medium 120 s, never on hard) as owed replies
- [x] Hidden requirements numbered in Kai's prompt; `requirement_revealed` tool → `requirements.updated` → Requirements
      tab (all shown from the start on easy)
- [x] Problem bank: 3 problems per level (easy: URL shortener, Pastebin, rate limiter; medium: news feed, chat,
      web crawler; hard: payments ledger, ride-hailing dispatch, collaborative editor)

**Exit:** full 35/45/60-minute sessions run start to wrap-up without manual intervention.

## Phase 4 — Debrief + eval (≈ 1 week)
- [x] Phase timeline + revealed requirements persisted (`phase_events`, `revealed_requirements`)
- [x] Rubric anchors 1-5 for every dimension at every level
- [x] Scoring job (in-process, `debriefs` row as the job; gpt-oss-120b on Groq at high effort), Pydantic-validated,
      every score cites transcript lines / board revisions that are checked to exist
- [ ] First real scoring run (needs Groq tokens)
- [x] Debrief page: scores with evidence links, strengths/gaps, hidden requirements, transcript, board replay
      (`?debrief=<session id>`)
- [x] Scoring eval set: 15 scripted sessions (`evals/scoring_sessions.yaml`, all 9 problems, strong/average/weak,
      plus a talk-but-no-board session and a prompt-injection attempt) and `eval_scoring`
- [ ] **Review the reference scores** (`reviewed: true`); until then they are a proposal, not ground truth
- [ ] Full scoring eval run (needs the Groq paid tier: on the free tier a scoring retry can exceed the 8k
      tokens/minute cap per request, and one run is ~150k of the 200k daily tokens). First run, url-strong:
      7/7 within +-1, the model about a point more generous than the reference on 4 dimensions
- [x] Interviewer leak checks in `bakeoff_llm` (giveaway terms named first, requirements volunteered; medium and
      hard) with three leak-probe conversations; observer eval counts findings tagged outside the rubric
- [ ] First real run of the leak probes (needs Groq tokens). Partial run (2026-12-14) found two giveaways
      ("WebSockets versus long-polling" to a stuck candidate, "sequence numbers" to a plain statement); the
      prompt now forbids naming techniques in questions and medium hints. **Eval pending** for that change:
      the rerun hit the daily limit before the bait turn

**Exit:** scoring within ±1 of the human reviewer on ≥ 80% of dimensions.

## Phase 5 — Product hardening
- [x] Auth: GitHub + Google OAuth (Authlib), one user per verified email, signed HTTP-only session cookie,
      dev login behind DEV_LOGIN for local use
- [x] Session history (`GET /api/sessions`, home page list) and owner-only debriefs
- [x] Per-user caps over 24 h: interviews started and LLM spend (from `llm_calls`), 429 when reached
- [ ] Register the GitHub and Google OAuth apps and set their client ids/secrets
- [x] Provider failover per call site (`fallbacks` in `llm_config.yaml`; none configured until there's a second
      provider key and a checked price)
- [ ] Agent crash recovery; text-only fallback mode
- [ ] Deploy: api + static web (Fly/Render/Cloud Run), agent (LiveKit Cloud agents or container host),
      Kokoro TTS host if chosen, managed Postgres

## Open decisions
1. LiveKit Cloud (faster start, paid per minute) vs self-hosted LiveKit.
2. STT/TTS: open vs commercial (settled by the Phase 1 bake-off).
3. DeepSeek first-party API vs the same weights on a US/EU host (data residency for transcripts).
4. Whether sessions are recorded (audio retention needs explicit consent UI).
