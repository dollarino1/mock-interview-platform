from fastapi.testclient import TestClient

HIDDEN_FIELDS = {"requirements_hidden", "expected_components", "strong_answer_includes", "rubric"}


def test_health(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok"}


def test_list_problems_never_leaks_interviewer_fields(client: TestClient) -> None:
    res = client.get("/api/problems")
    assert res.status_code == 200
    problems = res.json()
    assert {p["level"] for p in problems} == {"easy", "medium", "hard"}
    for p in problems:
        assert HIDDEN_FIELDS.isdisjoint(p)


def test_filter_by_level(client: TestClient) -> None:
    problems = client.get("/api/problems", params={"level": "hard"}).json()
    assert problems and all(p["level"] == "hard" for p in problems)


def test_invalid_level_rejected(client: TestClient) -> None:
    assert client.get("/api/problems", params={"level": "extreme"}).status_code == 422
