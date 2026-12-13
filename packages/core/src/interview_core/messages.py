"""Messages from the browser to the agent, sent as LiveKit text streams on `DATA_TOPIC`.

Versioned by `v`. Add fields, don't rename. TS types are generated from this module.
"""

from typing import Annotated, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from interview_core.graph import MAX_COMPONENTS, MAX_NOTES, DesignGraph, NodeId, Point

PROTOCOL_VERSION: Final = 1
DATA_TOPIC: Final = "kai.data"
"""LiveKit text-stream topic for browser -> agent messages. Text streams are chunked, so a large
board isn't limited by the ~15 KB data-packet size."""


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
