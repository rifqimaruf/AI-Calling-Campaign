"""Persist dispatch claims, correlation IDs and the send boundary."""

import sqlalchemy as sa
from alembic import op

revision = "0005_dispatch_reservations"
down_revision = "0004_dashboard_telemetry"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("call_attempts", sa.Column("dispatch_id", sa.String(32)))
    op.add_column("call_attempts", sa.Column("reserved_at", sa.Integer()))
    op.add_column("call_attempts", sa.Column("send_started_at", sa.Integer()))
    op.add_column("call_attempts", sa.Column("dispatch_agent", sa.String(120)))
    op.create_index("ix_attempt_dispatch_id", "call_attempts", ["dispatch_id"], unique=True)
    op.create_index("ix_attempt_active", "call_attempts", ["provider", "state", "contact_id"])


def downgrade() -> None:
    op.drop_index("ix_attempt_active", table_name="call_attempts")
    op.drop_index("ix_attempt_dispatch_id", table_name="call_attempts")
    for column in ("dispatch_agent", "send_started_at", "reserved_at", "dispatch_id"):
        op.drop_column("call_attempts", column)
