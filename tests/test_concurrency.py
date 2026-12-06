from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Barrier, Lock
from time import sleep

from sqlalchemy.orm import Session

from app.db.models import Campaign
from app.providers.mock import MockVoiceProvider
from app.db.repositories import add_contact, record_outbound_consent
from app.orchestration.worker import enqueue_contacts, run_once
from test_persistence import migrated_database


def test_five_workers_overlap_delayed_mock_dispatch(migrated_database):
    engine, _ = migrated_database
    at = int(datetime(2026, 12, 6, 3, tzinfo=timezone.utc).timestamp())
    with Session(engine) as session, session.begin():
        campaign = Campaign(
            name="Delayed concurrency probe", campaign_type="survey", provider="mock",
            timezone="Asia/Jakarta", daily_contact_limit=5, daily_attempt_limit=5, paused=False,
        )
        session.add(campaign)
        for index in range(5):
            contact = add_contact(session, f"+1202555010{index}", synthetic=True)
            record_outbound_consent(session, contact.id, "granted", source="fixture", recorded_at=at)
        session.flush()
        campaign_id = campaign.id

    class DelayedMock(MockVoiceProvider):
        def __init__(self):
            self.lock = Lock()
            self.inside = Barrier(5, timeout=5)
            self.active = 0
            self.peak = 0

        def simulate(self, attempt_id):
            with self.lock:
                self.active += 1
                self.peak = max(self.peak, self.active)
            try:
                self.inside.wait()
                sleep(0.075)
                return super().simulate(attempt_id)
            finally:
                with self.lock:
                    self.active -= 1

    assert enqueue_contacts(engine, campaign_id, at=at) == 5
    workers_ready = Barrier(5, timeout=5)
    provider = DelayedMock()

    def tick(_):
        workers_ready.wait()
        return run_once(engine, campaign_id, provider, at=at)

    with ThreadPoolExecutor(max_workers=5) as pool:
        outcomes = list(pool.map(tick, range(5)))
    assert outcomes == ["finished"] * 5
    assert provider.peak == 5
    assert provider.active == 0
