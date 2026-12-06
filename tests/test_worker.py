from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import CallAttempt, Campaign
from app.providers.mock import MockOutcome, MockVoiceProvider
from app.db.repositories import add_contact, record_outbound_consent
from app.orchestration.worker import enqueue_contacts, run_once
from test_persistence import migrated_database  # shared migration fixture


NOW = int(datetime(2026, 12, 6, 2, tzinfo=timezone.utc).timestamp())


def seed(engine, *, contact_limit=1, attempt_limit=2, max_attempts=2):
    with Session(engine) as session, session.begin():
        campaign = Campaign(
            name="Fixture", campaign_type="survey", provider="mock", timezone="Asia/Jakarta",
            daily_contact_limit=contact_limit, daily_attempt_limit=attempt_limit,
            max_attempts_per_contact=max_attempts, paused=False,
        )
        session.add(campaign)
        for index in range(3):
            contact = add_contact(session, f"+1202555010{index}", synthetic=index != 2)
            record_outbound_consent(session, contact.id, "granted", source="fixture", recorded_at=NOW)
        session.flush()
        return campaign.id


class TransientMock(MockVoiceProvider):
    def simulate(self, attempt_id):
        return MockOutcome.TRANSIENT_FAILURE, None


class AmbiguousMock(MockVoiceProvider):
    def simulate(self, attempt_id):
        return MockOutcome.AMBIGUOUS, None


def test_retry_uses_attempt_quota_but_reuses_contact_slot(migrated_database):
    engine, _ = migrated_database
    campaign = seed(engine)
    assert enqueue_contacts(engine, campaign, at=NOW) == 2
    assert enqueue_contacts(engine, campaign, at=NOW) == 0
    provider = TransientMock()
    assert run_once(engine, campaign, provider, at=NOW) == "failed"
    assert run_once(engine, campaign, provider, at=NOW + 59) == "contact_limit"
    assert run_once(engine, campaign, provider, at=NOW + 60) == "failed"
    assert run_once(engine, campaign, provider, at=NOW + 61) == "attempt_limit"
    with Session(engine) as session:
        attempts = session.scalars(select(CallAttempt).order_by(CallAttempt.id)).all()
        assert [attempt.state for attempt in attempts] == ["failed", "queued", "failed"]
        assert attempts[0].dispatch_day == attempts[2].dispatch_day == "2026-12-06"
    assert run_once(engine, campaign, MockVoiceProvider(), at=NOW + 86400) == "finished"


def test_rechecks_consent_and_respects_pause_and_window(migrated_database):
    engine, _ = migrated_database
    campaign = seed(engine)
    assert enqueue_contacts(engine, campaign, at=NOW) == 2
    with Session(engine) as session, session.begin():
        session.get(Campaign, campaign).paused = True
        record_outbound_consent(session, 1, "opt_out", source="fixture", recorded_at=NOW + 1)
    mock = MockVoiceProvider()
    assert run_once(engine, campaign, mock, at=NOW + 1) == "paused"
    with Session(engine) as session, session.begin():
        session.get(Campaign, campaign).paused = False
    assert run_once(engine, campaign, mock, at=NOW + 8 * 3600) == "outside_window"
    assert run_once(engine, campaign, mock, at=NOW + 1) == "cancelled"
    assert run_once(engine, campaign, mock, at=NOW + 1) == "finished"


def test_ambiguous_outcomes_and_concurrent_workers_do_not_redispatch(migrated_database):
    engine, _ = migrated_database
    campaign = seed(engine)
    enqueue_contacts(engine, campaign, at=NOW)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(
            lambda _: run_once(engine, campaign, AmbiguousMock(), at=NOW), range(2)
        ))
    assert sorted(results) == ["ambiguous", "contact_limit"]
    assert enqueue_contacts(engine, campaign, at=NOW + 86400) == 0
    with Session(engine) as session:
        attempts = session.scalars(select(CallAttempt).order_by(CallAttempt.id)).all()
        assert [attempt.state for attempt in attempts] == ["ambiguous", "queued"]
