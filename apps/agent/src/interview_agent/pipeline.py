"""Builds the STT / LLM / TTS plugins for a session from settings and llm_config.yaml.

Each builder also returns a "provider/model" label, stored with every turn's latency so the
Phase 1 bake-off can group results by stack.
"""

import os
from dataclasses import dataclass
from typing import Any

from interview_core.llm import CallSite, LLMClients, LLMConfig
from livekit.agents import NOT_GIVEN, llm, stt, tts
from livekit.plugins import cartesia, deepgram, groq, openai

from interview_agent.settings import AgentSettings

KOKORO_SAMPLE_RATE = 24_000  # Kokoro's native rate; raw PCM is not resampled by the plugin


_STT_KEYS = {"groq": "GROQ_API_KEY", "deepgram": "DEEPGRAM_API_KEY"}
_TTS_KEYS = {"kokoro": None, "cartesia": "CARTESIA_API_KEY"}


def missing_env(settings: AgentSettings, config: LLMConfig) -> list[str]:
    """API-key env vars the configured stack needs but doesn't have. Checked at worker start, so a
    missing key stops the worker loudly instead of failing every job after dispatch."""
    needed = {
        _STT_KEYS[settings.stt_provider],
        _TTS_KEYS[settings.tts_provider],
        *(
            config.providers[config.call_sites[site].provider].api_key_env
            for site in (CallSite.INTERVIEWER, CallSite.OBSERVER)
        ),
    }
    return sorted(k for k in needed if k and not os.environ.get(k))


@dataclass(frozen=True)
class Labelled[T]:
    plugin: T
    label: str


def build_stt(settings: AgentSettings) -> Labelled[stt.STT[Any]]:
    match settings.stt_provider:
        case "groq":
            model = "whisper-large-v3-turbo"
            return Labelled(groq.STT(model=model, language="en"), f"groq/{model}")
        case "deepgram":
            model = "nova-3"
            return Labelled(deepgram.STT(model=model, language="en"), f"deepgram/{model}")


def build_tts(settings: AgentSettings) -> Labelled[tts.TTS[Any]]:
    match settings.tts_provider:
        case "kokoro":
            kokoro = openai.TTS(
                base_url=settings.kokoro_url,
                api_key="unused",  # self-hosted Kokoro-FastAPI doesn't check it
                model="kokoro",
                voice=settings.kokoro_voice,
                response_format="pcm",  # skip an encode/decode round trip on the hot path
                sample_rate=KOKORO_SAMPLE_RATE,
            )
            return Labelled(kokoro, f"kokoro/{settings.kokoro_voice}")
        case "cartesia":
            sonic = cartesia.TTS()
            return Labelled(sonic, f"cartesia/{sonic.model}")


@dataclass(frozen=True)
class InterviewerLLM:
    plugin: llm.LLM[Any]
    provider: str
    """The primary target (for the latency report); fallbacks show up per call in llm_calls."""
    model: str


FALLBACK_ATTEMPT_TIMEOUT_S = 5.0
FALLBACK_FIRST_TOKEN_TIMEOUT_S = 3.0
"""A voice turn can't wait long: move to the next provider if no token comes in this time."""


def build_interviewer_llm(clients: LLMClients) -> InterviewerLLM:
    """The interviewer LLM over the call site's route. With fallbacks configured, LiveKit's
    FallbackAdapter tries them in order when a provider errors or is too slow to start. Clients
    belong to `clients` (one per provider per process), closed with it on shutdown."""
    route = clients.route(CallSite.INTERVIEWER)
    if not route:
        raise RuntimeError("no interviewer provider has an API key set")
    plugins: list[llm.LLM[Any]] = [
        openai.LLM(
            model=site.model,
            client=client,
            max_completion_tokens=site.max_tokens,
            reasoning_effort=site.reasoning_effort or NOT_GIVEN,
        )
        for client, site in route
    ]
    plugin = (
        plugins[0]
        if len(plugins) == 1
        else llm.FallbackAdapter(
            plugins,
            attempt_timeout=FALLBACK_ATTEMPT_TIMEOUT_S,
            first_token_timeout=FALLBACK_FIRST_TOKEN_TIMEOUT_S,
        )
    )
    primary = route[0][1]
    return InterviewerLLM(plugin, primary.provider, primary.model)
