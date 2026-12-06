"""Messages exchanged over the LiveKit data channel (browser <-> agent).

Versioned by `v`. Add fields, don't rename. TS types are generated from this module.
"""

from typing import Annotated, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from interview_core.graph import DesignGraph

PROTOCOL_VERSION: Final = 1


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


class ChatMessage(_Message):
    """Browser -> agent: the candidate typed instead of speaking."""

    type: Literal["chat.message"] = "chat.message"
    text: str = Field(min_length=1, max_length=4000)


DataMessage = Annotated[BoardUpdated | ChatMessage, Field(discriminator="type")]

data_message_adapter: TypeAdapter[DataMessage] = TypeAdapter(DataMessage)


def parse_data_message(payload: bytes) -> DataMessage:
    """Parse a data-channel payload. Raises pydantic.ValidationError on bad input."""
    return data_message_adapter.validate_json(payload)
