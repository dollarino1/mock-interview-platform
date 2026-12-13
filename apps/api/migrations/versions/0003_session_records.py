"""transcript_segments, board_revisions, observations

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0003"
down_revision: str | None = "0002"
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
        "transcript_segments",
        _session_fk(),
        sa.Column("seq", sa.Integer(), primary_key=True),
        sa.Column("speaker", sa.String(10), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("interrupted", sa.Boolean(), nullable=False),
        sa.Column("created_ms", sa.Integer(), nullable=False),
    )
    op.create_table(
        "board_revisions",
        _session_fk(),
        sa.Column("rev", sa.Integer(), primary_key=True),
        sa.Column("graph", JSONB(), nullable=False),
        sa.Column("layout", JSONB(), nullable=False),
        sa.Column("created_ms", sa.Integer(), nullable=False),
    )
    op.create_table(
        "observations",
        _session_fk(),
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("rev", sa.Integer(), nullable=False),
        sa.Column("priority", sa.String(10), nullable=False),
        sa.Column("observation", sa.Text(), nullable=False),
        sa.Column("suggested_question", sa.Text(), nullable=False),
        sa.Column("rubric_dimension", sa.String(40), nullable=True),
        sa.Column("created_ms", sa.Integer(), nullable=False),
        sa.Column("used_ms", sa.Integer(), nullable=True),
        sa.Column("used_how", sa.String(10), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("observations")
    op.drop_table("board_revisions")
    op.drop_table("transcript_segments")
