import asyncio

import pytest
from interview_core.llm import CallSite, client_for, load_llm_config


def test_packaged_config_is_valid() -> None:
    config = load_llm_config()
    assert set(config.call_sites) == set(CallSite)


def test_unknown_provider_rejected() -> None:
    text = """
providers: {groq: {base_url: "http://x", api_key_env: K}}
call_sites:
  interviewer: {provider: groq, model: m, max_tokens: 1}
  observer: {provider: groq, model: m, max_tokens: 1}
  scoring: {provider: nope, model: m, max_tokens: 1}
"""
    with pytest.raises(ValueError, match="unknown provider 'nope'"):
        load_llm_config(text)


def test_missing_api_key_is_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GROQ_API_KEY is not set"):
        client_for(load_llm_config(), CallSite.INTERVIEWER)


def test_client_uses_provider_base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "k")
    client, cfg = client_for(load_llm_config(), CallSite.SCORING)
    assert str(client.base_url).startswith("https://api.deepseek.com")
    assert cfg.provider == "deepseek"
    asyncio.run(client.close())
