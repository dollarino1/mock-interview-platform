from pathlib import Path

from interview_core.dispatch import AGENT_NAME
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Read from the environment / .env. Paths are relative to the repo root."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    livekit_url: str
    livekit_api_key: str
    livekit_api_secret: SecretStr
    agent_api_token: SecretStr
    """Shared secret the agent sends as a Bearer token on /api/internal/* routes."""
    content_dir: Path = Path("content")
    web_dist_dir: Path = Path("apps/web/dist")
    agent_name: str = AGENT_NAME
    token_ttl_minutes: int = 90

    # --- auth (Phase 5) ---
    session_secret: SecretStr
    """Signs the session cookie. Long and random; rotating it signs everyone out."""
    public_url: str = "http://localhost:5173"
    """The origin users browse to (OAuth redirects come back here; /api is proxied in dev)."""
    cookie_secure: bool = False
    """Send the session cookie over HTTPS only. True in production."""
    session_max_age_days: int = 30
    github_client_id: str | None = None
    github_client_secret: SecretStr | None = None
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    dev_login: bool = False
    """POST /api/auth/dev-login signs in by email with no provider. Local development and tests
    only: never enable it where the API is reachable by others."""

    # --- guests: one free interview without signing in ---
    guest_session_limit: int = 1
    """Interviews a guest may start before being asked to sign in (lifetime of the guest)."""
    guest_sessions_per_ip_per_day: int = 3
    """New guest interviews per network per 24 h: clearing cookies doesn't mint free interviews."""

    end_grace_s: float = 90.0
    """After the candidate presses End, how long to wait for the agent's own finished report
    (sent after its final flush) before scoring anyway (it may have crashed)."""

    # --- usage caps (per user, rolling 24 h) ---
    daily_session_limit: int = 5
    daily_cost_limit_usd: float = 1.0
    """LLM spend (llm_calls.cost_usd, all call sites) across the user's sessions."""
