"""FastAPI dependencies. Process-wide resources live on app.state, set in the lifespan."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from interview_core.content import ContentBank
from interview_core.llm import LLMConfig
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from interview_api.scoring_jobs import ScoringJobs
from interview_api.settings import Settings


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_content(request: Request) -> ContentBank:
    content: ContentBank = request.app.state.content
    return content


def get_llm_config(request: Request) -> LLMConfig:
    config: LLMConfig = request.app.state.llm_config
    return config


def get_scoring(request: Request) -> ScoringJobs:
    jobs: ScoringJobs = request.app.state.scoring
    return jobs


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    sessionmaker: async_sessionmaker[AsyncSession] = request.app.state.sessionmaker
    async with sessionmaker() as session:
        yield session


SettingsDep = Annotated[Settings, Depends(get_settings)]
ContentDep = Annotated[ContentBank, Depends(get_content)]
LLMConfigDep = Annotated[LLMConfig, Depends(get_llm_config)]
DbDep = Annotated[AsyncSession, Depends(get_db)]
ScoringDep = Annotated[ScoringJobs, Depends(get_scoring)]
