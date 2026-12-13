import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient
from interview_core.content import load_content
from openai import AsyncOpenAI

REPO_ROOT = Path(__file__).resolve().parents[3]


def _fake_llm(reply: dict[str, Any]) -> tuple[AsyncOpenAI, list[dict[str, Any]]]:
    requests: list[dict[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        requests.append(json.loads(req.content))
        return httpx.Response(
            200,
            json={
                "id": f"score-{len(requests)}",
                "object": "chat.completion",
                "created": 0,
                "model": "m",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": json.dumps(reply)},
                    }
                ],
                "usage": {"prompt_tokens": 5000, "completion_tokens": 1500, "total_tokens": 6500},
            },
        )

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return AsyncOpenAI(base_url="http://llm.test/v1", api_key="k", http_client=http), requests


def _good_debrief() -> dict[str, Any]:
    rubric = load_content(REPO_ROOT / "content").rubrics["system-design"]
    quote = {"source": "transcript", "ref": 1, "quote": "how many links per day"}
    return {
        "summary": "Good scoping.",
        "strengths": ["Asked about volume first"],
        "gaps": [],
        "scores": [
            {"dimension": d.id, "score": 3, "rationale": "At the bar.", "evidence": [quote]}
            for d in rubric.dimensions
        ],
    }


def _session_with_talk(client: TestClient, headers: dict[str, str], *, talk: bool) -> str:
    session_id: str = client.post("/api/sessions", json={"level": "easy"}).json()["session_id"]
    transcript = [{"seq": 0, "speaker": "kai", "text": "Hi.", "created_ms": 0}]
    if talk:
        transcript.append(
            {
                "seq": 1,
                "speaker": "candidate",
                "text": "How many links per day?",
                "created_ms": 9000,
            }
        )
    batch = {
        "transcript": transcript,
        "phases": [{"seq": 0, "phase": "intro", "event": "start", "reason": "start", "at_ms": 0}],
    }
    url = f"/api/internal/sessions/{session_id}/records"
    assert client.post(url, json=batch, headers=headers).status_code == 204
    return session_id


def _wait_for_debrief(fetch_rows: Any, session_id: str) -> Any:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        rows = fetch_rows("SELECT * FROM debriefs WHERE session_id = $1::uuid", session_id)
        if rows and rows[0]["status"] in ("done", "failed"):
            return rows[0]
        time.sleep(0.05)
    raise AssertionError("scoring job did not finish")


def test_finished_session_is_scored_once(
    make_db_client: Callable[[AsyncOpenAI | None], TestClient],
    agent_headers: dict[str, str],
    fetch_rows: Any,
    fetch_session_row: Any,
) -> None:
    llm, requests = _fake_llm(_good_debrief())
    client = make_db_client(llm)
    session_id = _session_with_talk(client, agent_headers, talk=True)
    url = f"/api/internal/sessions/{session_id}/finished"

    assert client.post(url, headers=agent_headers).status_code == 202
    row = _wait_for_debrief(fetch_rows, session_id)
    assert row["status"] == "done" and row["error"] is None and row["attempts"] == 1
    assert len(json.loads(row["debrief"])["scores"]) == 7
    assert "T1 [00:09] Candidate: How many links per day?" in requests[0]["messages"][1]["content"]
    calls = fetch_rows("SELECT * FROM llm_calls WHERE session_id = $1::uuid", session_id)
    assert [c["call_site"] for c in calls] == ["scoring"] and calls[0]["cost_usd"] > 0
    assert fetch_session_row(session_id)["status"] == "ended"

    assert client.post(url, headers=agent_headers).status_code == 202  # repeat: no re-score
    time.sleep(0.2)
    assert len(requests) == 1
    assert _wait_for_debrief(fetch_rows, session_id)["attempts"] == 1


def test_session_where_the_candidate_never_spoke_fails_without_an_llm_call(
    make_db_client: Callable[[AsyncOpenAI | None], TestClient],
    agent_headers: dict[str, str],
    fetch_rows: Any,
) -> None:
    llm, requests = _fake_llm(_good_debrief())
    client = make_db_client(llm)
    session_id = _session_with_talk(client, agent_headers, talk=False)
    client.post(f"/api/internal/sessions/{session_id}/finished", headers=agent_headers)
    row = _wait_for_debrief(fetch_rows, session_id)
    assert row["status"] == "failed" and "never spoke" in row["error"]
    assert requests == []


def test_finished_unknown_session_is_404(
    make_db_client: Callable[[AsyncOpenAI | None], TestClient], agent_headers: dict[str, str]
) -> None:
    client = make_db_client(None)
    res = client.post(
        "/api/internal/sessions/00000000-0000-0000-0000-000000000000/finished",
        headers=agent_headers,
    )
    assert res.status_code == 404


def test_debrief_view_before_and_after_scoring(
    make_db_client: Callable[[AsyncOpenAI | None], TestClient],
    agent_headers: dict[str, str],
    fetch_rows: Any,
) -> None:
    llm, _ = _fake_llm(_good_debrief())
    client = make_db_client(llm)
    session_id = _session_with_talk(client, agent_headers, talk=True)
    url = f"/api/sessions/{session_id}/debrief"

    before = client.get(url).json()
    assert before["status"] == "not_started" and before["debrief"] is None
    assert [t["text"] for t in before["transcript"]] == ["Hi.", "How many links per day?"]
    assert len(before["dimensions"]) == 7 and before["strong_answer_includes"]
    assert all(r["revealed_ms"] is None for r in before["requirements"])

    client.post(f"/api/internal/sessions/{session_id}/finished", headers=agent_headers)
    _wait_for_debrief(fetch_rows, session_id)
    after = client.get(url).json()
    assert after["status"] == "done" and after["overall"] == 3.0
    assert len(after["debrief"]["scores"]) == 7
    assert "requirements_hidden" not in after["problem"]  # public view only
    assert (
        client.get("/api/sessions/00000000-0000-0000-0000-000000000000/debrief").status_code == 404
    )
