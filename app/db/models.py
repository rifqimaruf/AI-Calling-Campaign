from sqlalchemy import JSON, Boolean, CheckConstraint, Float, ForeignKey, Index, String, Text, UniqueConstraint, false
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Contact(Base):
    __tablename__ = "contacts"

    id: Mapped[int] = mapped_column(primary_key=True)
    phone_e164: Mapped[str] = mapped_column(String(16), unique=True)
    synthetic: Mapped[bool] = mapped_column(Boolean(), server_default=false())


class Campaign(Base):
    __tablename__ = "campaigns"
    __table_args__ = (
        CheckConstraint("daily_contact_limit > 0", name="ck_campaign_contact_limit"),
        CheckConstraint("daily_attempt_limit > 0", name="ck_campaign_attempt_limit"),
        CheckConstraint(
            "window_start_minute BETWEEN 0 AND 1439 AND window_end_minute BETWEEN 1 AND 1440 "
            "AND window_start_minute < window_end_minute",
            name="ck_campaign_window",
        ),
        CheckConstraint("max_attempts_per_contact >= 1", name="ck_campaign_max_attempts"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    campaign_type: Mapped[str] = mapped_column(String(80))
    provider: Mapped[str] = mapped_column(String(40))
    agent_reference: Mapped[str | None] = mapped_column(String(120))
    timezone: Mapped[str] = mapped_column(String(64))
    daily_contact_limit: Mapped[int]
    daily_attempt_limit: Mapped[int]
    paused: Mapped[bool] = mapped_column(Boolean(create_constraint=True, name="ck_campaign_paused"))
    window_start_minute: Mapped[int] = mapped_column(server_default="540")
    window_end_minute: Mapped[int] = mapped_column(server_default="1020")
    max_attempts_per_contact: Mapped[int] = mapped_column(server_default="2")


class ConsentEvent(Base):
    __tablename__ = "consent_events"
    __table_args__ = (
        CheckConstraint("decision IN ('granted', 'denied', 'opt_out')", name="ck_consent_decision"),
        CheckConstraint("length(trim(source)) > 0", name="ck_consent_source"),
        CheckConstraint(
            "expires_at IS NULL OR (decision = 'granted' AND expires_at > recorded_at)",
            name="ck_consent_expiry",
        ),
        Index("ix_consent_contact_time", "contact_id", "recorded_at", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id"))
    decision: Mapped[str] = mapped_column(String(12))
    source: Mapped[str] = mapped_column(String(120))
    # UTC Unix seconds give SQLite unambiguous ordering across time zones.
    recorded_at: Mapped[int]
    expires_at: Mapped[int | None]


class CallAttempt(Base):
    __tablename__ = "call_attempts"
    __table_args__ = (
        UniqueConstraint("campaign_id", "contact_id", "attempt_number", name="uq_call_attempt_number"),
        UniqueConstraint("provider", "provider_call_id", name="uq_provider_call"),
        Index("ix_attempt_queue", "campaign_id", "state", "available_at", "id"),
        Index("ix_attempt_dispatch_day", "campaign_id", "dispatch_day", "contact_id"),
        Index("ix_attempt_dispatch_id", "dispatch_id", unique=True),
        Index("ix_attempt_active", "provider", "state", "contact_id"),
        CheckConstraint("attempt_number > 0", name="ck_attempt_number"),
        CheckConstraint(
            "state IN ('queued', 'submitting', 'ambiguous', 'accepted', 'finished', 'failed', 'cancelled')",
            name="ck_attempt_state",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id"))
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id"))
    attempt_number: Mapped[int]
    provider: Mapped[str] = mapped_column(String(40))
    provider_call_id: Mapped[str | None] = mapped_column(String(120))
    state: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[int]
    available_at: Mapped[int | None]
    dispatch_day: Mapped[str | None] = mapped_column(String(10))
    dispatch_id: Mapped[str | None] = mapped_column(String(32))
    reserved_at: Mapped[int | None]
    send_started_at: Mapped[int | None]
    dispatch_agent: Mapped[str | None] = mapped_column(String(120))
    provider_status: Mapped[str | None] = mapped_column(String(24))
    connected_at: Mapped[int | None]
    duration_ms: Mapped[int | None]
    latency_ms: Mapped[float | None] = mapped_column(Float())
    provider_cost: Mapped[float | None] = mapped_column(Float())


class CallAnalysis(Base):
    __tablename__ = "call_analyses"

    attempt_id: Mapped[int] = mapped_column(ForeignKey("call_attempts.id"), primary_key=True)
    route: Mapped[str] = mapped_column(String(20))
    report: Mapped[dict] = mapped_column(JSON)
    received_at: Mapped[int]
    callback_time_hint: Mapped[str | None] = mapped_column(String(5))
    transcript: Mapped[str | None] = mapped_column(Text())
    recording_url: Mapped[str | None] = mapped_column(String(512))
