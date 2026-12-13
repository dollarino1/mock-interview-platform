"""Metadata the API attaches to the agent dispatch (inside the candidate's LiveKit token)."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict

from interview_core.problem import Level

AGENT_NAME = "kai"


class DispatchMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    session_id: UUID
    problem_id: str
    level: Level
    resume: bool = False
    """A replacement agent for a session whose agent dropped: rebuild state from the API's
    records (GET /api/internal/sessions/{id}/state) and continue instead of starting over."""
