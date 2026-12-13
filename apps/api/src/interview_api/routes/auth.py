"""Sign-in, sign-out and the current user.

OAuth (GitHub, Google) lives here too; a provider is offered only when its client id and secret are
configured. The dev login signs in by email with no provider and exists only when DEV_LOGIN=true.
"""

from fastapi import APIRouter, HTTPException, Request, Response, status
from interview_core.api_schema import AuthConfig, AuthProvider, UserPublic
from pydantic import BaseModel, EmailStr

from interview_api.auth import CurrentUserDep, find_or_create_user, public, sign_in, sign_out
from interview_api.deps import DbDep, SettingsDep
from interview_api.settings import Settings

router = APIRouter(prefix="/api", tags=["auth"])


def enabled_providers(settings: Settings) -> list[AuthProvider]:
    providers: list[AuthProvider] = []
    if settings.github_client_id and settings.github_client_secret:
        providers.append("github")
    if settings.google_client_id and settings.google_client_secret:
        providers.append("google")
    return providers


@router.get("/auth/config")
async def auth_config(settings: SettingsDep) -> AuthConfig:
    return AuthConfig(providers=enabled_providers(settings), dev_login=settings.dev_login)


class DevLoginRequest(BaseModel):
    email: EmailStr
    name: str = ""


@router.post("/auth/dev-login", status_code=status.HTTP_204_NO_CONTENT)
async def dev_login(
    body: DevLoginRequest, request: Request, db: DbDep, settings: SettingsDep
) -> Response:
    if not settings.dev_login:
        raise HTTPException(status.HTTP_404_NOT_FOUND)  # doesn't exist unless enabled
    user = await find_or_create_user(
        db, provider="dev", subject=body.email.lower(), email=body.email, name=body.name
    )
    sign_in(request, user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request) -> Response:
    sign_out(request)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me")
async def me(user: CurrentUserDep) -> UserPublic:
    return public(user)
