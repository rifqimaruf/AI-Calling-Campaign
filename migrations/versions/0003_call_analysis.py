"""Persist allowlisted call analysis and its review route."""

import sqlalchemy as sa
from alembic import op

revision = "0003_call_analysis"
down_revision = "0002_mock_queue"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "call_analyses",
        sa.Column("attempt_id", sa.Integer(), sa.ForeignKey("call_attempts.id"), primary_key=True),
        sa.Column("route", sa.String(20), nullable=False),
        sa.Column("report", sa.JSON(), nullable=False),
        sa.Column("received_at", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("call_analyses")
