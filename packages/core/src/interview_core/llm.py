"""Per-call-site LLM configuration and OpenAI-compatible client construction."""

import os
from enum import StrEnum
from importlib.resources import files
from typing import Self

import yaml
from openai import AsyncOpenAI
from pydantic import BaseModel, ConfigDict, Field, model_validator


class CallSite(StrEnum):
    INTERVIEWER = "interviewer"
    OBSERVER = "observer"
    SCORING = "scoring"


class Provider(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    base_url: str
    api_key_env: str


class CallSiteConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: str
    model: str
    max_tokens: int = Field(gt=0)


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
        return self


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
