"""guest users and per-network trial limits

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("users", "email", existing_type=sa.String(320), nullable=True)
    op.add_column(
        "users", sa.Column("is_guest", sa.Boolean(), nullable=False, server_default="false")
    )
    op.add_column("interview_sessions", sa.Column("client_ip_hash", sa.String(64), nullable=True))
    op.create_index(
        "ix_interview_sessions_ip_created", "interview_sessions", ["client_ip_hash", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_interview_sessions_ip_created", table_name="interview_sessions")
    op.drop_column("interview_sessions", "client_ip_hash")
    op.execute("DELETE FROM users WHERE email IS NULL")  # guests can't survive NOT NULL
    op.drop_column("users", "is_guest")
    op.alter_column("users", "email", existing_type=sa.String(320), nullable=False)
