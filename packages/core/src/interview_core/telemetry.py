"""Agent → API telemetry: per-call LLM usage (cost) and per-turn voice latency.

Both records carry a natural key so the agent can retry a batch safely: the API inserts with
ON CONFLICT DO NOTHING on (session_id, request_id) and (session_id, seq).
"""

from pydantic import BaseModel, ConfigDict, Field

from interview_core.llm import CallSite


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class LLMCall(_Record):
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


class TurnLatency(_Record):
    """One candidate turn → Kai reply. All delays in milliseconds; None = not measured this turn."""

    seq: int = Field(ge=0)
    speech_id: str | None = None
    end_of_turn_ms: float | None = Field(default=None, ge=0)
    """End of candidate speech (VAD) → turn detector decides the turn is over."""
    transcription_ms: float | None = Field(default=None, ge=0)
    llm_ttft_ms: float | None = Field(default=None, ge=0)
    tts_ttfb_ms: float | None = Field(default=None, ge=0)
    voice_to_voice_ms: float | None = Field(default=None, ge=0)
    """End of candidate speech → Kai's first audio frame published. The Phase 1 headline number."""
    interrupted: bool
    stt: str
    llm: str
    tts: str


class TelemetryBatch(_Record):
    llm_calls: list[LLMCall] = Field(default_factory=list, max_length=500)
    turns: list[TurnLatency] = Field(default_factory=list, max_length=500)
