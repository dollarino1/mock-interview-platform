import asyncio
from typing import Any

from fastapi.testclient import TestClient
from interview_api.auth import find_or_create_user
from interview_api.main import create_app
from interview_api.settings import Settings
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


def test_auth_config_lists_only_configured_providers(client: TestClient) -> None:
    assert client.get("/api/auth/config").json() == {"providers": [], "dev_login": True}


def test_dev_login_me_and_logout(anon_client: TestClient) -> None:
    db_client = anon_client
    assert db_client.get("/api/me").status_code == 401
    res = db_client.post("/api/auth/dev-login", json={"email": "Ada@Example.com", "name": "Ada"})
    assert res.status_code == 204
    cookie = res.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    me = db_client.get("/api/me").json()
    assert (me["email"], me["name"]) == ("ada@example.com", "Ada")  # emails are normalised
    assert db_client.post("/api/auth/logout").status_code == 204
    assert db_client.get("/api/me").status_code == 401


def test_dev_login_does_not_exist_unless_enabled(db_settings: Settings) -> None:
    settings = db_settings.model_copy(update={"dev_login": False})
    with TestClient(create_app(settings)) as c:
        assert c.post("/api/auth/dev-login", json={"email": "x@example.com"}).status_code == 404


def test_a_tampered_cookie_is_signed_out(db_client: TestClient) -> None:
    db_client.post("/api/auth/dev-login", json={"email": "eve@example.com"})
    db_client.cookies.clear()  # replace the real cookie, don't send both
    db_client.cookies.set("kai_session", "forged")
    assert db_client.get("/api/me").status_code == 401


def test_identities_with_the_same_email_are_one_user(database_url: str) -> None:
    async def run() -> tuple[Any, Any, Any]:
        engine = create_async_engine(database_url)
        try:
            async with async_sessionmaker(engine, expire_on_commit=False)() as db:
                gh = await find_or_create_user(
                    db, provider="github", subject="1", email="sam@example.com", name="Sam"
                )
                google = await find_or_create_user(
                    db, provider="google", subject="g-9", email="SAM@example.com", name=""
                )
                again = await find_or_create_user(
                    db, provider="github", subject="1", email="sam@example.com", name="Sam K"
                )
                return gh, google, again
        finally:
            await engine.dispose()

    gh, google, again = asyncio.run(run())
    assert gh.id == google.id == again.id
    assert again.name == "Sam K"  # refreshed from the provider; an empty name doesn't wipe it


def test_session_secret_is_required() -> None:
    # No default: a deploy that forgets it fails at startup instead of signing with a known key.
    assert Settings.model_fields["session_secret"].is_required()
