import subprocess
import sys
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import URL, select
from sqlalchemy.orm import Session

from app.db.database import make_engine
from app.main import create_app
from app.db.models import CallAnalysis, CallAttempt, Campaign
from app.providers.mock import MockOutcome, MockVoiceProvider
from app.db.repositories import add_contact, record_outbound_consent
from app.orchestration.worker import enqueue_contacts, run_once
from campaigns.mortgage_refinancing.extraction import callback_time_hint, summarize_analysis
from campaigns.mortgage_refinancing.routing import decide_route
from scripts.validate_campaign import exercise
from test_persistence import migrated_database
from test_webhooks import KEY, analyzed, fixture_attempts, post


def test_full_simulation(tmp_path):
    database = tmp_path / "validation.sqlite3"
    report = exercise(database)
    assert report["failed_acceptance_criteria"] == []
    assert report["population"] == {"total": 200, "eligible": 150, "without_consent": 30, "opted_out": 20}
    assert report["unique_dispatched"] == 100
    assert report["attempts"] == 110
    assert report["temporary_failures"] == {"transient_failure": 5, "rate_limited": 5}
    assert report["review_routes"] == {"lead_review": 10, "none": 50, "callback_review": 10,
                                      "suppressed": 20, "review": 10}
    engine = make_engine(URL.create("sqlite", database=str(database)))
    try:
        with Session(engine) as session:
            fields = session.get(CallAnalysis, 3).report["extraction"]
            assert fields["has_active_kpr"] == "no"
            assert fields["mortgage_duration_months"] is None
    finally:
        engine.dispose()


def start_campaign(engine, at, *, contact_limit=1, attempt_limit=2):
    with Session(engine) as session, session.begin():
        campaign = Campaign(
            name="Reliability fixture", campaign_type="survey", provider="mock",
            timezone="Asia/Jakarta", daily_contact_limit=contact_limit,
            daily_attempt_limit=attempt_limit, paused=False,
            window_start_minute=0, window_end_minute=1440,
        )
        session.add(campaign)
        for index in range(2):
            contact = add_contact(session, f"+1202555010{index}", synthetic=True)
            record_outbound_consent(session, contact.id, "granted", source="fixture", recorded_at=at - 5)
        session.flush()
        return campaign.id


def test_quota_survives_worker_process_restart_and_resets_at_local_midnight(migrated_database):
    engine, _ = migrated_database
    before_midnight = int(datetime(2026, 12, 6, 16, 59, 59, tzinfo=timezone.utc).timestamp())
    campaign_id = start_campaign(engine, before_midnight)
    enqueue_contacts(engine, campaign_id, at=before_midnight)
    command = (
        "from app.db.database import make_engine; "
        "from app.orchestration.worker import run_once; from app.providers.mock import MockVoiceProvider; "
        "import sys; print(run_once(make_engine(), int(sys.argv[1]), MockVoiceProvider(), at=int(sys.argv[2])))"
    )

    def tick(at):
        return subprocess.check_output(
            [sys.executable, "-c", command, str(campaign_id), str(at)], text=True,
        ).strip()

    assert tick(before_midnight) == "finished"
    assert tick(before_midnight) == "contact_limit"
    assert tick(before_midnight + 1) == "finished"
    with Session(engine) as session:
        rows = session.scalars(select(CallAttempt).order_by(CallAttempt.id)).all()
        assert [row.dispatch_day for row in rows] == ["2026-12-06", "2026-12-07"]


class RateLimitedMock(MockVoiceProvider):
    def simulate(self, attempt_id):
        return MockOutcome.RATE_LIMITED, None


def test_rate_limit_backoff_cannot_bypass_attempt_cap(migrated_database):
    engine, _ = migrated_database
    at = int(datetime(2026, 12, 6, 3, tzinfo=timezone.utc).timestamp())
    campaign_id = start_campaign(engine, at, attempt_limit=1)
    enqueue_contacts(engine, campaign_id, at=at)
    assert run_once(engine, campaign_id, RateLimitedMock(), at=at) == "failed"
    assert run_once(engine, campaign_id, MockVoiceProvider(), at=at + 120) == "attempt_limit"
    with Session(engine) as session:
        attempt = session.scalar(select(CallAttempt).where(CallAttempt.attempt_number == 2))
        assert attempt.state == "queued" and attempt.available_at == at + 120


def test_withdrawal_before_dispatch_cancels_queued_attempt(migrated_database):
    engine, _ = migrated_database
    at = int(datetime(2026, 12, 6, 3, tzinfo=timezone.utc).timestamp())
    campaign_id = start_campaign(engine, at)
    enqueue_contacts(engine, campaign_id, at=at)
    with Session(engine) as session, session.begin():
        record_outbound_consent(session, 1, "denied", source="withdrawal fixture", recorded_at=at + 1)

    class UnexpectedMock(MockVoiceProvider):
        def simulate(self, attempt_id):
            pytest.fail("A withdrawn contact must never reach the provider")

    assert run_once(engine, campaign_id, UnexpectedMock(), at=at + 1) == "cancelled"
    with Session(engine) as session:
        assert session.get(CallAttempt, 1).dispatch_day is None


def test_callback_duplicate_unmatched_and_late_provider_error(migrated_database):
    engine, _ = migrated_database
    fixture_attempts(engine)
    with TestClient(create_app(engine, KEY)) as client:
        unmatched = analyzed(opt_out_requested=True)
        unmatched["call"]["call_id"] = "unmatched"
        assert post(client, unmatched).status_code == 204
        assert post(client, {"event": "call_analyzed", "call": []}).status_code == 400
        callback = analyzed(callback_requested=True, conversation_consent="deferred",
                            callback_preferred_time="maybe 13:00 or 14:00")
        assert post(client, callback).status_code == 204
        assert post(client, callback).status_code == 204
        late = {"event": "call_ended", "call": {**callback["call"], "call_status": "error"}}
        assert post(client, late).status_code == 204
    with Session(engine) as session:
        routes = session.scalars(select(CallAnalysis)).all()
        assert len(routes) == 1
        assert routes[0].route == "callback_review" and routes[0].callback_time_hint is None
        assert session.get(CallAttempt, 1).state == "finished"
        assert session.get(CallAttempt, 1).provider_status == "ended"


def test_validation_routes_conflicts_and_requires_explicit_consent():
    report = summarize_analysis({"custom_analysis_data": {
        "mortgage_duration_months": -2, "has_active_kpr": "maybe", "callback_requested": False,
        "opt_out_requested": "false", "follow_up_consent": "unknown",
    }})
    assert set(report["invalid_fields"]) == {"mortgage_duration_months", "has_active_kpr", "opt_out_requested"}
    assert report["extraction"]["callback_requested"] is False
    assert "conversation_consent" in report["missing_fields"]
    fields = {"has_active_kpr": "yes", "refinancing_interest": "interested",
              "opt_out_requested": False, "callback_requested": False}
    assert decide_route({**fields, "conversation_consent": "granted"}, outbound_consent=True) == "review"
    assert decide_route({**fields, "conversation_consent": "denied", "follow_up_consent": "granted"},
                        outbound_consent=True) == "review"
    assert decide_route({**fields, "conversation_consent": "deferred", "callback_requested": True},
                        outbound_consent=False) == "review"
    assert callback_time_hint({"custom_analysis_data": {"callback_preferred_time": "tomorrow afternoon"}}) is None
