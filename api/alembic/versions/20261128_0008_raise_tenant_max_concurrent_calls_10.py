"""Raise default and existing tenants.max_concurrent_calls from 3 to 10.

Revision ID: 20261128_0008
Revises: 20261126_0007
Create Date: 2026-11-28 19:15:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "20261128_0008"
down_revision = "20261126_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        sa.text("UPDATE tenants SET max_concurrent_calls = 10 WHERE max_concurrent_calls = 3")
    )
    with op.batch_alter_table("tenants") as batch_op:
        batch_op.alter_column(
            "max_concurrent_calls",
            existing_type=sa.Integer(),
            server_default="10",
            existing_nullable=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("tenants") as batch_op:
        batch_op.alter_column(
            "max_concurrent_calls",
            existing_type=sa.Integer(),
            server_default="3",
            existing_nullable=False,
        )
    op.execute(
        sa.text("UPDATE tenants SET max_concurrent_calls = 3 WHERE max_concurrent_calls = 10")
    )
