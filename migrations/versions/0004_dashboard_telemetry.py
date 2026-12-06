"""Add nullable provider telemetry and a safe callback-time hint."""

import sqlalchemy as sa
from alembic import op

revision = "0004_dashboard_telemetry"
down_revision = "0003_call_analysis"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("call_attempts", sa.Column("provider_status", sa.String(24)))
    op.add_column("call_attempts", sa.Column("connected_at", sa.Integer()))
    op.add_column("call_attempts", sa.Column("duration_ms", sa.Integer()))
    op.add_column("call_attempts", sa.Column("latency_ms", sa.Float()))
    op.add_column("call_attempts", sa.Column("provider_cost", sa.Float()))
    op.add_column("call_analyses", sa.Column("callback_time_hint", sa.String(5)))


def downgrade() -> None:
    op.drop_column("call_analyses", "callback_time_hint")
    for column in ("provider_cost", "latency_ms", "duration_ms", "connected_at", "provider_status"):
        op.drop_column("call_attempts", column)
