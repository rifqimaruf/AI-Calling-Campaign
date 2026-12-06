"""Add mock queue scheduling fields and durable dispatch accounting."""

import sqlalchemy as sa
from alembic import op

revision = "0002_mock_queue"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("contacts", sa.Column("synthetic", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("ALTER TABLE campaigns ADD COLUMN window_start_minute INTEGER NOT NULL DEFAULT 540")
    op.execute(
        "ALTER TABLE campaigns ADD COLUMN window_end_minute INTEGER NOT NULL DEFAULT 1020 "
        "CONSTRAINT ck_campaign_window CHECK (window_start_minute BETWEEN 0 AND 1439 "
        "AND window_end_minute BETWEEN 1 AND 1440 AND window_start_minute < window_end_minute)"
    )
    op.execute(
        "ALTER TABLE campaigns ADD COLUMN max_attempts_per_contact INTEGER NOT NULL DEFAULT 2 "
        "CONSTRAINT ck_campaign_max_attempts CHECK (max_attempts_per_contact >= 1)"
    )
    op.add_column("call_attempts", sa.Column("available_at", sa.Integer()))
    op.add_column("call_attempts", sa.Column("dispatch_day", sa.String(10)))
    op.create_index("ix_attempt_queue", "call_attempts", ["campaign_id", "state", "available_at", "id"])
    op.create_index("ix_attempt_dispatch_day", "call_attempts", ["campaign_id", "dispatch_day", "contact_id"])


def downgrade() -> None:
    op.drop_index("ix_attempt_dispatch_day", table_name="call_attempts")
    op.drop_index("ix_attempt_queue", table_name="call_attempts")
    op.drop_column("call_attempts", "dispatch_day")
    op.drop_column("call_attempts", "available_at")
    op.drop_column("campaigns", "max_attempts_per_contact")
    op.drop_column("campaigns", "window_end_minute")
    op.drop_column("campaigns", "window_start_minute")
    op.drop_column("contacts", "synthetic")
