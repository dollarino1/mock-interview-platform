"""Collects per-call LLM usage and per-turn latency from the session; ships them to the API.

Records are buffered and sent every few seconds (never on the audio path). A failed send keeps
the records for the next attempt; the API dedupes on natural keys, so resending is safe.
"""

import asyncio
import contextlib
import logging
import uuid
from dataclasses import dataclass

import httpx
from interview_core.llm import CallSite
from interview_core.telemetry import LLMCall, TelemetryBatch, TurnLatency
from livekit.agents import ConversationItemAddedEvent, MetricsCollectedEvent, llm
from livekit.agents.metrics import LLMMetrics

log = logging.getLogger("interview_agent.telemetry")

FLUSH_INTERVAL_S = 5.0
MAX_PENDING = 500  # = TelemetryBatch max_length; beyond this (API down for long) drop oldest


@dataclass(frozen=True)
class Stack:
    stt: str
    llm_provider: str
    llm_model: str
    tts: str


def _ms(seconds: float | None) -> float | None:
    return None if seconds is None or seconds < 0 else seconds * 1000


class TelemetryReporter:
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
        self._path = f"/api/internal/sessions/{session_id}/telemetry"
        self._stack = stack
        self._calls: list[LLMCall] = []
        self._turns: list[TurnLatency] = []
        self._seq = 0
        self._user_metrics: llm.MetricsReport | None = None
        self._task: asyncio.Task[None] | None = None

    # --- session event handlers (sync: called from the session's event emitter) ---

    def on_metrics(self, ev: MetricsCollectedEvent) -> None:
        m = ev.metrics
        if not isinstance(m, LLMMetrics):
            return
        meta_model = m.metadata.model_name if m.metadata else None
        self._calls.append(
            LLMCall(
                request_id=m.request_id or f"local-{uuid.uuid4()}",
                call_site=CallSite.INTERVIEWER,  # the only LLM in the voice session (Phase 1)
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
        if not isinstance(item, llm.ChatMessage):
            return
        if item.role == "user":
            self._user_metrics = item.metrics
            return
        if item.role != "assistant":
            return
        user, self._user_metrics = self._user_metrics or {}, None
        reply = item.metrics
        self._turns.append(
            TurnLatency(
                seq=self._seq,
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
        self._seq += 1

    # --- lifecycle ---

    def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="telemetry-flush")

    async def aclose(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        await self.flush()  # final best-effort send on job shutdown
        await self._http.aclose()

    async def _run(self) -> None:
        while True:
            await asyncio.sleep(FLUSH_INTERVAL_S)
            await self.flush()

    async def flush(self) -> None:
        if not self._calls and not self._turns:
            return
        # Swap buffers before awaiting: handlers keep appending to fresh lists meanwhile.
        calls, self._calls = self._calls, []
        turns, self._turns = self._turns, []
        batch = TelemetryBatch(llm_calls=calls[-MAX_PENDING:], turns=turns[-MAX_PENDING:])
        try:
            res = await self._http.post(self._path, json=batch.model_dump(mode="json"))
            res.raise_for_status()
        except httpx.HTTPStatusError as e:
            if e.response.is_client_error:
                # 4xx won't succeed on retry (bad token, unknown session): drop, don't loop.
                log.error("telemetry rejected (%s): %s", e.response.status_code, e.response.text)
                return
            self._requeue(calls, turns, e)
        except httpx.TransportError as e:
            self._requeue(calls, turns, e)

    def _requeue(self, calls: list[LLMCall], turns: list[TurnLatency], err: Exception) -> None:
        log.warning("telemetry send failed, will retry: %s", err)
        self._calls = (calls + self._calls)[-MAX_PENDING:]
        self._turns = (turns + self._turns)[-MAX_PENDING:]
