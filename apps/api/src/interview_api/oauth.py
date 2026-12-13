"""GitHub and Google OAuth clients (Authlib), and reading a verified identity from each.

Only verified emails are used: they are what links a GitHub and a Google sign-in to one user
(auth.find_or_create_user), so an unverified email could hand someone another person's account.
"""

from dataclasses import dataclass

from authlib.integrations.starlette_client import OAuth, StarletteOAuth2App
from interview_core.api_schema import AuthProvider
from pydantic import BaseModel, ConfigDict

from interview_api.settings import Settings


@dataclass(frozen=True)
class OAuthProfile:
    subject: str
    """The provider's stable user id (never the email, which can change)."""
    email: str
    name: str
    avatar_url: str | None


class _GitHubUser(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int
    login: str
    name: str | None = None
    avatar_url: str | None = None


class _GitHubEmail(BaseModel):
    model_config = ConfigDict(extra="ignore")

    email: str
    primary: bool
    verified: bool


class _GoogleClaims(BaseModel):
    model_config = ConfigDict(extra="ignore")

    sub: str
    email: str
    email_verified: bool = False
    name: str = ""
    picture: str | None = None


def build_oauth(settings: Settings) -> OAuth:
    """Registers only the providers whose client id and secret are configured."""
    oauth = OAuth()
    if settings.github_client_id and settings.github_client_secret:
        oauth.register(
            name="github",
            client_id=settings.github_client_id,
            client_secret=settings.github_client_secret.get_secret_value(),
            access_token_url="https://github.com/login/oauth/access_token",
            authorize_url="https://github.com/login/oauth/authorize",
            api_base_url="https://api.github.com/",
            client_kwargs={"scope": "read:user user:email"},
        )
    if settings.google_client_id and settings.google_client_secret:
        oauth.register(
            name="google",
            client_id=settings.google_client_id,
            client_secret=settings.google_client_secret.get_secret_value(),
            server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
            client_kwargs={"scope": "openid email profile"},
        )
    return oauth


async def fetch_profile(
    provider: AuthProvider, client: StarletteOAuth2App, token: dict[str, object]
) -> OAuthProfile | None:
    """The signed-in identity, or None when the provider has no verified email for it."""
    if provider == "google":
        claims = _GoogleClaims.model_validate(token.get("userinfo") or {})
        if not claims.email_verified:
            return None
        return OAuthProfile(claims.sub, claims.email, claims.name, claims.picture)

    user = _GitHubUser.model_validate((await client.get("user", token=token)).json())
    emails = [
        _GitHubEmail.model_validate(e)
        for e in (await client.get("user/emails", token=token)).json()
    ]
    primary = next((e for e in emails if e.primary and e.verified), None)
    if primary is None:
        return None
    return OAuthProfile(str(user.id), primary.email, user.name or user.login, user.avatar_url)
