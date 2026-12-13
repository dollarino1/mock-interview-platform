import asyncio
import json
import uuid
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from interview_api.reports import stack_rows
from sqlalchemy.ext.asyncio import create_async_engine


def _call(request_id: str = "req-1", **overrides: Any) -> dict[str, Any]:
    return {
        "request_id": request_id,
        "call_site": "interviewer",
        "provider": "groq",
        "model": "openai/gpt-oss-120b",
        "input_tokens": 1_000_000,
        "cached_input_tokens": 0,
        "output_tokens": 1_000_000,
        "ttft_ms": 180.0,
        "duration_ms": 900.0,
        "cancelled": False,
        **overrides,
    }


def _turn(seq: int) -> dict[str, Any]:
    return {
        "seq": seq,
        "speech_id": f"speech_{seq}",
        "end_of_turn_ms": 400.0,
        "transcription_ms": 250.0,
        "llm_ttft_ms": 200.0,
        "tts_ttfb_ms": 150.0,
        "voice_to_voice_ms": 1100.0,
        "interrupted": False,
        "stt": "groq/whisper-large-v3-turbo",
        "llm": "groq/openai/gpt-oss-120b",
        "tts": "kokoro/af_heart",
    }


def _new_session(db_client: TestClient) -> str:
    res = db_client.post("/api/sessions", json={"level": "easy"})
    assert res.status_code == 201
    session_id: str = res.json()["session_id"]
    return session_id


@pytest.mark.parametrize("auth", [None, "Bearer wrong", "Basic dGVzdA=="])
def test_rejects_missing_or_wrong_token(client: TestClient, auth: str | None) -> None:
    headers = {"Authorization": auth} if auth else {}
    res = client.post(f"/api/internal/sessions/{uuid.uuid4()}/records", json={}, headers=headers)
    assert res.status_code == 401


def test_unknown_session_is_404(db_client: TestClient, agent_headers: dict[str, str]) -> None:
    res = db_client.post(
        f"/api/internal/sessions/{uuid.uuid4()}/records",
        json={"turns": [_turn(0)]},
        headers=agent_headers,
    )
    assert res.status_code == 404


def test_stores_calls_with_cost_and_is_idempotent(
    db_client: TestClient, agent_headers: dict[str, str], fetch_rows: Any
) -> None:
    session_id = _new_session(db_client)
    batch = {
        "llm_calls": [_call("req-1"), _call("req-2", model="not-priced")],
        "turns": [_turn(0), _turn(1)],
    }
    url = f"/api/internal/sessions/{session_id}/records"
    for _ in range(2):  # a retried batch must not duplicate rows
        assert db_client.post(url, json=batch, headers=agent_headers).status_code == 204

    calls = fetch_rows(
        "SELECT request_id, cost_usd FROM llm_calls WHERE session_id = $1::uuid ORDER BY 1",
        session_id,
    )
    # 1M in * $0.33 + 1M out * $0.71 (llm_config.yaml); unpriced model → NULL, not 0
    # NUMERIC comes back from asyncpg as Decimal
    costs = [(r["request_id"], r["cost_usd"] and float(r["cost_usd"])) for r in calls]
    assert costs == [
        ("req-1", pytest.approx(1.04)),
        ("req-2", None),
    ]
    turns = fetch_rows("SELECT seq FROM turn_latencies WHERE session_id = $1::uuid", session_id)
    assert sorted(r["seq"] for r in turns) == [0, 1]


def test_rejects_invalid_batch(db_client: TestClient, agent_headers: dict[str, str]) -> None:
    session_id = _new_session(db_client)
    res = db_client.post(
        f"/api/internal/sessions/{session_id}/records",
        json={"llm_calls": [_call(input_tokens=-1)]},
        headers=agent_headers,
    )
    assert res.status_code == 422


def test_report_aggregates_per_stack(
    db_client: TestClient, agent_headers: dict[str, str], database_url: str
) -> None:
    session_id = _new_session(db_client)
    greeting = {**_turn(0), "voice_to_voice_ms": None}
    batch = {
        "llm_calls": [_call()],
        "turns": [greeting, _turn(1), {**_turn(2), "voice_to_voice_ms": 1300.0}],
    }
    res = db_client.post(
        f"/api/internal/sessions/{session_id}/records", json=batch, headers=agent_headers
    )
    assert res.status_code == 204

    async def fetch() -> list[Any]:
        engine = create_async_engine(database_url)
        try:
            return await stack_rows(engine, date(2000, 1, 1))
        finally:
            await engine.dispose()

    [row] = asyncio.run(fetch())
    assert row["sessions"] == 1
    assert row["turns"] == 2  # greeting has no voice-to-voice and isn't counted
    assert row["v2v_p50"] == pytest.approx(1200.0)
    assert float(row["cost_per_session"]) == pytest.approx(1.04)


def test_stores_transcript_board_and_observations(
    db_client: TestClient, agent_headers: dict[str, str], fetch_rows: Any
) -> None:
    session_id = _new_session(db_client)
    obs_id = str(uuid.uuid4())
    observation = {
        "id": obs_id,
        "rev": 2,
        "priority": "high",
        "observation": "Cache has no invalidation",
        "suggested_question": "How does the cache stay fresh?",
        "rubric_dimension": "data_modeling",
        "created_ms": 5000,
    }
    graph = {
        "components": [{"id": "c1", "kind": "cache", "label": "Redis", "tags": ["TTL 5m"]}],
        "connections": [],
        "notes": [],
    }
    url = f"/api/internal/sessions/{session_id}/records"
    queued = {
        "transcript": [
            {"seq": 0, "speaker": "kai", "text": "Hi, let's start.", "created_ms": 100},
            {"seq": 1, "speaker": "candidate", "text": "Sure.", "created_ms": 3000},
        ],
        "board_revisions": [
            {"rev": 2, "graph": graph, "layout": {"c1": {"x": 10, "y": 20}}, "created_ms": 4000}
        ],
        "observations": [observation],
    }
    used = {"observations": [{**observation, "used_ms": 9000, "used_how": "reply"}]}
    for batch in (queued, used, queued):  # a late resend of the queued version keeps "used"
        assert db_client.post(url, json=batch, headers=agent_headers).status_code == 204

    sql = "SELECT * FROM {} WHERE session_id = $1::uuid ORDER BY 2"
    transcript = fetch_rows(sql.format("transcript_segments"), session_id)
    assert [(r["speaker"], r["text"]) for r in transcript] == [
        ("kai", "Hi, let's start."),
        ("candidate", "Sure."),
    ]
    [board] = fetch_rows(sql.format("board_revisions"), session_id)
    assert json.loads(board["graph"])["components"][0]["label"] == "Redis"
    assert json.loads(board["layout"]) == {"c1": {"x": 10.0, "y": 20.0}}
    [obs] = fetch_rows(sql.format("observations"), session_id)
    assert (obs["used_ms"], obs["used_how"], obs["priority"]) == (9000, "reply", "high")


def test_stores_phase_timeline_and_revealed_requirements(
    db_client: TestClient, agent_headers: dict[str, str], fetch_rows: Any
) -> None:
    session_id = _new_session(db_client)
    batch = {
        "phases": [
            {"seq": 0, "phase": "intro", "event": "start", "reason": "start", "at_ms": 0},
            {
                "seq": 1,
                "phase": "requirements",
                "event": "advance",
                "reason": "signal",
                "at_ms": 41000,
            },
        ],
        "requirements": [{"number": 2, "text": "Links can expire", "revealed_ms": 95000}],
    }
    url = f"/api/internal/sessions/{session_id}/records"
    for _ in range(2):  # resent batch: first write wins, no duplicates
        assert db_client.post(url, json=batch, headers=agent_headers).status_code == 204

    sql = "SELECT * FROM {} WHERE session_id = $1::uuid ORDER BY 2"
    phases = fetch_rows(sql.format("phase_events"), session_id)
    assert [(r["phase"], r["event"], r["reason"], r["at_ms"]) for r in phases] == [
        ("intro", "start", "start", 0),
        ("requirements", "advance", "signal", 41000),
    ]
    [req] = fetch_rows(sql.format("revealed_requirements"), session_id)
    assert (req["number"], req["text"], req["revealed_ms"]) == (2, "Links can expire", 95000)
