"""Sign-in, sign-out and the current user.

OAuth (GitHub, Google) lives here too; a provider is offered only when its client id and secret are
configured. The dev login signs in by email with no provider and exists only when DEV_LOGIN=true.
"""

import logging

from authlib.integrations.starlette_client import OAuthError, StarletteOAuth2App
from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from interview_core.api_schema import AuthConfig, AuthProvider, UserPublic
from pydantic import BaseModel, EmailStr

from interview_api import oauth
from interview_api.auth import CurrentUserDep, find_or_create_user, public, sign_in, sign_out
from interview_api.deps import DbDep, SettingsDep
from interview_api.settings import Settings

log = logging.getLogger(__name__)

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


def _client(request: Request, provider: AuthProvider) -> StarletteOAuth2App:
    client = request.app.state.oauth.create_client(provider)
    if client is None:  # not configured on this deployment
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{provider} sign-in is not enabled")
    app: StarletteOAuth2App = client
    return app


@router.get("/auth/login/{provider}")
async def oauth_login(provider: AuthProvider, request: Request, settings: SettingsDep) -> Response:
    """Redirects to the provider; it sends the user back to /api/auth/callback/{provider}."""
    redirect_uri = f"{settings.public_url.rstrip('/')}/api/auth/callback/{provider}"
    response: Response = await _client(request, provider).authorize_redirect(request, redirect_uri)
    return response


@router.get("/auth/callback/{provider}")
async def oauth_callback(
    provider: AuthProvider, request: Request, db: DbDep, settings: SettingsDep
) -> RedirectResponse:
    home = settings.public_url.rstrip("/") + "/"
    client = _client(request, provider)
    try:
        token = await client.authorize_access_token(request)  # also checks the state parameter
    except OAuthError as e:
        log.warning("%s sign-in failed: %s", provider, e.error)
        return RedirectResponse(f"{home}?auth_error=failed", status.HTTP_303_SEE_OTHER)
    profile = await oauth.fetch_profile(provider, client, token)
    if profile is None:
        return RedirectResponse(f"{home}?auth_error=no_verified_email", status.HTTP_303_SEE_OTHER)
    user = await find_or_create_user(
        db,
        provider=provider,
        subject=profile.subject,
        email=profile.email,
        name=profile.name,
        avatar_url=profile.avatar_url,
    )
    await sign_in(request, db, user)
    return RedirectResponse(home, status.HTTP_303_SEE_OTHER)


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
    await sign_in(request, db, user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request) -> Response:
    sign_out(request)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me")
async def me(user: CurrentUserDep) -> UserPublic:
    return public(user)
