from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient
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
