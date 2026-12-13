import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from interview_core.llm import CallSite
from interview_core.problem import Level
from sqlalchemy import (
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class SessionStatus(StrEnum):
    CREATED = "created"
    ACTIVE = "active"
    ENDED = "ended"


class DebriefStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


def _str_enum(enum: type[StrEnum], name: str) -> Enum:
    """Store enum *values* as VARCHAR with a CHECK constraint (no native PG enum to migrate)."""
    return Enum(
        enum,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=20,
        values_callable=lambda e: [m.value for m in e],
    )


class UserRow(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str | None] = mapped_column(String(320), unique=True)
    """Verified email from the provider; links a GitHub and a Google login to one user. None for
    guests (unique still holds: Postgres allows many NULLs)."""
    is_guest: Mapped[bool] = mapped_column(default=False, server_default="false")
    """Created by starting an interview without signing in; merged into the real user on sign-in."""
    name: Mapped[str] = mapped_column(String(200), default="")
    avatar_url: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class UserIdentityRow(Base):
    """One sign-in method of a user: (provider, the provider's stable user id)."""

    __tablename__ = "user_identities"

    provider: Mapped[str] = mapped_column(String(20), primary_key=True)
    subject: Mapped[str] = mapped_column(String(200), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )


class InterviewSession(Base):
    __tablename__ = "interview_sessions"
    # History (newest first) and the 24 h usage caps both read by user and time.
    __table_args__ = (
        Index("ix_interview_sessions_user_created", "user_id", "created_at"),
        Index("ix_interview_sessions_ip_created", "client_ip_hash", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    client_ip_hash: Mapped[str | None] = mapped_column(String(64))
    agent_dispatches: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    """Replacement agents sent after the first dropped (capped: each one is a paid pipeline)."""
    """HMAC of the client IP (never the IP itself): limits guest trials per network."""
    """None for sessions created before sign-in existed."""
    problem_id: Mapped[str] = mapped_column(String(100))
    level: Mapped[Level] = mapped_column(_str_enum(Level, "level"))
    status: Mapped[SessionStatus] = mapped_column(
        _str_enum(SessionStatus, "session_status"), default=SessionStatus.CREATED
    )
    livekit_room: Mapped[str] = mapped_column(String(100), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


def _session_fk() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("interview_sessions.id", ondelete="CASCADE"), primary_key=True)


class LLMCallRow(Base):
    """One LLM request. Cost is computed by the API from llm_config.yaml list prices."""

    __tablename__ = "llm_calls"

    session_id: Mapped[uuid.UUID] = _session_fk()
    request_id: Mapped[str] = mapped_column(String(200), primary_key=True)
    call_site: Mapped[CallSite] = mapped_column(_str_enum(CallSite, "call_site"))
    provider: Mapped[str] = mapped_column(String(50))
    model: Mapped[str] = mapped_column(String(100))
    input_tokens: Mapped[int] = mapped_column(Integer)
    cached_input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    ttft_ms: Mapped[float | None] = mapped_column(Float)
    duration_ms: Mapped[float] = mapped_column(Float)
    cancelled: Mapped[bool]
    cost_usd: Mapped[float | None] = mapped_column(Numeric(12, 8, asdecimal=False))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TurnLatencyRow(Base):
    __tablename__ = "turn_latencies"

    session_id: Mapped[uuid.UUID] = _session_fk()
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    speech_id: Mapped[str | None] = mapped_column(String(100))
    end_of_turn_ms: Mapped[float | None] = mapped_column(Float)
    transcription_ms: Mapped[float | None] = mapped_column(Float)
    llm_ttft_ms: Mapped[float | None] = mapped_column(Float)
    tts_ttfb_ms: Mapped[float | None] = mapped_column(Float)
    voice_to_voice_ms: Mapped[float | None] = mapped_column(Float)
    interrupted: Mapped[bool]
    stt: Mapped[str] = mapped_column(String(100))
    llm: Mapped[str] = mapped_column(String(100))
    tts: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TranscriptSegmentRow(Base):
    __tablename__ = "transcript_segments"

    session_id: Mapped[uuid.UUID] = _session_fk()
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    speaker: Mapped[str] = mapped_column(String(10))
    text: Mapped[str] = mapped_column(Text)
    interrupted: Mapped[bool]
    created_ms: Mapped[int] = mapped_column(Integer)


class BoardRevisionRow(Base):
    """`graph` is what the models saw; `layout` (positions) is only for replay."""

    __tablename__ = "board_revisions"

    session_id: Mapped[uuid.UUID] = _session_fk()
    rev: Mapped[int] = mapped_column(Integer, primary_key=True)
    graph: Mapped[dict[str, Any]] = mapped_column(JSONB)
    layout: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_ms: Mapped[int] = mapped_column(Integer)


class ObservationRow(Base):
    __tablename__ = "observations"

    session_id: Mapped[uuid.UUID] = _session_fk()
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    rev: Mapped[int] = mapped_column(Integer)
    priority: Mapped[str] = mapped_column(String(10))
    observation: Mapped[str] = mapped_column(Text)
    suggested_question: Mapped[str] = mapped_column(Text)
    rubric_dimension: Mapped[str | None] = mapped_column(String(40))
    created_ms: Mapped[int] = mapped_column(Integer)
    used_ms: Mapped[int | None] = mapped_column(Integer)
    used_how: Mapped[str | None] = mapped_column(String(10))


class PhaseEventRow(Base):
    """The phase timeline: session start, each phase change (and why), and the end."""

    __tablename__ = "phase_events"

    session_id: Mapped[uuid.UUID] = _session_fk()
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    phase: Mapped[str] = mapped_column(String(20))
    event: Mapped[str] = mapped_column(String(10))
    reason: Mapped[str] = mapped_column(String(10))
    at_ms: Mapped[int] = mapped_column(Integer)


class RevealedRequirementRow(Base):
    """A hidden requirement the candidate was told. `text` is copied so the debrief survives edits
    to the problem YAML."""

    __tablename__ = "revealed_requirements"

    session_id: Mapped[uuid.UUID] = _session_fk()
    number: Mapped[int] = mapped_column(Integer, primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    revealed_ms: Mapped[int] = mapped_column(Integer)


class DebriefRow(Base):
    """The scoring job and its result, one per session. The row *is* the job record: pending and
    running rows are picked up again when the API restarts (scoring_jobs.py)."""

    __tablename__ = "debriefs"

    session_id: Mapped[uuid.UUID] = _session_fk()
    status: Mapped[DebriefStatus] = mapped_column(
        _str_enum(DebriefStatus, "debrief_status"), default=DebriefStatus.PENDING
    )
    debrief: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    """interview_core.debrief.Debrief, when done."""
    error: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(String(100))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
