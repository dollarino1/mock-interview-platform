"""Builds the STT / LLM / TTS plugins for a session from settings and llm_config.yaml.

Each builder also returns a "provider/model" label, stored with every turn's latency so the
Phase 1 bake-off can group results by stack.
"""

import os
from dataclasses import dataclass
from typing import Any

from interview_core.llm import CallSite, LLMConfig, client_for
from livekit.agents import NOT_GIVEN, llm, stt, tts
from livekit.plugins import cartesia, deepgram, groq, openai
from openai import AsyncOpenAI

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
    client: AsyncOpenAI
    """Owned by us, not the plugin (we passed it in): close it on job shutdown."""
    provider: str
    model: str


def build_interviewer_llm(config: LLMConfig) -> InterviewerLLM:
    client, site = client_for(config, CallSite.INTERVIEWER)
    plugin = openai.LLM(
        model=site.model,
        client=client,
        max_completion_tokens=site.max_tokens,
        reasoning_effort=site.reasoning_effort or NOT_GIVEN,
    )
    return InterviewerLLM(plugin, client, site.provider, site.model)
