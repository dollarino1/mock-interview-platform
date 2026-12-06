"""FastAPI dependencies. Process-wide resources live on app.state, set in the lifespan."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from interview_core.content import ContentBank
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from interview_api.settings import Settings


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_content(request: Request) -> ContentBank:
    content: ContentBank = request.app.state.content
    return content


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    sessionmaker: async_sessionmaker[AsyncSession] = request.app.state.sessionmaker
    async with sessionmaker() as session:
        yield session


SettingsDep = Annotated[Settings, Depends(get_settings)]
ContentDep = Annotated[ContentBank, Depends(get_content)]
DbDep = Annotated[AsyncSession, Depends(get_db)]
