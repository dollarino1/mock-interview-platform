"""llm_calls and turn_latencies

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _session_fk() -> sa.Column[sa.Uuid]:
    return sa.Column(
        "session_id",
        sa.Uuid(),
        sa.ForeignKey("interview_sessions.id", ondelete="CASCADE"),
        primary_key=True,
    )


def _created_at() -> sa.Column[sa.DateTime]:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "llm_calls",
        _session_fk(),
        sa.Column("request_id", sa.String(200), primary_key=True),
        sa.Column(
            "call_site",
            sa.Enum(
                "interviewer",
                "observer",
                "scoring",
                name="call_site",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("provider", sa.String(50), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("cached_input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("ttft_ms", sa.Float(), nullable=True),
        sa.Column("duration_ms", sa.Float(), nullable=False),
        sa.Column("cancelled", sa.Boolean(), nullable=False),
        sa.Column("cost_usd", sa.Numeric(12, 8), nullable=True),
        _created_at(),
    )
    op.create_table(
        "turn_latencies",
        _session_fk(),
        sa.Column("seq", sa.Integer(), primary_key=True),
        sa.Column("speech_id", sa.String(100), nullable=True),
        sa.Column("end_of_turn_ms", sa.Float(), nullable=True),
        sa.Column("transcription_ms", sa.Float(), nullable=True),
        sa.Column("llm_ttft_ms", sa.Float(), nullable=True),
        sa.Column("tts_ttfb_ms", sa.Float(), nullable=True),
        sa.Column("voice_to_voice_ms", sa.Float(), nullable=True),
        sa.Column("interrupted", sa.Boolean(), nullable=False),
        sa.Column("stt", sa.String(100), nullable=False),
        sa.Column("llm", sa.String(100), nullable=False),
        sa.Column("tts", sa.String(100), nullable=False),
        _created_at(),
    )


def downgrade() -> None:
    op.drop_table("turn_latencies")
    op.drop_table("llm_calls")
