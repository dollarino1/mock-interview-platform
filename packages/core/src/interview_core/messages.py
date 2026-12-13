"""Messages between the browser and the agent, sent as LiveKit text streams.

Browser -> agent on `DATA_TOPIC`; agent -> browser on `AGENT_TOPIC`. Versioned by `v`: add fields,
don't rename. TS types are generated from this module.
"""

from typing import Annotated, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from interview_core.graph import MAX_COMPONENTS, MAX_NOTES, DesignGraph, NodeId, Point
from interview_core.phases import Phase

PROTOCOL_VERSION: Final = 1
DATA_TOPIC: Final = "kai.data"
"""LiveKit text-stream topic for browser -> agent messages. Text streams are chunked, so a large
board isn't limited by the ~15 KB data-packet size."""
AGENT_TOPIC: Final = "kai.events"
"""LiveKit text-stream topic for agent -> browser messages."""


class _Message(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, json_schema_serialization_defaults_required=True
    )

    v: Literal[1] = PROTOCOL_VERSION


class BoardUpdated(_Message):
    """Browser -> agent: the board changed (debounced). `rev` increases monotonically."""

    type: Literal["board.updated"] = "board.updated"
    rev: int = Field(ge=0)
    graph: DesignGraph
    layout: dict[NodeId, Point] = Field(default_factory=dict, max_length=MAX_COMPONENTS + MAX_NOTES)
    """Node positions, for replaying the board in the debrief. Never shown to an LLM."""


class ChatMessage(_Message):
    """Browser -> agent: the candidate typed instead of speaking."""

    type: Literal["chat.message"] = "chat.message"
    text: str = Field(min_length=1, max_length=4000)


DataMessage = Annotated[BoardUpdated | ChatMessage, Field(discriminator="type")]

data_message_adapter: TypeAdapter[DataMessage] = TypeAdapter(DataMessage)


def parse_data_message(payload: str | bytes) -> DataMessage:
    """Parse a `DATA_TOPIC` text-stream message. Raises pydantic.ValidationError on bad input."""
    return data_message_adapter.validate_json(payload)


class PhaseUpdated(_Message):
    """Agent -> browser: the interview phase and the clock. Sent on every phase change, at the end,
    and when the browser (re)joins.

    Times are durations, not timestamps, so browser and agent clocks needn't agree: the browser
    counts down from when it receives the message, and each update corrects any drift.
    """

    type: Literal["phase.updated"] = "phase.updated"
    phase: Phase
    step: int = Field(ge=1)
    """1-based position of `phase` in the interview."""
    steps: int = Field(ge=1)
    phase_remaining_s: float = Field(ge=0)
    """Soft budget left in this phase; 0 once it runs over (Kai moves on shortly)."""
    session_remaining_s: float = Field(ge=0)
    finished: bool = False
    """The interview is over: Kai says goodbye and leaves."""


class RequirementsUpdated(_Message):
    """Agent -> browser: the hidden requirements the candidate has learned so far, in reveal order.
    The full list every time (idempotent, safe to resend when the browser rejoins)."""

    type: Literal["requirements.updated"] = "requirements.updated"
    revealed: list[str] = Field(default_factory=list, max_length=50)


AgentMessage = Annotated[PhaseUpdated | RequirementsUpdated, Field(discriminator="type")]
"""Everything the agent sends on `AGENT_TOPIC`."""
