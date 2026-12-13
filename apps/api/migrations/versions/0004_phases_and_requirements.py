"""phase_events, revealed_requirements

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _session_fk() -> sa.Column[sa.Uuid]:
    return sa.Column(
        "session_id",
        sa.Uuid(),
        sa.ForeignKey("interview_sessions.id", ondelete="CASCADE"),
        primary_key=True,
    )


def upgrade() -> None:
    op.create_table(
        "phase_events",
        _session_fk(),
        sa.Column("seq", sa.Integer(), primary_key=True),
        sa.Column("phase", sa.String(20), nullable=False),
        sa.Column("event", sa.String(10), nullable=False),
        sa.Column("reason", sa.String(10), nullable=False),
        sa.Column("at_ms", sa.Integer(), nullable=False),
    )
    op.create_table(
        "revealed_requirements",
        _session_fk(),
        sa.Column("number", sa.Integer(), primary_key=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("revealed_ms", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("revealed_requirements")
    op.drop_table("phase_events")
