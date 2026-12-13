"""Per-call-site LLM configuration and OpenAI-compatible client construction."""

import logging
import os
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from importlib.resources import files
from typing import Literal, Self

import openai
import yaml
from openai import AsyncOpenAI, omit
from openai.types.chat import ChatCompletion, ChatCompletionMessageParam
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

log = logging.getLogger(__name__)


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


class ModelRef(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: str
    model: str


class CallSiteConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: str
    model: str
    max_tokens: int = Field(gt=0)
    reasoning_effort: Literal["low", "medium", "high"] | None = None
    fallbacks: list[ModelRef] = []
    """Tried in order when the primary is down or rate-limited (see FAILOVER_ERRORS)."""

    def targets(self) -> list["CallSiteConfig"]:
        """The primary, then each fallback with the same token and reasoning settings."""
        return [self] + [
            self.model_copy(update={"provider": f.provider, "model": f.model, "fallbacks": []})
            for f in self.fallbacks
        ]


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
            for target in cfg.targets():  # fallbacks are billed too: same rules
                if target.provider not in self.providers:
                    raise ValueError(f"call site {site}: unknown provider {target.provider!r}")
                if target.model not in self.providers[target.provider].prices:
                    # Cost per session is tracked from day one: no price, no deploy.
                    raise ValueError(
                        f"call site {site}: no price for {target.provider}/{target.model}"
                    )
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
    """An OpenAI-compatible client for `site`'s primary provider, plus its settings. Prefer
    LLMClients, which also covers the fallbacks.

    Create one client per process and close it on shutdown (`await client.close()`).
    """
    site_cfg = config.call_sites[site]
    provider = config.providers[site_cfg.provider]
    api_key = os.environ.get(provider.api_key_env)
    if not api_key:
        raise RuntimeError(f"{provider.api_key_env} is not set (needed for {site} LLM calls)")
    return AsyncOpenAI(base_url=provider.base_url, api_key=api_key), site_cfg


Route = Sequence[tuple[AsyncOpenAI, CallSiteConfig]]
"""Ordered (client, settings) targets for one call site: the primary first, then fallbacks."""


class LLMClients:
    """One AsyncOpenAI per provider per process, created on first use; close on shutdown."""

    def __init__(self, config: LLMConfig) -> None:
        self.config = config
        self._clients: dict[str, AsyncOpenAI] = {}

    def client(self, provider: str) -> AsyncOpenAI | None:
        """None when the provider's API key isn't set (that target is skipped)."""
        if provider not in self._clients:
            p = self.config.providers[provider]
            api_key = os.environ.get(p.api_key_env)
            if not api_key:
                return None
            self._clients[provider] = AsyncOpenAI(base_url=p.base_url, api_key=api_key)
        return self._clients[provider]

    def route(self, site: CallSite) -> list[tuple[AsyncOpenAI, CallSiteConfig]]:
        """Targets whose keys are set, in order. Empty if none are usable."""
        route = []
        for target in self.config.call_sites[site].targets():
            client = self.client(target.provider)
            if client is None:
                log.warning(
                    "%s: skipping %s/%s, its API key isn't set", site, target.provider, target.model
                )
                continue
            route.append((client, target))
        return route

    def missing_keys(self, site: CallSite) -> list[str]:
        """API-key env vars of the site's *primary* provider that aren't set."""
        p = self.config.providers[self.config.call_sites[site].provider]
        return [] if os.environ.get(p.api_key_env) else [p.api_key_env]

    async def aclose(self) -> None:
        for client in self._clients.values():
            await client.close()
        self._clients.clear()


def usage_of(
    resp: ChatCompletion, call_site: CallSite, site: CallSiteConfig, started: float
) -> LLMCall:
    """Usage of one non-streamed call, for cost logging (llm_calls)."""
    u = resp.usage
    cached = 0
    if u and u.prompt_tokens_details and u.prompt_tokens_details.cached_tokens:
        cached = u.prompt_tokens_details.cached_tokens
    return LLMCall(
        request_id=resp.id or f"{call_site}-{started}",
        call_site=call_site,
        provider=site.provider,
        model=site.model,
        input_tokens=u.prompt_tokens if u else 0,
        cached_input_tokens=cached,
        output_tokens=u.completion_tokens if u else 0,
        ttft_ms=None,  # not streamed: nobody is waiting on the first token
        duration_ms=(time.perf_counter() - started) * 1000,
        cancelled=False,
    )


@dataclass
class StructuredResult[T]:
    value: T | None
    """None when the call failed or the output stayed invalid after the retry."""
    calls: list[LLMCall] = field(default_factory=list)
    error: str | None = None


def fails_over(error: openai.APIError) -> bool:
    """Worth trying the next provider: it's down, slow, overloaded or rate-limiting us. A 4xx
    other than 429 would fail the same way anywhere, so it doesn't fail over."""
    transient = (openai.APIConnectionError, openai.APITimeoutError, openai.RateLimitError)
    if isinstance(error, transient):
        return True
    return isinstance(error, openai.APIStatusError) and error.status_code >= 500


async def structured_call[T](
    route: Route,
    call_site: CallSite,
    *,
    system: str,
    user: str,
    parse: Callable[[str], T],
) -> StructuredResult[T]:
    """One JSON-mode call whose reply is checked by `parse` (raise ValueError to reject it).

    Each attempt goes down `route` (primary, then fallbacks) until a provider answers; outages
    and rate limits fail over, other API errors stop. A rejected reply gets one retry with the
    error, then the caller gets `value=None` and the error (CLAUDE.md: validate, retry once with
    the error, then fail loudly).
    """
    messages: list[ChatCompletionMessageParam] = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    result: StructuredResult[T] = StructuredResult(value=None)
    if not route:
        result.error = f"no {call_site} provider is configured with an API key"
        return result
    for _ in range(2):  # first try + one retry with the error
        resp = None
        failures = []
        for client, site in route:
            started = time.perf_counter()
            try:
                resp = await client.chat.completions.create(
                    model=site.model,
                    messages=messages,
                    max_completion_tokens=site.max_tokens,
                    reasoning_effort=site.reasoning_effort or omit,
                    response_format={"type": "json_object"},
                )
            except openai.APIError as e:
                failures.append(f"{site.provider}/{site.model}: {type(e).__name__}: {e}")
                if fails_over(e):
                    log.warning("%s: %s failed, trying the next provider", call_site, site.provider)
                    continue
            break
        if resp is None:
            result.error = "; ".join(failures)
            return result
        result.calls.append(usage_of(resp, call_site, site, started))
        text = (resp.choices[0].message.content or "") if resp.choices else ""
        try:
            result.value = parse(text)
            result.error = None
            return result
        except ValueError as e:  # pydantic.ValidationError is a ValueError
            problem = e.errors(include_url=False) if isinstance(e, ValidationError) else str(e)
            result.error = f"invalid {call_site} output: {problem}"
            messages += [
                {"role": "assistant", "content": text},
                {
                    "role": "user",
                    "content": f"That reply was invalid: {problem}. "
                    "Reply again with only the JSON object described in the instructions.",
                },
            ]
    return result
