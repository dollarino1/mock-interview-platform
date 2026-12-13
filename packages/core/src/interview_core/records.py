"""Agent → API session records: transcript, board revisions, observations, LLM usage, latency.

Shipped in batches to `POST /api/internal/sessions/{id}/records`. Every record carries a natural
key so the agent can resend a batch safely: the API upserts on (session_id, key).
Times are milliseconds since the agent joined the session (`*_ms`).
"""

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from interview_core.graph import DesignGraph, NodeId, Point
from interview_core.llm import LLMCall
from interview_core.observer import Priority
from interview_core.phases import Phase


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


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


class TranscriptSegment(_Record):
    seq: int = Field(ge=0)
    speaker: Literal["candidate", "kai"]
    text: str
    interrupted: bool = False
    created_ms: int = Field(ge=0)


class BoardRevision(_Record):
    rev: int = Field(ge=0)
    graph: DesignGraph
    layout: dict[NodeId, Point] = Field(default_factory=dict)
    created_ms: int = Field(ge=0)


class ObservationRecord(_Record):
    """A notable observer finding. Sent when queued, and again once Kai has used it."""

    id: uuid.UUID
    rev: int = Field(ge=0)
    """Board revision the observer looked at."""
    priority: Priority
    observation: str
    suggested_question: str
    rubric_dimension: str | None = None
    created_ms: int = Field(ge=0)
    used_ms: int | None = Field(default=None, ge=0)
    """When Kai brought it up (folded into a reply or said proactively); None = not (yet) used."""
    used_how: Literal["reply", "proactive"] | None = None


class PhaseRecord(_Record):
    """One step of the phase timeline: the session start, each phase change, and the end."""

    seq: int = Field(ge=0)
    phase: Phase
    """The phase entered (start/advance) or the one the interview ended in (finish)."""
    event: Literal["start", "advance", "finish"]
    reason: Literal["start", "time", "signal", "deadline"]
    """time/deadline: forced by the clock; signal: Kai's phase_done tool."""
    at_ms: int = Field(ge=0)


class RequirementRecord(_Record):
    """A hidden requirement the candidate was told (all of them at t=0 on upfront levels)."""

    number: int = Field(ge=1)
    """1-based, as numbered in Kai's prompt."""
    text: str
    revealed_ms: int = Field(ge=0)


class SessionRecords(_Record):
    llm_calls: list[LLMCall] = Field(default_factory=list, max_length=500)
    turns: list[TurnLatency] = Field(default_factory=list, max_length=500)
    transcript: list[TranscriptSegment] = Field(default_factory=list, max_length=500)
    board_revisions: list[BoardRevision] = Field(default_factory=list, max_length=100)
    observations: list[ObservationRecord] = Field(default_factory=list, max_length=100)
    phases: list[PhaseRecord] = Field(default_factory=list, max_length=50)
    requirements: list[RequirementRecord] = Field(default_factory=list, max_length=50)

    @property
    def is_empty(self) -> bool:
        return not (
            self.llm_calls
            or self.turns
            or self.transcript
            or self.board_revisions
            or self.observations
            or self.phases
            or self.requirements
        )


class SessionState(_Record):
    """What a replacement agent needs to continue a session (GET .../state). Times are session
    milliseconds, like every record; `elapsed_ms` is how far into the session we are now."""

    elapsed_ms: int = Field(ge=0)
    transcript: list[TranscriptSegment]
    phases: list[PhaseRecord]
    revealed: list[int]
    """Hidden requirement numbers already told to the candidate."""
    next_turn_seq: int = Field(ge=0)
    """Sequence numbers continue: a restarted seq would collide with saved rows and be dropped."""
