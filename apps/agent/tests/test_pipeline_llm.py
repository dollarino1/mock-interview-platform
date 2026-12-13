import asyncio

import pytest
from interview_agent.pipeline import build_interviewer_llm
from interview_core.llm import LLMClients, load_llm_config
from livekit.agents import llm

CONFIG = """
providers:
  groq: {base_url: "http://g", api_key_env: GROQ_KEY_T, prices: {m: {input: 1, output: 1}}}
  backup: {base_url: "http://b", api_key_env: BACKUP_KEY_T, prices: {m2: {input: 2, output: 2}}}
call_sites:
  interviewer: {provider: groq, model: m, max_tokens: 1, fallbacks: [{provider: backup, model: m2}]}
  observer: {provider: groq, model: m, max_tokens: 1}
  scoring: {provider: groq, model: m, max_tokens: 1}
"""


def test_interviewer_uses_livekit_fallback_adapter_when_a_fallback_is_usable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GROQ_KEY_T", "k")
    monkeypatch.setenv("BACKUP_KEY_T", "k")
    clients = LLMClients(load_llm_config(CONFIG))
    built = build_interviewer_llm(clients)
    assert isinstance(built.plugin, llm.FallbackAdapter)
    assert (built.provider, built.model) == ("groq", "m")  # the primary, for the latency report

    monkeypatch.delenv("BACKUP_KEY_T")
    alone = build_interviewer_llm(LLMClients(load_llm_config(CONFIG)))
    assert not isinstance(alone.plugin, llm.FallbackAdapter)  # nothing to fall back to
    asyncio.run(clients.aclose())


def test_no_interviewer_key_fails_at_job_start(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GROQ_KEY_T", raising=False)
    monkeypatch.delenv("BACKUP_KEY_T", raising=False)
    with pytest.raises(RuntimeError, match="no interviewer provider"):
        build_interviewer_llm(LLMClients(load_llm_config(CONFIG)))
