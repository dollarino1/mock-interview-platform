"""HTTP request/response bodies consumed by the browser (TS types are generated from these)."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from interview_core.debrief import Debrief
from interview_core.problem import Level, ProblemPublic
from interview_core.records import BoardRevision, PhaseRecord, TranscriptSegment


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


class DimensionInfo(BaseModel):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    id: str
    assesses: str


class RequirementOutcome(BaseModel):
    """A hidden requirement, and when the candidate learned it (None: it never came up)."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    number: int
    text: str
    revealed_ms: int | None


class DebriefView(BaseModel):
    """GET /api/sessions/{id}/debrief: everything the debrief page shows. Scores arrive once the
    scoring job is done; the session record (transcript, board, phases) is there from the start."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    status: "DebriefStatus"
    """not_started: the agent hasn't reported the session finished (still running, or crashed)."""
    error: str | None
    problem: ProblemPublic
    debrief: Debrief | None
    overall: float | None
    dimensions: list[DimensionInfo]
    strong_answer_includes: list[str]
    requirements: list[RequirementOutcome]
    transcript: list[TranscriptSegment]
    boards: list[BoardRevision]
    phases: list[PhaseRecord]


AuthProvider = Literal["github", "google"]


class UserPublic(BaseModel):
    """GET /api/me: the signed-in user."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    id: uuid.UUID
    email: str | None
    """None for guests."""
    name: str
    avatar_url: str | None
    is_guest: bool
    """Started an interview without signing in; signing in keeps their interviews."""


class AuthConfig(BaseModel):
    """GET /api/auth/config: which sign-in options this deployment offers."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    providers: list[AuthProvider]
    dev_login: bool


class Usage(BaseModel):
    """The signed-in user's use over the last 24 hours, against the deployment's caps."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    sessions: int
    session_limit: int
    cost_usd: float
    cost_limit_usd: float


DebriefStatus = Literal["pending", "running", "done", "failed", "not_started"]


class SessionSummary(BaseModel):
    """One past interview in the history list."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    session_id: uuid.UUID
    created_at: datetime
    level: Level
    problem_title: str
    debrief_status: DebriefStatus
    overall: float | None


class SessionHistory(BaseModel):
    """GET /api/sessions: the user's interviews, newest first, and their usage."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    sessions: list[SessionSummary]
    usage: Usage
