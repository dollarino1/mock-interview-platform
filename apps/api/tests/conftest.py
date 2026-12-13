import asyncio
import os
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from pathlib import Path

import asyncpg  # type: ignore[import-untyped]
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from interview_api.main import create_app
from interview_api.settings import Settings
from livekit import api
from openai import AsyncOpenAI
from pydantic import SecretStr

API_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = API_DIR.parents[1]
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://interview:interview@localhost:5433/interview_test"
)
LIVEKIT_KEY = "testkey"
LIVEKIT_SECRET = "test-secret-that-is-at-least-32-bytes-long"
AGENT_TOKEN = "test-agent-token"


def _plain_dsn(url: str) -> str:
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


async def _ensure_database(url: str) -> None:
    dsn = _plain_dsn(url)
    base, name = dsn.rsplit("/", 1)
    conn = await asyncpg.connect(f"{base}/postgres", timeout=3)
    try:
        if not await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", name):
            await conn.execute(f'CREATE DATABASE "{name}"')
    finally:
        await conn.close()


async def _execute(url: str, sql: str) -> None:
    conn = await asyncpg.connect(_plain_dsn(url))
    try:
        await conn.execute(sql)
    finally:
        await conn.close()


@pytest.fixture(scope="session")
def database_url() -> str:
    """Migrated test database. Skips locally without Postgres; fails in CI."""
    try:
        asyncio.run(_ensure_database(TEST_DATABASE_URL))
    except (OSError, TimeoutError, asyncpg.PostgresError) as e:
        if os.environ.get("CI"):
            raise
        pytest.skip(
            f"Postgres unavailable ({e}); run: docker compose -f infra/docker-compose.yml up -d"
        )

    cfg = Config(API_DIR / "alembic.ini")
    cfg.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    cfg.attributes["configure_logger"] = False
    command.downgrade(cfg, "base")  # exercises downgrade too
    command.upgrade(cfg, "head")
    return TEST_DATABASE_URL


def _settings(database_url: str, tmp_path: Path) -> Settings:
    return Settings(
        database_url=database_url,
        livekit_url="ws://livekit.test",
        livekit_api_key=LIVEKIT_KEY,
        livekit_api_secret=SecretStr(LIVEKIT_SECRET),
        agent_api_token=SecretStr(AGENT_TOKEN),
        content_dir=REPO_ROOT / "content",
        web_dist_dir=tmp_path / "no-web-build",
        session_secret=SecretStr("test-session-secret"),
        dev_login=True,
    )


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    """App without a reachable DB; fine for endpoints that don't touch it (engine is lazy)."""
    url = "postgresql+asyncpg://nobody:nothing@127.0.0.1:1/none"
    with TestClient(create_app(_settings(url, tmp_path))) as c:
        yield c


@pytest.fixture
def db_settings(database_url: str, tmp_path: Path) -> Settings:
    """Test settings against the test database, for tests that build their own app."""
    return _settings(database_url, tmp_path)


TEST_USER_EMAIL = "candidate@example.com"


def sign_in(client: TestClient, email: str = TEST_USER_EMAIL) -> None:
    res = client.post("/api/auth/dev-login", json={"email": email})
    assert res.status_code == 204, res.text


def _reset(database_url: str) -> None:
    asyncio.run(_execute(database_url, "TRUNCATE interview_sessions, users CASCADE"))


@pytest.fixture
def db_client(database_url: str, tmp_path: Path) -> Iterator[TestClient]:
    """App on the test database, signed in as TEST_USER_EMAIL (creating sessions needs a user)."""
    _reset(database_url)
    with TestClient(create_app(_settings(database_url, tmp_path))) as c:
        sign_in(c)
        yield c


@pytest.fixture
def anon_client(database_url: str, tmp_path: Path) -> Iterator[TestClient]:
    """App on the test database, not signed in."""
    _reset(database_url)
    with TestClient(create_app(_settings(database_url, tmp_path))) as c:
        yield c


@pytest.fixture
def make_db_client(
    database_url: str, tmp_path: Path
) -> Iterator[Callable[[AsyncOpenAI | None], TestClient]]:
    """Like db_client (signed in), with an injected scoring LLM client (a fake, in tests)."""
    _reset(database_url)
    with ExitStack() as stack:

        def make(scoring_client: AsyncOpenAI | None) -> TestClient:
            app = create_app(_settings(database_url, tmp_path), scoring_client=scoring_client)
            client = stack.enter_context(TestClient(app))
            sign_in(client)
            return client

        yield make


@pytest.fixture
def fetch_session_row(database_url: str):  # type: ignore[no-untyped-def]
    async def _fetch(session_id: str) -> asyncpg.Record | None:
        conn = await asyncpg.connect(_plain_dsn(database_url))
        try:
            return await conn.fetchrow(
                "SELECT * FROM interview_sessions WHERE id = $1::uuid", session_id
            )
        finally:
            await conn.close()

    return lambda session_id: asyncio.run(_fetch(session_id))


@pytest.fixture
def fetch_rows(database_url: str):  # type: ignore[no-untyped-def]
    async def _fetch(sql: str, *args: object) -> list[asyncpg.Record]:
        conn = await asyncpg.connect(_plain_dsn(database_url))
        try:
            return list(await conn.fetch(sql, *args))
        finally:
            await conn.close()

    return lambda sql, *args: asyncio.run(_fetch(sql, *args))


@pytest.fixture
def agent_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {AGENT_TOKEN}"}


@pytest.fixture
def token_verifier() -> api.TokenVerifier:
    return api.TokenVerifier(LIVEKIT_KEY, LIVEKIT_SECRET)
