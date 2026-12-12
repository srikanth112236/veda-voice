"""Add demo_sessions table for the public /demo page.

Revision ID: 20261212_0009
Revises: 20261128_0008
Create Date: 2026-12-12 10:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "20261212_0009"
down_revision = "20261128_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "demo_sessions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("public_token", sa.String(length=64), nullable=False),
        sa.Column("website_url", sa.String(length=2048), nullable=False),
        sa.Column("profile_json", sa.JSON(), nullable=False),
        sa.Column("settings_json", sa.JSON(), nullable=False),
        sa.Column("access_mode", sa.String(length=16), nullable=False, server_default="captcha"),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="created"),
        sa.Column("livekit_room", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("ip_hash", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("end_reason", sa.String(length=32), nullable=False, server_default=""),
        sa.Column("transcript_json", sa.JSON(), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_demo_sessions_public_token", "demo_sessions", ["public_token"], unique=True)
    op.create_index("ix_demo_sessions_status", "demo_sessions", ["status"], unique=False)
    op.create_index("ix_demo_sessions_ip_hash", "demo_sessions", ["ip_hash"], unique=False)
    op.create_index("ix_demo_sessions_email", "demo_sessions", ["email"], unique=False)
    op.create_index("ix_demo_sessions_created_at", "demo_sessions", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_demo_sessions_created_at", table_name="demo_sessions")
    op.drop_index("ix_demo_sessions_email", table_name="demo_sessions")
    op.drop_index("ix_demo_sessions_ip_hash", table_name="demo_sessions")
    op.drop_index("ix_demo_sessions_status", table_name="demo_sessions")
    op.drop_index("ix_demo_sessions_public_token", table_name="demo_sessions")
    op.drop_table("demo_sessions")
