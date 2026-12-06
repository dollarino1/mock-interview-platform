"""HTTP request/response bodies consumed by the browser (TS types are generated from these)."""

import uuid

from pydantic import BaseModel, ConfigDict

from interview_core.problem import Level, ProblemPublic


class CreateSessionRequest(BaseModel):
    level: Level
    problem_id: str | None = None  # random problem of `level` when omitted


class CreateSessionResponse(BaseModel):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    session_id: uuid.UUID
    room: str
    livekit_url: str
    token: str
    problem: ProblemPublic
