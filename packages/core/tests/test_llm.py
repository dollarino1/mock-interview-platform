import asyncio

import pytest
from interview_core.llm import CallSite, client_for, load_llm_config


def test_packaged_config_is_valid() -> None:
    config = load_llm_config()
    assert set(config.call_sites) == set(CallSite)


def test_unknown_provider_rejected() -> None:
    text = """
providers: {groq: {base_url: "http://x", api_key_env: K, prices: {m: {input: 1, output: 1}}}}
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
    # Whatever provider the shipped config picks for scoring, the client points at its base URL.
    config = load_llm_config()
    provider = config.providers[config.call_sites[CallSite.SCORING].provider]
    monkeypatch.setenv(provider.api_key_env, "k")
    client, cfg = client_for(config, CallSite.SCORING)
    assert str(client.base_url).rstrip("/") == provider.base_url.rstrip("/")
    assert cfg.provider == config.call_sites[CallSite.SCORING].provider
    asyncio.run(client.close())


def test_call_site_model_without_price_rejected() -> None:
    text = """
providers: {groq: {base_url: "http://x", api_key_env: K, prices: {m: {input: 1, output: 1}}}}
call_sites:
  interviewer: {provider: groq, model: m, max_tokens: 1}
  observer: {provider: groq, model: m, max_tokens: 1}
  scoring: {provider: groq, model: unpriced, max_tokens: 1}
"""
    with pytest.raises(ValueError, match="no price for groq/unpriced"):
        load_llm_config(text)


def test_cost_bills_cached_tokens_at_cache_rate() -> None:
    text = """
providers:
  p:
    base_url: "http://x"
    api_key_env: K
    prices:
      m: {input: 2.0, cached_input: 0.5, output: 10.0}
      plain: {input: 2.0, output: 10.0}
call_sites:
  interviewer: {provider: p, model: m, max_tokens: 1}
  observer: {provider: p, model: m, max_tokens: 1}
  scoring: {provider: p, model: m, max_tokens: 1}
"""
    config = load_llm_config(text)
    tokens = {"input_tokens": 1_000_000, "cached_input_tokens": 400_000, "output_tokens": 100_000}
    # 600k uncached * $2 + 400k cached * $0.5 + 100k out * $10
    assert config.cost_usd("p", "m", **tokens) == pytest.approx(1.2 + 0.2 + 1.0)
    # no cache price: cached tokens billed as normal input
    assert config.cost_usd("p", "plain", **tokens) == pytest.approx(2.0 + 1.0)
    assert config.cost_usd("p", "unknown", **tokens) is None
    assert config.cost_usd("nope", "m", **tokens) is None
