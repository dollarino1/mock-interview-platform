"""Write the JSON Schema of browser-facing contracts for TS type generation.

Usage: uv run python -m interview_core.scripts.export_schema <out.json>
"""

import json
import sys
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, TypeAdapter

from interview_core.api_schema import (
    AuthConfig,
    CreateSessionRequest,
    CreateSessionResponse,
    DebriefView,
    SessionHistory,
    UserPublic,
)
from interview_core.messages import AgentMessage, DataMessage
from interview_core.problem import Level, ProblemPublic


class Contracts(BaseModel):
    """Wrapper so json-schema-to-typescript emits one file with every contract type."""

    data_message: DataMessage
    data_topic: Literal["kai.data"]
    """= messages.DATA_TOPIC, exported as a literal type so the browser's constant is checked."""
    agent_message: AgentMessage
    agent_topic: Literal["kai.events"]
    """= messages.AGENT_TOPIC, checked the same way."""
    problem: ProblemPublic
    level: Level
    create_session_request: CreateSessionRequest
    create_session_response: CreateSessionResponse
    debrief_view: DebriefView
    user: UserPublic
    auth_config: AuthConfig
    session_history: SessionHistory


def _drop_property_titles(node: Any) -> None:
    """Pydantic titles every field; json2ts would turn each into a noise alias (Id1, Label1...)."""
    if isinstance(node, dict):
        props = node.get("properties")
        if isinstance(props, dict):
            for prop in props.values():
                if isinstance(prop, dict):
                    prop.pop("title", None)
        for value in node.values():
            _drop_property_titles(value)
    elif isinstance(node, list):
        for item in node:
            _drop_property_titles(item)


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("usage: export_schema <out.json>")
    schema = TypeAdapter(Contracts).json_schema(mode="serialization")
    _drop_property_titles(schema)
    schema["title"] = "Contracts"
    out = Path(sys.argv[1])
    out.parent.mkdir(parents=True, exist_ok=True)
    # newline="\n": identical bytes on Windows and CI, so the "types up to date" check is stable.
    out.write_text(
        json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main()
