import json
from typing import get_args

import pytest
from interview_core.messages import (
    AGENT_TOPIC,
    DATA_TOPIC,
    BoardUpdated,
    ChatMessage,
    PhaseUpdated,
    RequirementsUpdated,
    parse_data_message,
)
from interview_core.phases import Phase
from interview_core.scripts.export_schema import Contracts
from pydantic import ValidationError


def test_board_updated_round_trip() -> None:
    payload = {
        "v": 1,
        "type": "board.updated",
        "rev": 3,
        "graph": {
            "components": [
                {"id": "c1", "kind": "cache", "label": "Geo Index", "tags": ["TTL"]},
                {"id": "c2", "kind": "database", "label": "Checkins"},
            ],
            "connections": [{"source": "c1", "target": "c2"}],
            "notes": [{"id": "n1", "text": "geohash sharding"}],
        },
        "layout": {"c1": {"x": 0, "y": 10.5}},
    }
    msg = parse_data_message(json.dumps(payload).encode())
    assert isinstance(msg, BoardUpdated)
    assert msg.graph.components[0].kind == "cache"
    assert msg.graph.connections[0].label == ""
    assert msg.layout["c1"].y == 10.5


def test_parses_text_stream_payload() -> None:
    msg = parse_data_message('{"v": 1, "type": "chat.message", "text": "hi"}')
    assert isinstance(msg, ChatMessage)


def test_chat_message() -> None:
    msg = parse_data_message(b'{"v": 1, "type": "chat.message", "text": "hi"}')
    assert isinstance(msg, ChatMessage)


@pytest.mark.parametrize(
    "payload",
    [
        b'{"v": 1, "type": "nope"}',  # unknown type
        b'{"v": 2, "type": "chat.message", "text": "hi"}',  # future version
        b'{"v": 1, "type": "chat.message", "text": ""}',  # empty text
        b'{"v": 1, "type": "board.updated", "rev": 1, "graph": {"components": '
        b'[{"id": "a", "kind": "spaceship", "label": "x"}]}}',  # unknown component kind
        b"not json",
    ],
)
def test_rejects_invalid(payload: bytes) -> None:
    with pytest.raises(ValidationError):
        parse_data_message(payload)


def test_exported_topic_matches() -> None:
    # The browser's DATA_TOPIC constant is typed from this literal (generated contracts.ts).
    assert get_args(Contracts.model_fields["data_topic"].annotation) == (DATA_TOPIC,)


def test_exported_agent_topic_matches() -> None:
    assert get_args(Contracts.model_fields["agent_topic"].annotation) == (AGENT_TOPIC,)
    assert AGENT_TOPIC != DATA_TOPIC


def test_phase_updated_round_trip() -> None:
    msg = PhaseUpdated(
        phase=Phase.ESTIMATION, step=3, steps=6, phase_remaining_s=42.5, session_remaining_s=1500
    )
    data = json.loads(msg.model_dump_json())
    assert data == {
        "v": 1,
        "type": "phase.updated",
        "phase": "estimation",
        "step": 3,
        "steps": 6,
        "phase_remaining_s": 42.5,
        "session_remaining_s": 1500,
        "finished": False,
    }
    assert PhaseUpdated.model_validate(data) == msg


def test_requirements_updated_round_trip() -> None:
    msg = RequirementsUpdated(revealed=["Links can expire"])
    assert json.loads(msg.model_dump_json()) == {
        "v": 1,
        "type": "requirements.updated",
        "revealed": ["Links can expire"],
    }
