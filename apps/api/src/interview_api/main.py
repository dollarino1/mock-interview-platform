import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from interview_core.content import load_content
from interview_core.llm import CallSite, LLMClients, Route, load_llm_config
from openai import AsyncOpenAI
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from starlette.middleware.sessions import SessionMiddleware

from interview_api.agent_dispatch import AgentDispatcher, LiveKitDispatcher
from interview_api.oauth import build_oauth
from interview_api.routes import auth, internal, problems, sessions
from interview_api.scoring_jobs import ScoringJobs
from interview_api.settings import Settings

log = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    *,
    scoring_client: AsyncOpenAI | None = None,
    dispatcher: AgentDispatcher | None = None,
) -> FastAPI:
    """`scoring_client` and `dispatcher` are for tests (a fake LLM, no LiveKit server)."""
    settings = settings or Settings()  # values come from env/.env

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Fail fast on bad content: a broken problem file should stop the deploy, not a session.
        app.state.content = load_content(settings.content_dir)
        app.state.llm_config = load_llm_config()
        engine = create_async_engine(settings.database_url, pool_pre_ping=True)
        app.state.sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
        # One client per LLM provider for the process; tests inject a fake scoring client.
        llm_clients = LLMClients(app.state.llm_config)
        if scoring_client is not None:
            site = app.state.llm_config.call_sites[CallSite.SCORING]
            route: Route = [(scoring_client, site)]
        else:
            route = llm_clients.route(CallSite.SCORING)
            if not route:  # no API key: debriefs fail with that reason instead of the API
                log.warning("scoring disabled: no scoring provider has an API key set")
        app.state.scoring = ScoringJobs(
            sessionmaker=app.state.sessionmaker,
            content=app.state.content,
            llm_config=app.state.llm_config,
            route=route,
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
            await llm_clients.aclose()
            await engine.dispose()

    app = FastAPI(title="Mock Interview API", lifespan=lifespan)
    app.state.settings = settings
    app.state.dispatcher = dispatcher or LiveKitDispatcher(settings)
    app.state.oauth = build_oauth(settings)  # config only; Authlib makes its own HTTP calls

    @app.get("/api/health", tags=["health"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    # Signed (not encrypted) cookie holding only the user id. HTTP-only; SameSite=Lax keeps it off
    # cross-site POSTs, and the JSON API needs a CORS preflight that nothing grants.
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_secret.get_secret_value(),
        session_cookie="kai_session",
        max_age=settings.session_max_age_days * 24 * 3600,
        same_site="lax",
        https_only=settings.cookie_secure,
    )

    app.include_router(auth.router)
    app.include_router(problems.router)
    app.include_router(sessions.router)
    app.include_router(internal.router)

    # Built frontend. Mounted last so /api/* routes win.
    if settings.web_dist_dir.is_dir():
        app.mount("/", StaticFiles(directory=settings.web_dist_dir, html=True), name="web")
    else:
        log.info("web build not found at %s; serving API only", settings.web_dist_dir)

    return app
