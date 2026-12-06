import uuid
from datetime import datetime
from enum import StrEnum

from interview_core.problem import Level
from sqlalchemy import DateTime, Enum, String, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class SessionStatus(StrEnum):
    CREATED = "created"
    ACTIVE = "active"
    ENDED = "ended"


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


class InterviewSession(Base):
    __tablename__ = "interview_sessions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    problem_id: Mapped[str] = mapped_column(String(100))
    level: Mapped[Level] = mapped_column(_str_enum(Level, "level"))
    status: Mapped[SessionStatus] = mapped_column(
        _str_enum(SessionStatus, "session_status"), default=SessionStatus.CREATED
    )
    livekit_room: Mapped[str] = mapped_column(String(100), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
