import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from interview_core.content import load_content
from interview_core.llm import CallSite, client_for, load_llm_config
from openai import AsyncOpenAI
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from interview_api.routes import internal, problems, sessions
from interview_api.scoring_jobs import ScoringJobs
from interview_api.settings import Settings

log = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None, *, scoring_client: AsyncOpenAI | None = None
) -> FastAPI:
    """`scoring_client` is for tests (a fake LLM); by default it's built from llm_config."""
    settings = settings or Settings()  # values come from env/.env

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Fail fast on bad content: a broken problem file should stop the deploy, not a session.
        app.state.content = load_content(settings.content_dir)
        app.state.llm_config = load_llm_config()
        engine = create_async_engine(settings.database_url, pool_pre_ping=True)
        app.state.sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
        client, site = scoring_client, app.state.llm_config.call_sites[CallSite.SCORING]
        owns_client = client is None
        if client is None:
            try:
                client, site = client_for(app.state.llm_config, CallSite.SCORING)
            except RuntimeError as e:  # missing API key: debriefs fail with that reason
                log.warning("scoring disabled: %s", e)
        app.state.scoring = ScoringJobs(
            sessionmaker=app.state.sessionmaker,
            content=app.state.content,
            llm_config=app.state.llm_config,
            site=site,
            client=client,
        )
        try:
            try:
                resumed = await app.state.scoring.recover()
                if resumed:
                    log.info("resumed %d unfinished scoring jobs", resumed)
            except OSError as e:  # no database (API-only tests, local without Postgres)
                log.warning("could not resume scoring jobs: %s", e)
            yield
        finally:
            await app.state.scoring.aclose()
            if owns_client and client is not None:
                await client.close()
            await engine.dispose()

    app = FastAPI(title="Mock Interview API", lifespan=lifespan)
    app.state.settings = settings

    @app.get("/api/health", tags=["health"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(problems.router)
    app.include_router(sessions.router)
    app.include_router(internal.router)

    # Built frontend. Mounted last so /api/* routes win.
    if settings.web_dist_dir.is_dir():
        app.mount("/", StaticFiles(directory=settings.web_dist_dir, html=True), name="web")
    else:
        log.info("web build not found at %s; serving API only", settings.web_dist_dir)

    return app
