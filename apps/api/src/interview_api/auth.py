"""Users and the session cookie.

Sign-in (OAuth in routes/auth.py, or the dev login) ends in `sign_in()`: find or create the user
and put its id in the signed session cookie (Starlette SessionMiddleware, HTTP-only, SameSite=Lax).
Routes that need a user depend on `CurrentUserDep`, which answers 401 when nobody is signed in.

Linking: a (provider, subject) identity belongs to exactly one user. A new identity whose verified
email matches an existing user is linked to that user, so GitHub and Google with the same email
are one account. Providers only report verified emails here (see oauth.py).

Guests: starting an interview without signing in creates a guest user (no email, no identity) and
signs the browser in as it, so ownership works the same way. When a guest signs in for real, their
interviews move to the real user and the guest is deleted.
"""

import hashlib
import hmac
import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from interview_core.api_schema import AuthProvider, UserPublic
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from interview_api.db import InterviewSession, UserIdentityRow, UserRow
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


async def create_guest(db: AsyncSession) -> UserRow:
    guest = UserRow(id=uuid.uuid4(), email=None, name="Guest", is_guest=True)
    db.add(guest)
    await db.commit()
    return guest


async def sign_in(request: Request, db: AsyncSession, user: UserRow) -> None:
    """Sign the browser in as `user`. A guest signed in on this browser hands over their
    interviews first, so a trial debrief isn't lost by signing up."""
    previous = await optional_user(request, db)
    if previous is not None and previous.is_guest and previous.id != user.id:
        await db.execute(
            update(InterviewSession)
            .where(InterviewSession.user_id == previous.id)
            .values(user_id=user.id)
        )
        await db.execute(delete(UserRow).where(UserRow.id == previous.id))
        await db.commit()
    request.session.clear()  # a fresh session on every sign-in
    request.session[SESSION_USER_KEY] = str(user.id)


def sign_out(request: Request) -> None:
    request.session.clear()


async def optional_user(request: Request, db: DbDep) -> UserRow | None:
    """The signed-in user (guest or not), or None. A stale or forged cookie counts as None."""
    raw = request.session.get(SESSION_USER_KEY)
    try:
        user_id = uuid.UUID(raw) if raw else None
    except ValueError:
        user_id = None
    user = await db.get(UserRow, user_id) if user_id else None
    if user is None and raw is not None:
        sign_out(request)  # user deleted, secret rotated: just signed out
    return user


async def current_user(request: Request, db: DbDep) -> UserRow:
    user = await optional_user(request, db)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "sign in first")
    return user


CurrentUserDep = Annotated[UserRow, Depends(current_user)]
OptionalUserDep = Annotated[UserRow | None, Depends(optional_user)]


def client_ip_hash(request: Request, secret: str) -> str | None:
    """HMAC of the client address: enough to count trials per network, useless to anyone else.
    Behind a reverse proxy, run uvicorn with --proxy-headers so this is the real client."""
    host = request.client.host if request.client else None
    if not host:
        return None
    return hmac.new(secret.encode(), host.encode(), hashlib.sha256).hexdigest()[:32]


def public(user: UserRow) -> UserPublic:
    return UserPublic(
        id=user.id,
        email=user.email,
        name=user.name,
        avatar_url=user.avatar_url,
        is_guest=user.is_guest,
    )
