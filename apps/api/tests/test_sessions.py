from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient
from interview_api.main import create_app
from interview_api.settings import Settings
from interview_core.dispatch import AGENT_NAME, DispatchMetadata
from livekit import api


def test_create_session_with_problem(
    db_client: TestClient,
    fetch_session_row: Callable[[str], Any],
    token_verifier: api.TokenVerifier,
) -> None:
    res = db_client.post("/api/sessions", json={"level": "easy", "problem_id": "url-shortener"})
    assert res.status_code == 201, res.text
    body = res.json()

    assert body["problem"]["id"] == "url-shortener"
    assert "requirements_hidden" not in body["problem"]
    assert body["livekit_url"] == "ws://livekit.test"

    claims = token_verifier.verify(body["token"])
    assert claims.identity == f"candidate-{body['session_id']}"
    assert claims.video is not None and claims.video.room_join and claims.video.room == body["room"]
    assert claims.room_config is not None
    [dispatch] = claims.room_config.agents
    assert dispatch.agent_name == AGENT_NAME
    meta = DispatchMetadata.model_validate_json(dispatch.metadata)
    assert str(meta.session_id) == body["session_id"]
    assert meta.problem_id == "url-shortener"

    row = fetch_session_row(body["session_id"])
    assert row is not None
    assert (row["problem_id"], row["level"], row["status"], row["livekit_room"]) == (
        "url-shortener",
        "easy",
        "created",
        body["room"],
    )


def test_random_problem_matches_level(db_client: TestClient) -> None:
    res = db_client.post("/api/sessions", json={"level": "medium"})
    assert res.status_code == 201
    assert res.json()["problem"]["level"] == "medium"


def test_unknown_problem_is_404(db_client: TestClient) -> None:
    res = db_client.post("/api/sessions", json={"level": "easy", "problem_id": "nope"})
    assert res.status_code == 404


def test_level_mismatch_is_422(db_client: TestClient) -> None:
    res = db_client.post("/api/sessions", json={"level": "hard", "problem_id": "url-shortener"})
    assert res.status_code == 422
    assert "is easy, not hard" in res.json()["detail"]


def test_a_guest_gets_one_free_interview_then_is_asked_to_sign_in(
    anon_client: TestClient,
) -> None:
    assert anon_client.get("/api/sessions").status_code == 401  # no cookie yet: nothing to list
    res = anon_client.post("/api/sessions", json={"level": "easy"})
    assert res.status_code == 201
    trial = res.json()["session_id"]
    me = anon_client.get("/api/me").json()
    assert me["is_guest"] and me["email"] is None
    assert anon_client.get(f"/api/sessions/{trial}/debrief").status_code == 200  # theirs

    again = anon_client.post("/api/sessions", json={"level": "easy"})
    assert again.status_code == 403 and "Sign in" in again.json()["detail"]
    history = anon_client.get("/api/sessions").json()
    assert history["usage"] == {**history["usage"], "sessions": 1, "session_limit": 1}

    # Signing up keeps the trial: it moves to the real account, and the guest is gone.
    anon_client.post("/api/auth/dev-login", json={"email": "convert@example.com"})
    me = anon_client.get("/api/me").json()
    assert not me["is_guest"] and me["email"] == "convert@example.com"
    assert [s["session_id"] for s in anon_client.get("/api/sessions").json()["sessions"]] == [trial]
    assert anon_client.post("/api/sessions", json={"level": "easy"}).status_code == 201


def test_free_interviews_are_capped_per_network(db_settings: Settings) -> None:
    settings = db_settings.model_copy(update={"guest_sessions_per_ip_per_day": 2})
    with TestClient(create_app(settings)) as c:
        for _ in range(2):  # a new guest each time, as if cookies were cleared
            c.cookies.clear()
            assert c.post("/api/sessions", json={"level": "easy"}).status_code == 201
        c.cookies.clear()
        res = c.post("/api/sessions", json={"level": "easy"})
        assert res.status_code == 429 and "network" in res.json()["detail"]
        # Signed-in users aren't affected by the guest limit.
        c.post("/api/auth/dev-login", json={"email": "member@example.com"})
        assert c.post("/api/sessions", json={"level": "easy"}).status_code == 201


def test_history_is_per_user_and_debriefs_are_owner_only(db_client: TestClient) -> None:
    first = db_client.post("/api/sessions", json={"level": "easy"}).json()["session_id"]
    second = db_client.post("/api/sessions", json={"level": "hard"}).json()["session_id"]
    history = db_client.get("/api/sessions").json()
    assert [s["session_id"] for s in history["sessions"]] == [second, first]  # newest first
    assert history["sessions"][0]["debrief_status"] == "not_started"
    assert history["usage"]["sessions"] == 2
    assert db_client.get(f"/api/sessions/{first}/debrief").status_code == 200

    db_client.post("/api/auth/dev-login", json={"email": "someone.else@example.com"})
    assert db_client.get("/api/sessions").json()["sessions"] == []
    # 404, not 403: another user's session ids can't be confirmed to exist.
    assert db_client.get(f"/api/sessions/{first}/debrief").status_code == 404


def test_daily_caps(db_settings: Settings, agent_headers: dict[str, str]) -> None:
    settings = db_settings.model_copy(
        update={"daily_session_limit": 2, "daily_cost_limit_usd": 0.01}
    )
    with TestClient(create_app(settings)) as c:
        c.post("/api/auth/dev-login", json={"email": "capped@example.com"})
        first = c.post("/api/sessions", json={"level": "easy"}).json()["session_id"]
        # Spend over the cost cap on the first interview (6M output tokens at list price).
        call = {
            "request_id": "r1",
            "call_site": "interviewer",
            "provider": "groq",
            "model": "openai/gpt-oss-120b",
            "input_tokens": 0,
            "cached_input_tokens": 0,
            "output_tokens": 6_000_000,
            "duration_ms": 1,
            "cancelled": False,
        }
        url = f"/api/internal/sessions/{first}/records"
        assert c.post(url, json={"llm_calls": [call]}, headers=agent_headers).status_code == 204
        res = c.post("/api/sessions", json={"level": "easy"})
        assert res.status_code == 429 and "usage limit" in res.json()["detail"]

    settings = db_settings.model_copy(update={"daily_session_limit": 1})
    with TestClient(create_app(settings)) as c:
        c.post("/api/auth/dev-login", json={"email": "busy@example.com"})
        assert c.post("/api/sessions", json={"level": "easy"}).status_code == 201
        res = c.post("/api/sessions", json={"level": "easy"})
        assert res.status_code == 429 and "the limit is 1" in res.json()["detail"]
