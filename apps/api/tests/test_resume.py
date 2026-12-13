import time
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from interview_api.main import create_app
from interview_api.settings import Settings
from interview_core.dispatch import DispatchMetadata


class FakeDispatcher:
    def __init__(self) -> None:
        self.sent: list[tuple[str, DispatchMetadata]] = []

    async def dispatch(self, *, room: str, metadata: DispatchMetadata) -> None:
        self.sent.append((room, metadata))


@pytest.fixture
def app_and_dispatcher(db_settings: Settings) -> Iterator[tuple[TestClient, FakeDispatcher]]:
    fake = FakeDispatcher()
    settings = db_settings.model_copy(update={"end_grace_s": 0.2})
    with TestClient(create_app(settings, dispatcher=fake)) as c:
        c.post("/api/auth/dev-login", json={"email": "resume@example.com"})
        yield c, fake


def _start(c: TestClient) -> str:
    sid: str = c.post("/api/sessions", json={"level": "easy"}).json()["session_id"]
    return sid


def test_state_gives_a_replacement_agent_what_happened(
    app_and_dispatcher: Any, agent_headers: dict[str, str]
) -> None:
    c, _ = app_and_dispatcher
    sid = _start(c)
    batch = {
        "transcript": [
            {"seq": 0, "speaker": "kai", "text": "Hi.", "created_ms": 0},
            {"seq": 1, "speaker": "candidate", "text": "Hello.", "created_ms": 4000},
        ],
        "phases": [{"seq": 0, "phase": "intro", "event": "start", "reason": "start", "at_ms": 0}],
        "requirements": [{"number": 2, "text": "Links can expire", "revealed_ms": 3000}],
        "turns": [
            {"seq": 0, "interrupted": False, "stt": "s", "llm": "l", "tts": "t"},
            {"seq": 1, "interrupted": False, "stt": "s", "llm": "l", "tts": "t"},
        ],
    }
    url = f"/api/internal/sessions/{sid}"
    assert c.post(f"{url}/records", json=batch, headers=agent_headers).status_code == 204
    state = c.get(f"{url}/state", headers=agent_headers).json()
    assert [t["text"] for t in state["transcript"]] == ["Hi.", "Hello."]
    assert [p["phase"] for p in state["phases"]] == ["intro"]
    assert state["revealed"] == [2] and state["next_turn_seq"] == 2
    assert state["elapsed_ms"] >= 0  # started_at was set by that first batch


def test_replacement_agents_are_capped_and_owner_only(app_and_dispatcher: Any) -> None:
    c, fake = app_and_dispatcher
    sid = _start(c)
    for _ in range(3):
        assert c.post(f"/api/sessions/{sid}/agent").status_code == 202
    assert c.post(f"/api/sessions/{sid}/agent").status_code == 429
    room, meta = fake.sent[0]
    assert room == f"interview-{sid}" and meta.resume and str(meta.session_id) == sid

    c.post("/api/auth/dev-login", json={"email": "intruder@example.com"})
    assert c.post(f"/api/sessions/{sid}/agent").status_code == 404


def test_no_replacement_after_the_interview_ended(app_and_dispatcher: Any) -> None:
    c, fake = app_and_dispatcher
    sid = _start(c)
    assert c.post(f"/api/sessions/{sid}/end").status_code == 202
    assert c.post(f"/api/sessions/{sid}/agent").status_code == 409
    assert fake.sent == []


def test_end_scores_a_session_the_agent_never_reported(
    app_and_dispatcher: Any, fetch_rows: Any, fetch_session_row: Any
) -> None:
    c, _ = app_and_dispatcher
    sid = _start(c)
    assert c.post(f"/api/sessions/{sid}/end").status_code == 202
    assert fetch_session_row(sid)["status"] == "ended"
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        rows = fetch_rows("SELECT * FROM debriefs WHERE session_id = $1::uuid", sid)
        if rows and rows[0]["status"] in ("done", "failed"):
            break
        time.sleep(0.05)
    # The job ran without the agent's report. (It fails fast here - no LLM key, no transcript -
    # which is beside the point.)
    assert rows and rows[0]["status"] == "failed" and rows[0]["attempts"] == 1


def test_end_does_not_rescore_when_the_agent_already_reported(
    app_and_dispatcher: Any, fetch_rows: Any, agent_headers: dict[str, str]
) -> None:
    c, _ = app_and_dispatcher
    sid = _start(c)
    c.post(f"/api/internal/sessions/{sid}/finished", headers=agent_headers)
    c.post(f"/api/sessions/{sid}/end")
    time.sleep(0.6)
    [row] = fetch_rows("SELECT * FROM debriefs WHERE session_id = $1::uuid", sid)
    assert row["attempts"] == 1  # one job, not two
