"""Create contacts, campaigns, consent events and call attempts."""

from alembic import op
import sqlalchemy as sa


revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "contacts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("phone_e164", sa.String(16), nullable=False, unique=True),
    )
    op.create_table(
        "campaigns",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("campaign_type", sa.String(80), nullable=False),
        sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("agent_reference", sa.String(120)),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("daily_contact_limit", sa.Integer(), nullable=False),
        sa.Column("daily_attempt_limit", sa.Integer(), nullable=False),
        sa.Column("paused", sa.Boolean(create_constraint=True, name="ck_campaign_paused"), nullable=False),
        sa.CheckConstraint("daily_contact_limit > 0", name="ck_campaign_contact_limit"),
        sa.CheckConstraint("daily_attempt_limit > 0", name="ck_campaign_attempt_limit"),
    )
    op.create_table(
        "consent_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("contact_id", sa.Integer(), sa.ForeignKey("contacts.id"), nullable=False),
        sa.Column("decision", sa.String(12), nullable=False),
        sa.Column("source", sa.String(120), nullable=False),
        sa.Column("recorded_at", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.Integer()),
        sa.CheckConstraint("decision IN ('granted', 'denied', 'opt_out')", name="ck_consent_decision"),
        sa.CheckConstraint("length(trim(source)) > 0", name="ck_consent_source"),
        sa.CheckConstraint(
            "expires_at IS NULL OR (decision = 'granted' AND expires_at > recorded_at)",
            name="ck_consent_expiry",
        ),
    )
    op.create_index("ix_consent_contact_time", "consent_events", ["contact_id", "recorded_at", "id"])
    op.create_table(
        "call_attempts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("campaign_id", sa.Integer(), sa.ForeignKey("campaigns.id"), nullable=False),
        sa.Column("contact_id", sa.Integer(), sa.ForeignKey("contacts.id"), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("provider_call_id", sa.String(120)),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.UniqueConstraint("campaign_id", "contact_id", "attempt_number", name="uq_call_attempt_number"),
        sa.UniqueConstraint("provider", "provider_call_id", name="uq_provider_call"),
        sa.CheckConstraint("attempt_number > 0", name="ck_attempt_number"),
        sa.CheckConstraint(
            "state IN ('queued', 'submitting', 'ambiguous', 'accepted', 'finished', 'failed', 'cancelled')",
            name="ck_attempt_state",
        ),
    )


def downgrade() -> None:
    op.drop_table("call_attempts")
    op.drop_table("consent_events")
    op.drop_table("campaigns")
    op.drop_table("contacts")
