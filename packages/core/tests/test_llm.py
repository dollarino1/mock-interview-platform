import asyncio
import json
from typing import Any

import httpx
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


def _fake(status: int, calls: list[str], name: str) -> Any:
    from openai import AsyncOpenAI

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(name)
        if status != 200:
            return httpx.Response(status, json={"error": {"message": f"{name} says {status}"}})
        return httpx.Response(
            200,
            json={
                "id": f"{name}-1",
                "object": "chat.completion",
                "created": 0,
                "model": "m",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": '{"ok": true}'},
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12},
            },
        )

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return AsyncOpenAI(
        base_url=f"http://{name}.test/v1", api_key="k", http_client=http, max_retries=0
    )


def _site(provider: str) -> Any:
    from interview_core.llm import CallSiteConfig

    return CallSiteConfig(provider=provider, model="m", max_tokens=10)


def _two(first: int, second: int, calls: list[str]) -> list[Any]:
    """groq (answers `first`), then backup (answers `second`)."""
    return [
        (_fake(first, calls, "groq"), _site("groq")),
        (_fake(second, calls, "backup"), _site("backup")),
    ]


def _call(route: Any) -> Any:
    from interview_core.llm import structured_call

    return asyncio.run(
        structured_call(route, CallSite.OBSERVER, system="s", user="u", parse=json.loads)
    )


@pytest.mark.parametrize("status", [503, 429])
def test_outages_and_rate_limits_fail_over_to_the_next_provider(status: int) -> None:
    calls: list[str] = []
    route = [
        (_fake(status, calls, "groq"), _site("groq")),
        (_fake(200, calls, "backup"), _site("backup")),
    ]
    result = _call(route)
    assert result.value == {"ok": True} and calls == ["groq", "backup"]
    assert [c.provider for c in result.calls] == ["backup"]  # cost is logged for who answered


def test_a_bad_request_does_not_fail_over() -> None:
    calls: list[str] = []
    route = [
        (_fake(400, calls, "groq"), _site("groq")),
        (_fake(200, calls, "backup"), _site("backup")),
    ]
    result = _call(route)
    assert result.value is None and calls == ["groq"] and "BadRequestError" in result.error


def test_when_every_provider_is_down_the_error_names_each() -> None:
    calls: list[str] = []
    route = [
        (_fake(503, calls, "groq"), _site("groq")),
        (_fake(502, calls, "backup"), _site("backup")),
    ]
    result = _call(route)
    assert result.value is None and "groq/m" in result.error and "backup/m" in result.error


def test_no_usable_provider_is_an_error_not_a_crash() -> None:
    assert "no observer provider" in _call([]).error


FALLBACK_CONFIG = """
providers:
  groq: {base_url: "http://g", api_key_env: GROQ_KEY_T, prices: {m: {input: 1, output: 1}}}
  backup: {base_url: "http://b", api_key_env: BACKUP_KEY_T, prices: {m2: {input: 2, output: 2}}}
call_sites:
  interviewer: {provider: groq, model: m, max_tokens: 1, fallbacks: [{provider: backup, model: m2}]}
  observer: {provider: groq, model: m, max_tokens: 1}
  scoring: {provider: groq, model: m, max_tokens: 1}
"""


def test_fallbacks_are_validated_like_the_primary() -> None:
    config = load_llm_config(FALLBACK_CONFIG)
    targets = config.call_sites[CallSite.INTERVIEWER].targets()
    assert [(t.provider, t.model) for t in targets] == [("groq", "m"), ("backup", "m2")]
    with pytest.raises(ValueError, match="no price for backup/unpriced"):
        load_llm_config(FALLBACK_CONFIG.replace("model: m2}", "model: unpriced}"))
    with pytest.raises(ValueError, match="unknown provider 'nope'"):
        load_llm_config(
            FALLBACK_CONFIG.replace("provider: backup, model: m2", "provider: nope, model: m2")
        )


def test_route_skips_providers_without_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    from interview_core.llm import LLMClients

    monkeypatch.setenv("GROQ_KEY_T", "k")
    monkeypatch.delenv("BACKUP_KEY_T", raising=False)
    clients = LLMClients(load_llm_config(FALLBACK_CONFIG))
    assert [site.provider for _, site in clients.route(CallSite.INTERVIEWER)] == ["groq"]
    monkeypatch.setenv("BACKUP_KEY_T", "k")
    assert [site.provider for _, site in clients.route(CallSite.INTERVIEWER)] == ["groq", "backup"]
    asyncio.run(clients.aclose())
