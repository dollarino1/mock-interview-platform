import asyncio
import json
import uuid
from typing import Any

import httpx
from interview_agent.observations import Queued
from interview_agent.recorder import SessionRecorder, Stack
from interview_core.observer import Observation, Priority
from livekit.agents import ConversationItemAddedEvent, MetricsCollectedEvent, llm
from livekit.agents.metrics import LLMMetrics

STACK = Stack(stt="groq/whisper", llm_provider="groq", llm_model="m", tts="kokoro/af_heart")


def _reporter(handler: Any, *, raw: bool = False) -> SessionRecorder:
    """`handler` sees record batches; the end-of-job `finished` report is answered here unless
    `raw` (tests about that report see every request)."""

    def route(req: httpx.Request) -> httpx.Response:
        if not raw and req.url.path.endswith("/finished"):
            return httpx.Response(202)
        response: httpx.Response = handler(req)
        return response

    return SessionRecorder(
        api_url="http://api.test",
        token="tok",
        session_id=uuid.uuid4(),
        stack=STACK,
        transport=httpx.MockTransport(route),
    )


def _say(rep: SessionRecorder, role: str, **metrics: float) -> None:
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
        await rep.aclose(report_finished=True)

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
        await rep.aclose(report_finished=True)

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
        await rep.aclose(report_finished=True)

    asyncio.run(run())
    assert calls == 1


def test_transcript_records_and_recent_window() -> None:
    sent: list[dict[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        sent.append(json.loads(req.content))
        return httpx.Response(204)

    async def run() -> list[str]:
        rep = _reporter(handler)
        _say(rep, "assistant")
        _say(rep, "user")
        rep.on_item_added(
            ConversationItemAddedEvent(item=llm.ChatMessage(role="system", content=["[Board] x"]))
        )
        recent = [f"{t.speaker}:{t.text}" for t in rep.recent_transcript()]
        await rep.aclose(report_finished=True)
        return recent

    recent = asyncio.run(run())
    assert recent == ["kai:...", "candidate:..."]  # system/board messages aren't transcript
    [batch] = sent
    assert [(s["seq"], s["speaker"]) for s in batch["transcript"]] == [(0, "kai"), (1, "candidate")]


def test_failed_send_keeps_newer_observation_state() -> None:
    obs = Observation(
        notable=True, observation="o", suggested_question="q?", priority=Priority.HIGH
    )
    item = Queued(rev=1, observation=obs, queued_at=0.0)
    bodies: list[dict[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(req.content))
        if len(bodies) == 1:
            rep.add_observation(item, used="reply")  # Kai uses it while the first send is in flight
            return httpx.Response(503)
        return httpx.Response(204)

    rep = _reporter(handler)

    async def run() -> None:
        rep.add_observation(item)
        await rep.flush()  # 503: the queued version is put back, behind the newer "used" one
        await rep.flush()
        await rep.aclose(report_finished=True)

    asyncio.run(run())
    assert bodies[0]["observations"][0]["used_how"] is None
    [resent] = bodies[1]["observations"]
    assert resent["used_how"] == "reply"


def test_close_flushes_then_reports_the_session_finished() -> None:
    paths: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        paths.append(req.url.path.rsplit("/", 1)[-1])
        return httpx.Response(204 if paths[-1] == "records" else 202)

    async def run() -> None:
        rep = _reporter(handler, raw=True)
        rep.on_metrics(_llm_metrics())
        await rep.aclose(report_finished=True)

    asyncio.run(run())
    assert paths == ["records", "finished"]  # scoring starts only after the final records


def test_an_agent_that_merely_dropped_does_not_report_finished() -> None:
    paths: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        paths.append(req.url.path.rsplit("/", 1)[-1])
        return httpx.Response(204)

    async def run() -> None:
        rep = _reporter(handler, raw=True)
        rep.on_metrics(_llm_metrics())
        await rep.aclose(report_finished=False)

    asyncio.run(run())
    assert paths == ["records"]  # flushed, but the session stays open for a replacement


def test_resume_continues_sequence_numbers_and_the_session_clock() -> None:
    from interview_core.records import PhaseRecord, SessionState, TranscriptSegment

    sent: list[dict[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        sent.append(json.loads(req.content))
        return httpx.Response(204)

    state = SessionState(
        elapsed_ms=120_000,
        transcript=[
            TranscriptSegment(seq=0, speaker="kai", text="Hi.", created_ms=0),
            TranscriptSegment(
                seq=7, speaker="candidate", text="So the cache...", created_ms=110_000
            ),
        ],
        phases=[PhaseRecord(seq=0, phase="intro", event="start", reason="start", at_ms=0)],
        revealed=[],
        next_turn_seq=4,
    )

    async def run() -> None:
        rep = _reporter(handler)
        rep.resume(state)
        _say(rep, "user")
        await rep.flush()

    asyncio.run(run())
    [segment] = sent[0]["transcript"]
    assert segment["seq"] == 8  # carries on after the dropped agent's last line
    assert segment["created_ms"] >= 120_000  # same session clock, not restarted at zero
