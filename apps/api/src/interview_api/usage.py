"""Per-user usage, and the caps that limit it.

Signed-in users: interviews started and LLM spend (llm_calls.cost_usd for every call site, scoring
included) over a rolling 24 hours. Cost is logged per call, so the cap sees real spend.

Guests: a lifetime allowance (GUEST_SESSION_LIMIT, one by default); after it, signing in is the
way to keep practising. New guest interviews are also capped per network per day, so clearing
cookies doesn't mint free interviews.
"""

from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from interview_core.api_schema import Usage
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from interview_api.db import InterviewSession, LLMCallRow, UserRow
from interview_api.settings import Settings

WINDOW = timedelta(hours=24)


async def usage_for(
    db: AsyncSession, user: UserRow, settings: Settings, now: datetime | None = None
) -> Usage:
    since = (now or datetime.now(UTC)) - WINDOW
    mine = InterviewSession.user_id == user.id
    # A guest's allowance is for their lifetime; a user's resets over a rolling day.
    counted = mine if user.is_guest else mine & (InterviewSession.created_at >= since)
    sessions = await db.scalar(select(func.count()).select_from(InterviewSession).where(counted))
    recent = mine & (InterviewSession.created_at >= since)
    cost = await db.scalar(
        select(func.coalesce(func.sum(LLMCallRow.cost_usd), 0))
        .join(InterviewSession, InterviewSession.id == LLMCallRow.session_id)
        .where(recent)
    )
    limit = settings.guest_session_limit if user.is_guest else settings.daily_session_limit
    return Usage(
        sessions=int(sessions or 0),
        session_limit=limit,
        cost_usd=round(float(cost or 0), 4),
        cost_limit_usd=settings.daily_cost_limit_usd,
    )


def enforce(usage: Usage, user: UserRow) -> None:
    """Checked before a new interview starts, never mid-interview. 403 means "sign in to keep
    going" (the browser shows sign-in); 429 means a real cap was reached."""
    if usage.sessions >= usage.session_limit:
        if user.is_guest:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "You've used your free interview. Sign in to keep practising; your debrief comes "
                "with you.",
            )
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


async def enforce_guest_network_limit(
    db: AsyncSession, ip_hash: str | None, settings: Settings, now: datetime | None = None
) -> None:
    """Free interviews started from this network in the last 24 h, across all guests."""
    if ip_hash is None:
        return
    since = (now or datetime.now(UTC)) - WINDOW
    count = await db.scalar(
        select(func.count())
        .select_from(InterviewSession)
        .join(UserRow, UserRow.id == InterviewSession.user_id)
        .where(
            UserRow.is_guest,
            InterviewSession.client_ip_hash == ip_hash,
            InterviewSession.created_at >= since,
        )
    )
    if (count or 0) >= settings.guest_sessions_per_ip_per_day:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many free interviews from your network today. Sign in to keep practising.",
        )
