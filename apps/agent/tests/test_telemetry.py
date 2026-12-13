import asyncio
import json
import uuid
from typing import Any

import httpx
from interview_agent.telemetry import Stack, TelemetryReporter
from livekit.agents import ConversationItemAddedEvent, MetricsCollectedEvent, llm
from livekit.agents.metrics import LLMMetrics

STACK = Stack(stt="groq/whisper", llm_provider="groq", llm_model="m", tts="kokoro/af_heart")


def _reporter(handler: Any) -> TelemetryReporter:
    return TelemetryReporter(
        api_url="http://api.test",
        token="tok",
        session_id=uuid.uuid4(),
        stack=STACK,
        transport=httpx.MockTransport(handler),
    )


def _say(rep: TelemetryReporter, role: str, **metrics: float) -> None:
    msg = llm.ChatMessage(role=role, content=["..."], metrics=metrics)  # type: ignore[arg-type]
    rep.on_item_added(ConversationItemAddedEvent(item=msg))


def _llm_metrics(ttft: float = 0.2) -> MetricsCollectedEvent:
    m = LLMMetrics(
        label="openai.LLM",
        request_id="req-1",
        timestamp=0.0,
        duration=0.9,
        ttft=ttft,
        cancelled=False,
        completion_tokens=40,
        prompt_tokens=1200,
        prompt_cached_tokens=1000,
        total_tokens=1240,
        tokens_per_second=44.0,
    )
    return MetricsCollectedEvent(metrics=m)


def test_pairs_each_reply_with_the_turn_it_answers() -> None:
    sent: list[dict[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.headers["Authorization"] == "Bearer tok"
        sent.append(json.loads(req.content))
        return httpx.Response(204)

    async def run() -> None:
        rep = _reporter(handler)
        _say(rep, "assistant", llm_node_ttft=0.3)  # greeting: no user turn before it
        _say(rep, "user", end_of_turn_delay=0.4, transcription_delay=0.25)
        _say(rep, "assistant", llm_node_ttft=0.2, tts_node_ttfb=0.15, e2e_latency=1.1)
        rep.on_metrics(_llm_metrics(ttft=-1))  # no tokens produced
        await rep.aclose()

    asyncio.run(run())

    [batch] = sent
    greeting, reply = batch["turns"]
    assert greeting["seq"] == 0 and greeting["end_of_turn_ms"] is None
    assert greeting["voice_to_voice_ms"] is None
    assert reply["seq"] == 1
    assert reply["end_of_turn_ms"] == 400 and reply["transcription_ms"] == 250
    assert round(reply["voice_to_voice_ms"]) == 1100
    assert reply["llm"] == "groq/m"
    [call] = batch["llm_calls"]
    assert call["cached_input_tokens"] == 1000 and call["ttft_ms"] is None


def test_server_error_keeps_records_for_next_flush() -> None:
    statuses = iter([503, 204])
    bodies: list[dict[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(req.content))
        return httpx.Response(next(statuses))

    async def run() -> None:
        rep = _reporter(handler)
        rep.on_metrics(_llm_metrics())
        await rep.flush()  # 503: requeued
        await rep.flush()  # 204: sent
        await rep.flush()  # nothing left: no request
        await rep.aclose()

    asyncio.run(run())
    assert len(bodies) == 2
    assert bodies[0] == bodies[1]


def test_client_error_drops_batch_instead_of_retrying_forever() -> None:
    calls = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(401, text="invalid agent token")

    async def run() -> None:
        rep = _reporter(handler)
        rep.on_metrics(_llm_metrics())
        await rep.flush()
        await rep.flush()
        await rep.aclose()

    asyncio.run(run())
    assert calls == 1
