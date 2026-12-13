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
