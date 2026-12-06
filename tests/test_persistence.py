from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.database import make_engine, normalize_database_url, write_transaction
from app.db.models import CallAnalysis, CallAttempt, Campaign
from app.db.repositories import add_contact, has_outbound_consent, record_outbound_consent


@pytest.fixture
def migrated_database(tmp_path, monkeypatch):
    path = tmp_path / "test.sqlite3"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{path.as_posix()}")
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "head")
    engine = make_engine()
    try:
        yield engine, config
    finally:
        engine.dispose()


def test_migration_matches_models_and_downgrades(migrated_database):
    engine, config = migrated_database
    assert {"contacts", "campaigns", "consent_events", "call_attempts"} <= set(inspect(engine).get_table_names())
    command.check(config)
    command.downgrade(config, "base")
    assert set(inspect(engine).get_table_names()) == {"alembic_version"}
    command.upgrade(config, "head")


def test_consent_timeline_survives_session_restart(migrated_database):
    engine, _ = migrated_database
    with Session(engine) as session, session.begin():
        contact_id = add_contact(session, "+12025550101").id
        for decision, start, expiry in (
            ("granted", 10, None),
            ("granted", 20, 30),
            ("denied", 40, None),
            ("granted", 40, None),
            ("granted", 50, None),
            ("opt_out", 60, None),
            ("granted", 70, None),
        ):
            record_outbound_consent(
                session, contact_id, decision, source="synthetic fixture",
                recorded_at=start, expires_at=expiry,
            )

    with Session(engine) as session:
        for at, eligible in ((9, False), (10, True), (29, True), (30, False), (40, False),
                             (50, True), (60, False), (70, False)):
            assert has_outbound_consent(session, contact_id, at=at) is eligible


def test_contact_validation_and_foreign_keys(migrated_database):
    engine, _ = migrated_database
    with Session(engine) as session:
        with pytest.raises(ValueError, match="E.164"):
            add_contact(session, "2025550101")
        with pytest.raises(IntegrityError), session.begin():
            record_outbound_consent(session, 999, "granted", source="fixture", recorded_at=1)


def test_attempt_identity_is_durable(migrated_database):
    engine, _ = migrated_database
    with Session(engine) as session, session.begin():
        contact_id = add_contact(session, "+12025550101").id
        campaign = Campaign(name="Synthetic", campaign_type="mortgage_refinancing", provider="mock",
                            timezone="Asia/Jakarta", daily_contact_limit=100,
                            daily_attempt_limit=120, paused=False)
        session.add(campaign)
        session.flush()
        fields = dict(campaign_id=campaign.id, contact_id=contact_id, provider="mock",
                      state="queued", created_at=1)
        session.add(CallAttempt(**fields, attempt_number=1, provider_call_id="mock-1"))
    with Session(engine) as session:
        with pytest.raises(IntegrityError), session.begin():
            session.add(CallAttempt(**fields, attempt_number=1))
        with pytest.raises(IntegrityError), session.begin():
            session.add(CallAttempt(**fields, attempt_number=2, provider_call_id="mock-1"))
        assert "12025550101" not in repr(session.get(CallAttempt, 1))


def test_call_analysis_persists_transcript_and_recording_url(migrated_database):
    engine, _ = migrated_database
    with Session(engine) as session, session.begin():
        contact_id = add_contact(session, "+12025550102").id
        campaign = Campaign(name="Synthetic", campaign_type="mortgage_refinancing", provider="mock",
                            timezone="Asia/Jakarta", daily_contact_limit=100,
                            daily_attempt_limit=120, paused=False)
        session.add(campaign)
        session.flush()
        attempt = CallAttempt(campaign_id=campaign.id, contact_id=contact_id, attempt_number=1,
                              provider="mock", state="finished", created_at=1)
        session.add(attempt)
        session.flush()
        session.add(CallAnalysis(
            attempt_id=attempt.id, route="lead_review", report={"extraction": {}}, received_at=10,
            transcript="Agent: Halo\nUser: Ya, saya ada KPR aktif.",
            recording_url="/media/samples/audio1.wav",
        ))
        attempt_id = attempt.id

    with Session(engine) as session:
        saved = session.get(CallAnalysis, attempt_id)
        assert saved is not None
        assert saved.transcript == "Agent: Halo\nUser: Ya, saya ada KPR aktif."
        assert saved.recording_url == "/media/samples/audio1.wav"


def test_neon_postgres_url_normalization_and_dialect_guard():
    neon = "postgresql://user:pass@ep-cool-123.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
    assert normalize_database_url(neon) == (
        "postgresql+psycopg://user:pass@ep-cool-123.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
    )
    assert normalize_database_url("postgres://u:p@host/db") == "postgresql+psycopg://u:p@host/db"
    assert normalize_database_url("postgresql+psycopg://u:p@host/db") == "postgresql+psycopg://u:p@host/db"
    assert normalize_database_url("sqlite:///local.sqlite3") == "sqlite:///local.sqlite3"

    class FakeDialect:
        name = "mysql"

    class FakeEngine:
        dialect = FakeDialect()

    with pytest.raises(ValueError, match="Unsupported database dialect"):
        with write_transaction(FakeEngine()):
            pass
