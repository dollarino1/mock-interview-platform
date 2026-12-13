"""Users and the session cookie.

Sign-in (OAuth in routes/auth.py, or the dev login) ends in `sign_in()`: find or create the user
and put its id in the signed session cookie (Starlette SessionMiddleware, HTTP-only, SameSite=Lax).
Routes that need a user depend on `CurrentUserDep`, which answers 401 when nobody is signed in.

Linking: a (provider, subject) identity belongs to exactly one user. A new identity whose verified
email matches an existing user is linked to that user, so GitHub and Google with the same email
are one account. Providers only report verified emails here (see routes/auth.py).
"""

import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from interview_core.api_schema import AuthProvider, UserPublic
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from interview_api.db import UserIdentityRow, UserRow
from interview_api.deps import DbDep

SESSION_USER_KEY = "user_id"


async def find_or_create_user(
    db: AsyncSession,
    *,
    provider: AuthProvider | str,
    subject: str,
    email: str,
    name: str = "",
    avatar_url: str | None = None,
) -> UserRow:
    """The user behind this sign-in, created or linked as needed. Refreshes name and avatar."""
    email = email.strip().lower()
    identity = await db.get(UserIdentityRow, (provider, subject))
    user = await db.get(UserRow, identity.user_id) if identity else None
    if user is None:
        user = await db.scalar(select(UserRow).where(UserRow.email == email))
    if user is None:
        user = UserRow(id=uuid.uuid4(), email=email, name=name, avatar_url=avatar_url)
        db.add(user)
        await db.flush()
    if identity is None:
        db.add(UserIdentityRow(provider=provider, subject=subject, user_id=user.id))
    user.name = name or user.name
    user.avatar_url = avatar_url or user.avatar_url
    await db.commit()
    return user


def sign_in(request: Request, user: UserRow) -> None:
    request.session.clear()  # a fresh session on every sign-in
    request.session[SESSION_USER_KEY] = str(user.id)


def sign_out(request: Request) -> None:
    request.session.clear()


async def current_user(request: Request, db: DbDep) -> UserRow:
    raw = request.session.get(SESSION_USER_KEY)
    try:
        user_id = uuid.UUID(raw) if raw else None
    except ValueError:
        user_id = None
    user = await db.get(UserRow, user_id) if user_id else None
    if user is None:
        sign_out(request)  # a stale cookie (user deleted, secret rotated) is just signed out
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "sign in first")
    return user


CurrentUserDep = Annotated[UserRow, Depends(current_user)]


def public(user: UserRow) -> UserPublic:
    return UserPublic(id=user.id, email=user.email, name=user.name, avatar_url=user.avatar_url)
