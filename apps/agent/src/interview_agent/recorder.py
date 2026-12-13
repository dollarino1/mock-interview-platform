"""Records the session (transcript, board revisions, observations, LLM usage, turn latency) and
ships it to the API.

Records are buffered and sent every few seconds, never on the audio path. A failed send keeps the
records for the next attempt; the API upserts on natural keys, so resending is safe.
"""

import asyncio
import contextlib
import logging
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Literal

import httpx
from interview_core.llm import CallSite, LLMCall
from interview_core.messages import BoardUpdated
from interview_core.observer import TranscriptLine
from interview_core.records import (
    BoardRevision,
    ObservationRecord,
    PhaseRecord,
    RequirementRecord,
    SessionRecords,
    SessionState,
    TranscriptSegment,
    TurnLatency,
)
from livekit.agents import ConversationItemAddedEvent, MetricsCollectedEvent, llm
from livekit.agents.metrics import LLMMetrics

from interview_agent.observations import Queued
from interview_agent.phase_director import TimelineEntry

log = logging.getLogger("interview_agent.recorder")

FLUSH_INTERVAL_S = 5.0
MAX_PENDING = 500  # per record type; beyond this (API down for long) drop the oldest
MAX_PENDING_BOARD = 100  # = SessionRecords limits for the bulky types
MAX_PENDING_PHASES = 50  # = SessionRecords limits for phases and requirements
RECENT_TRANSCRIPT_S = 120.0


@dataclass(frozen=True)
class Stack:
    stt: str
    llm_provider: str
    llm_model: str
    tts: str


def _ms(seconds: float | None) -> float | None:
    return None if seconds is None or seconds < 0 else seconds * 1000


@dataclass
class _Pending:
    llm_calls: list[LLMCall] = field(default_factory=list)
    turns: list[TurnLatency] = field(default_factory=list)
    transcript: list[TranscriptSegment] = field(default_factory=list)
    board_revisions: list[BoardRevision] = field(default_factory=list)
    observations: dict[uuid.UUID, ObservationRecord] = field(default_factory=dict)
    phases: list[PhaseRecord] = field(default_factory=list)
    requirements: list[RequirementRecord] = field(default_factory=list)

    def batch(self) -> SessionRecords:
        return SessionRecords(
            llm_calls=self.llm_calls[-MAX_PENDING:],
            turns=self.turns[-MAX_PENDING:],
            transcript=self.transcript[-MAX_PENDING:],
            board_revisions=self.board_revisions[-MAX_PENDING_BOARD:],
            observations=list(self.observations.values())[-MAX_PENDING_BOARD:],
            phases=self.phases[-MAX_PENDING_PHASES:],
            requirements=self.requirements[-MAX_PENDING_PHASES:],
        )

    def merge_older(self, older: "_Pending") -> None:
        """Put a failed batch back in front of whatever arrived while it was in flight."""
        self.llm_calls = (older.llm_calls + self.llm_calls)[-MAX_PENDING:]
        self.turns = (older.turns + self.turns)[-MAX_PENDING:]
        self.transcript = (older.transcript + self.transcript)[-MAX_PENDING:]
        self.board_revisions = (older.board_revisions + self.board_revisions)[-MAX_PENDING_BOARD:]
        # A newer version of the same observation (now marked used) wins over the failed one.
        self.observations = {**older.observations, **self.observations}
        self.phases = (older.phases + self.phases)[-MAX_PENDING_PHASES:]
        self.requirements = (older.requirements + self.requirements)[-MAX_PENDING_PHASES:]


class SessionRecorder:
    def __init__(
        self,
        *,
        api_url: str,
        token: str,
        session_id: uuid.UUID,
        stack: Stack,
        transport: httpx.AsyncBaseTransport | None = None,  # tests inject httpx.MockTransport
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=api_url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=5.0,
            transport=transport,
        )
        self._path = f"/api/internal/sessions/{session_id}/records"
        self._finished_path = f"/api/internal/sessions/{session_id}/finished"
        self._state_path = f"/api/internal/sessions/{session_id}/state"
        self._stack = stack
        self._t0 = time.monotonic()
        self._pending = _Pending()
        self._turn_seq = 0
        self._transcript_seq = 0
        self._phase_seq = 0
        self._user_metrics: llm.MetricsReport | None = None
        self._recent: deque[tuple[float, TranscriptLine]] = deque()
        self._task: asyncio.Task[None] | None = None

    def now_ms(self) -> int:
        return self.ms_at(time.monotonic())

    def ms_at(self, t: float) -> int:
        """Session milliseconds for a monotonic time (clamped at 0: times before the recorder)."""
        return max(0, int((t - self._t0) * 1000))

    # --- session event handlers (sync: called from the session's event emitter) ---

    def on_metrics(self, ev: MetricsCollectedEvent) -> None:
        m = ev.metrics
        if not isinstance(m, LLMMetrics):
            return
        meta_model = m.metadata.model_name if m.metadata else None
        self._pending.llm_calls.append(
            LLMCall(
                request_id=m.request_id or f"local-{uuid.uuid4()}",
                call_site=CallSite.INTERVIEWER,  # the only LLM the voice pipeline runs
                provider=self._stack.llm_provider,
                model=meta_model or self._stack.llm_model,
                input_tokens=m.prompt_tokens,
                cached_input_tokens=m.prompt_cached_tokens,
                output_tokens=m.completion_tokens,
                ttft_ms=_ms(m.ttft),
                duration_ms=m.duration * 1000,
                cancelled=m.cancelled,
            )
        )

    def on_item_added(self, ev: ConversationItemAddedEvent) -> None:
        item = ev.item
        if not isinstance(item, llm.ChatMessage) or item.role not in ("user", "assistant"):
            return
        self._add_transcript("candidate" if item.role == "user" else "kai", item)
        if item.role == "user":
            self._user_metrics = item.metrics
            return
        user, self._user_metrics = self._user_metrics or {}, None
        reply = item.metrics
        self._pending.turns.append(
            TurnLatency(
                seq=self._turn_seq,
                speech_id=item.id,
                end_of_turn_ms=_ms(user.get("end_of_turn_delay")),
                transcription_ms=_ms(user.get("transcription_delay")),
                llm_ttft_ms=_ms(reply.get("llm_node_ttft")),
                tts_ttfb_ms=_ms(reply.get("tts_node_ttfb")),
                # Framework-computed: user stopped speaking → agent audio started.
                voice_to_voice_ms=_ms(reply.get("e2e_latency")),
                interrupted=item.interrupted,
                stt=self._stack.stt,
                llm=f"{self._stack.llm_provider}/{self._stack.llm_model}",
                tts=self._stack.tts,
            )
        )
        self._turn_seq += 1

    def add_held_turn(self, item: llm.ChatMessage) -> None:
        """A candidate turn Kai chose not to answer (drawing mode). The framework doesn't emit
        conversation_item_added for skipped turns, so it is recorded here; no latency row, since
        there was no reply."""
        self._add_transcript("candidate", item)

    def _add_transcript(self, speaker: Literal["candidate", "kai"], item: llm.ChatMessage) -> None:
        text = (item.text_content or "").strip()
        if not text:
            return
        self._pending.transcript.append(
            TranscriptSegment(
                seq=self._transcript_seq,
                speaker=speaker,
                text=text,
                interrupted=item.interrupted,
                created_ms=self.now_ms(),
            )
        )
        self._transcript_seq += 1
        now = time.monotonic()
        self._recent.append((now, TranscriptLine(speaker, text)))
        while self._recent and now - self._recent[0][0] > RECENT_TRANSCRIPT_S:
            self._recent.popleft()

    # --- records from the board / observer ---

    def recent_transcript(self) -> list[TranscriptLine]:
        """The last ~2 minutes of conversation, for the observer's said-vs-drawn check."""
        return [line for _, line in self._recent]

    def add_llm_calls(self, calls: list[LLMCall]) -> None:
        self._pending.llm_calls.extend(calls)

    def add_board(self, msg: BoardUpdated) -> None:
        self._pending.board_revisions.append(
            BoardRevision(rev=msg.rev, graph=msg.graph, layout=msg.layout, created_ms=self.now_ms())
        )

    def add_observation(
        self, item: Queued, *, used: Literal["reply", "proactive"] | None = None
    ) -> None:
        o = item.observation
        self._pending.observations[item.id] = ObservationRecord(
            id=item.id,
            rev=item.rev,
            priority=o.priority,
            observation=o.observation,
            suggested_question=o.suggested_question,
            rubric_dimension=o.rubric_dimension,
            created_ms=max(0, int((item.queued_at - self._t0) * 1000)),
            used_ms=self.now_ms() if used else None,
            used_how=used,
        )

    def add_phase_events(self, entries: list[TimelineEntry]) -> None:
        for e in entries:
            self._pending.phases.append(
                PhaseRecord(
                    seq=self._phase_seq,
                    phase=e.phase,
                    event=e.event,
                    reason=e.reason,
                    at_ms=self.ms_at(e.at),
                )
            )
            self._phase_seq += 1

    def add_requirements(self, records: list[RequirementRecord]) -> None:
        self._pending.requirements.extend(records)

    # --- lifecycle ---

    def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="recorder-flush")

    async def fetch_state(self) -> SessionState:
        """A replacement agent's starting point: what the previous agent recorded."""
        res = await self._http.get(self._state_path)
        res.raise_for_status()
        return SessionState.model_validate_json(res.content)

    def resume(self, state: SessionState) -> None:
        """Continue the dropped agent's records: same session clock, sequence numbers carry on
        (a restarted seq would collide with saved rows and be dropped by the API)."""
        self._t0 = time.monotonic() - state.elapsed_ms / 1000
        self._transcript_seq = max((t.seq for t in state.transcript), default=-1) + 1
        self._phase_seq = max((p.seq for p in state.phases), default=-1) + 1
        self._turn_seq = state.next_turn_seq
        now = time.monotonic()
        for t in state.transcript[-20:]:  # the observer's said-vs-drawn window
            self._recent.append((now, TranscriptLine(t.speaker, t.text)))

    async def aclose(self, *, report_finished: bool) -> None:
        """Job shutdown: send what's left and, if the interview is really over (it finished, or
        the candidate left), tell the API so it scores the debrief. An agent that dropped for any
        other reason doesn't: a replacement can pick the session up."""
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        await self.flush()
        if not self._pending.batch().is_empty:
            await self.flush()  # one more try: scoring reads what reached the API
        if not self._pending.batch().is_empty:
            log.error("finishing with unsent records; the debrief will miss them")
        if report_finished:
            try:
                res = await self._http.post(self._finished_path)
                res.raise_for_status()
            except httpx.HTTPError as e:
                log.error("could not report the session finished (no debrief): %s", e)
        await self._http.aclose()

    async def _run(self) -> None:
        while True:
            await asyncio.sleep(FLUSH_INTERVAL_S)
            await self.flush()

    async def flush(self) -> None:
        # Swap buffers before awaiting: handlers keep appending to a fresh one meanwhile.
        sending, self._pending = self._pending, _Pending()
        batch = sending.batch()
        if batch.is_empty:
            return
        try:
            res = await self._http.post(self._path, json=batch.model_dump(mode="json"))
            res.raise_for_status()
        except httpx.HTTPStatusError as e:
            if e.response.is_client_error:
                # 4xx won't succeed on retry (bad token, unknown session): drop, don't loop.
                log.error("records rejected (%s): %s", e.response.status_code, e.response.text)
                return
            self._requeue(sending, e)
        except httpx.TransportError as e:
            self._requeue(sending, e)

    def _requeue(self, failed: _Pending, err: Exception) -> None:
        log.warning("records send failed, will retry: %s", err)
        self._pending.merge_older(failed)
