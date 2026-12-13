"""Per-call-site LLM configuration and OpenAI-compatible client construction."""

import os
from enum import StrEnum
from importlib.resources import files
from typing import Literal, Self

import yaml
from openai import AsyncOpenAI
from pydantic import BaseModel, ConfigDict, Field, model_validator


class CallSite(StrEnum):
    INTERVIEWER = "interviewer"
    OBSERVER = "observer"
    SCORING = "scoring"


class Price(BaseModel):
    """List price in USD per 1M tokens."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    input: float = Field(ge=0)
    output: float = Field(ge=0)
    cached_input: float | None = Field(default=None, ge=0)
    """Price for prompt-cache hits; None means the provider bills them as normal input."""


class Provider(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    base_url: str
    api_key_env: str
    prices: dict[str, Price] = {}


class CallSiteConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: str
    model: str
    max_tokens: int = Field(gt=0)
    reasoning_effort: Literal["low", "medium", "high"] | None = None


class LLMConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    providers: dict[str, Provider]
    call_sites: dict[CallSite, CallSiteConfig]

    @model_validator(mode="after")
    def _check_refs(self) -> Self:
        missing = [s for s in CallSite if s not in self.call_sites]
        if missing:
            raise ValueError(f"missing call sites: {missing}")
        for site, cfg in self.call_sites.items():
            if cfg.provider not in self.providers:
                raise ValueError(f"call site {site}: unknown provider {cfg.provider!r}")
            if cfg.model not in self.providers[cfg.provider].prices:
                # Cost per session is tracked from day one: no price, no deploy.
                raise ValueError(f"call site {site}: no price for {cfg.provider}/{cfg.model}")
        return self

    def cost_usd(
        self,
        provider: str,
        model: str,
        *,
        input_tokens: int,
        cached_input_tokens: int,
        output_tokens: int,
    ) -> float | None:
        """List-price cost of one call, or None if the model has no configured price."""
        p = self.providers.get(provider)
        price = p.prices.get(model) if p else None
        if price is None:
            return None
        cached_rate = price.input if price.cached_input is None else price.cached_input
        uncached = input_tokens - cached_input_tokens
        return (
            uncached * price.input
            + cached_input_tokens * cached_rate
            + output_tokens * price.output
        ) / 1_000_000


class LLMCall(BaseModel):
    """Usage of one LLM request, logged for cost (llm_calls)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    request_id: str = Field(min_length=1, max_length=200)
    call_site: CallSite
    provider: str
    model: str
    input_tokens: int = Field(ge=0)
    cached_input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    ttft_ms: float | None = Field(default=None, ge=0)
    """None when the call produced no tokens (e.g. cancelled by barge-in before the first one)."""
    duration_ms: float = Field(ge=0)
    cancelled: bool


def load_llm_config(text: str | None = None) -> LLMConfig:
    """Load the packaged llm_config.yaml (or the given YAML text)."""
    if text is None:
        text = files("interview_core").joinpath("llm_config.yaml").read_text(encoding="utf-8")
    return LLMConfig.model_validate(yaml.safe_load(text))


def client_for(config: LLMConfig, site: CallSite) -> tuple[AsyncOpenAI, CallSiteConfig]:
    """Return an OpenAI-compatible client for `site` plus its settings.

    Create one client per process and close it on shutdown (`await client.close()`).
    """
    site_cfg = config.call_sites[site]
    provider = config.providers[site_cfg.provider]
    api_key = os.environ.get(provider.api_key_env)
    if not api_key:
        raise RuntimeError(f"{provider.api_key_env} is not set (needed for {site} LLM calls)")
    return AsyncOpenAI(base_url=provider.base_url, api_key=api_key), site_cfg
