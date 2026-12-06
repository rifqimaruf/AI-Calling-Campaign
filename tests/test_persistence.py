from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import make_engine
from app.models import CallAttempt, Campaign
from app.repositories import add_contact, has_outbound_consent, record_outbound_consent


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
