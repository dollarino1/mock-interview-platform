from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class AgentSettings(BaseSettings):
    """Read from the environment / .env. Provider API keys (GROQ_API_KEY, ...) are read by the
    plugins themselves from the environment, so they aren't duplicated here."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    content_dir: Path = Path("content")
    api_url: str = "http://127.0.0.1:8010"
    agent_api_token: SecretStr

    stt_provider: Literal["groq", "deepgram"] = "groq"
    tts_provider: Literal["kokoro", "cartesia"] = "kokoro"
    kokoro_url: str = "http://localhost:8880/v1"
    kokoro_voice: str = "am_michael"
