"""Per-user usage over a rolling 24 hours, and the caps that limit it.

Two caps, both from settings: interviews started, and LLM spend (llm_calls.cost_usd for every call
site, scoring included) across the user's sessions started in the window. Cost is logged per call,
so the cap sees real spend rather than an estimate.
"""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from interview_core.api_schema import Usage
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from interview_api.db import InterviewSession, LLMCallRow
from interview_api.settings import Settings

WINDOW = timedelta(hours=24)


async def usage_for(
    db: AsyncSession, user_id: uuid.UUID, settings: Settings, now: datetime | None = None
) -> Usage:
    since = (now or datetime.now(UTC)) - WINDOW
    recent = (InterviewSession.user_id == user_id) & (InterviewSession.created_at >= since)
    sessions = await db.scalar(select(func.count()).select_from(InterviewSession).where(recent))
    cost = await db.scalar(
        select(func.coalesce(func.sum(LLMCallRow.cost_usd), 0))
        .join(InterviewSession, InterviewSession.id == LLMCallRow.session_id)
        .where(recent)
    )
    return Usage(
        sessions=int(sessions or 0),
        session_limit=settings.daily_session_limit,
        cost_usd=round(float(cost or 0), 4),
        cost_limit_usd=settings.daily_cost_limit_usd,
    )


def enforce(usage: Usage) -> None:
    """429 when a cap is reached. Checked before a new interview starts, never mid-interview."""
    if usage.sessions >= usage.session_limit:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"You've started {usage.sessions} interviews in the last 24 hours (the limit is "
            f"{usage.session_limit}). Try again later.",
        )
    if usage.cost_usd >= usage.cost_limit_usd:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "You've reached today's usage limit. Try again later.",
        )
