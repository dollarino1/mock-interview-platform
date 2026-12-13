import asyncio
from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from authlib.integrations.starlette_client import OAuthError, StarletteOAuth2App
from fastapi.testclient import TestClient
from interview_api import oauth
from interview_api.main import create_app
from interview_api.oauth import OAuthProfile, fetch_profile
from interview_api.settings import Settings
from pydantic import SecretStr


@pytest.fixture
def github_client(db_settings: Settings) -> Iterator[TestClient]:
    settings = db_settings.model_copy(
        update={"github_client_id": "gh-id", "github_client_secret": SecretStr("gh-secret")}
    )
    with TestClient(create_app(settings), follow_redirects=False) as c:
        yield c


def test_configured_provider_is_offered_and_redirects_to_it(github_client: TestClient) -> None:
    assert github_client.get("/api/auth/config").json()["providers"] == ["github"]
    res = github_client.get("/api/auth/login/github")
    assert res.status_code == 302
    url = urlparse(res.headers["location"])
    query = parse_qs(url.query)
    assert f"{url.netloc}{url.path}" == "github.com/login/oauth/authorize"
    assert query["client_id"] == ["gh-id"]
    assert query["redirect_uri"] == ["http://localhost:5173/api/auth/callback/github"]
    assert query["state"]  # CSRF protection for the callback


def test_unconfigured_provider_is_404(github_client: TestClient) -> None:
    assert github_client.get("/api/auth/login/google").status_code == 404


def test_callback_signs_in(github_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    async def token(self: Any, request: Any) -> dict[str, object]:
        return {"access_token": "t"}

    async def profile(provider: str, client: Any, tok: Any) -> OAuthProfile:
        return OAuthProfile("4242", "grace@example.com", "Grace", "https://x/a.png")

    monkeypatch.setattr(StarletteOAuth2App, "authorize_access_token", token)
    monkeypatch.setattr(oauth, "fetch_profile", profile)
    res = github_client.get("/api/auth/callback/github?code=c&state=s")
    assert (res.status_code, res.headers["location"]) == (303, "http://localhost:5173/")
    me = github_client.get("/api/me").json()
    assert (me["email"], me["name"], me["avatar_url"]) == (
        "grace@example.com",
        "Grace",
        "https://x/a.png",
    )


def test_callback_failures_redirect_home_with_a_reason(
    github_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def bad_state(self: Any, request: Any) -> dict[str, object]:
        raise OAuthError(error="mismatching_state")

    monkeypatch.setattr(StarletteOAuth2App, "authorize_access_token", bad_state)
    res = github_client.get("/api/auth/callback/github?code=c&state=forged")
    assert res.headers["location"].endswith("?auth_error=failed")
    assert github_client.get("/api/me").status_code == 401


class _Resp:
    def __init__(self, body: object) -> None:
        self._body = body

    def json(self) -> object:
        return self._body


class _FakeGitHub:
    def __init__(self, emails: list[dict[str, object]]) -> None:
        self._emails = emails

    async def get(self, path: str, token: object) -> _Resp:
        if path == "user":
            return _Resp({"id": 7, "login": "octo", "name": None, "avatar_url": None})
        return _Resp(self._emails)


def test_github_uses_the_primary_verified_email_only() -> None:
    emails = [
        {"email": "old@example.com", "primary": False, "verified": True},
        {"email": "octo@example.com", "primary": True, "verified": True},
    ]
    got = asyncio.run(fetch_profile("github", _FakeGitHub(emails), {}))  # type: ignore[arg-type]
    assert got == OAuthProfile("7", "octo@example.com", "octo", None)  # name falls back to login
    unverified = [{"email": "octo@example.com", "primary": True, "verified": False}]
    assert asyncio.run(fetch_profile("github", _FakeGitHub(unverified), {})) is None  # type: ignore[arg-type]


def test_google_requires_a_verified_email() -> None:
    claims = {"sub": "g1", "email": "a@example.com", "email_verified": False}
    assert asyncio.run(fetch_profile("google", None, {"userinfo": claims})) is None  # type: ignore[arg-type]
    claims["email_verified"] = True
    got = asyncio.run(fetch_profile("google", None, {"userinfo": claims}))  # type: ignore[arg-type]
    assert got == OAuthProfile("g1", "a@example.com", "", None)
