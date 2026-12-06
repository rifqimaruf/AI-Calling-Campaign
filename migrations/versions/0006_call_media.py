"""Persist optional call transcript text and recording URL on call analyses."""

import sqlalchemy as sa
from alembic import op

revision = "0006_call_media"
down_revision = "0005_dispatch_reservations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("call_analyses", sa.Column("transcript", sa.Text()))
    op.add_column("call_analyses", sa.Column("recording_url", sa.String(512)))


def downgrade() -> None:
    op.drop_column("call_analyses", "recording_url")
    op.drop_column("call_analyses", "transcript")
