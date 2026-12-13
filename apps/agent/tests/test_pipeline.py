import pytest
from interview_agent.pipeline import missing_env
from interview_agent.settings import AgentSettings
from interview_core.llm import load_llm_config
from pydantic import SecretStr

ALL_KEYS = ["GROQ_API_KEY", "DEEPGRAM_API_KEY", "CARTESIA_API_KEY", "DEEPSEEK_API_KEY"]


@pytest.fixture(autouse=True)
def _no_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ALL_KEYS:
        monkeypatch.delenv(key, raising=False)


def _settings(**overrides: str) -> AgentSettings:
    return AgentSettings(_env_file=None, agent_api_token=SecretStr("t"), **overrides)  # type: ignore[call-arg]


def test_default_stack_needs_only_groq() -> None:
    # Groq STT + Groq interviewer LLM + self-hosted Kokoro: one key covers the whole call.
    assert missing_env(_settings(), load_llm_config()) == ["GROQ_API_KEY"]


def test_commercial_stack_lists_every_missing_key() -> None:
    settings = _settings(stt_provider="deepgram", tts_provider="cartesia")
    assert missing_env(settings, load_llm_config()) == [
        "CARTESIA_API_KEY",
        "DEEPGRAM_API_KEY",
        "GROQ_API_KEY",
    ]


def test_nothing_missing_when_keys_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "k")
    assert missing_env(_settings(), load_llm_config()) == []
