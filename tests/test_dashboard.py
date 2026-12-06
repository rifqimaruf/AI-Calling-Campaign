from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.main import create_app
from app.models import CallAnalysis, CallAttempt, Campaign
from app.reporting import load_report
from app.repositories import add_contact, record_outbound_consent
from app.webhooks import process_retell_event
from campaigns.mortgage_refinancing.extraction import callback_time_hint
from scripts.seed_dashboard import seed
from test_persistence import migrated_database


def test_empty_dashboard_and_missing_call(migrated_database):
    engine, _ = migrated_database
    with TestClient(create_app(engine, "synthetic-secret")) as client:
        for path, empty in (
            ("/", "No dispatch activity yet"), ("/campaigns", "No campaigns yet"),
            ("/contacts", "No contacts yet"), ("/calls", "No calls recorded"), ("/reviews", "No items"),
        ):
            page = client.get(path)
            assert page.status_code == 200
            assert "Simulation mode" in page.text
            assert empty in page.text
            assert "synthetic-secret" not in page.text
        assert client.get("/calls/999").status_code == 404
        assert client.get("/static/dashboard.css").status_code == 200
        assert client.get("/static/vendor/tabler/tabler.min.css").status_code == 200
        assert client.get("/static/vendor/tabler/tabler.min.js").status_code == 200


def test_demo_reconciles_and_filters_without_revealing_numbers(migrated_database):
    engine, _ = migrated_database
    seed(engine)
    with Session(engine) as session:
        finished = session.scalar(select(func.count()).select_from(CallAttempt).where(CallAttempt.state == "finished"))
        opted_out = session.scalar(select(CallAttempt.id).join(CallAnalysis).where(CallAnalysis.route == "suppressed"))
    with TestClient(create_app(engine, "synthetic-secret")) as client:
        overview = client.get("/").text
        assert f"{finished} simulated completions" in overview
        assert "3 / 140" in overview
        assert "3 distinct contacts across campaigns today" in overview
        assert "Not recorded" in overview
        reviews = client.get("/reviews").text
        assert "14:30" in reviews and "unconfirmed" in reviews
        assert f'href="/calls/{opted_out}"' not in reviews
        result = client.get("/contacts?q=C-0001")
        assert "C-0001" in result.text and "C-0002" not in result.text
        assert "Opted out" in client.get("/contacts?status=opted-out").text
        assert "No matching calls" in client.get("/calls?mode=provider").text
        for path in ("/", "/campaigns", "/contacts?q=12025550100", "/calls", "/calls/1", "/reviews"):
            assert "12025550100" not in client.get(path).text
        assert "synthetic-secret" not in reviews


def test_quota_deduplicates_retries_at_campaign_local_midnight(migrated_database):
    engine, _ = migrated_database
    now = int(datetime(2026, 12, 6, 17, 5, tzinfo=timezone.utc).timestamp())
    with Session(engine) as session, session.begin():
        contact = add_contact(session, "+12025550101", synthetic=True)
        for tz in ("Asia/Jakarta", "UTC"):
            campaign = Campaign(
                name=tz, campaign_type="survey", provider="mock", timezone=tz,
                daily_contact_limit=100, daily_attempt_limit=120, paused=False,
            )
            session.add(campaign)
            session.flush()
            for index, day in enumerate(("2026-12-06", "2026-12-07", "2026-12-07"), 1):
                session.add(CallAttempt(
                    campaign_id=campaign.id, contact_id=contact.id, provider="mock",
                    attempt_number=index, state="finished", created_at=now, dispatch_day=day,
                ))
    with Session(engine) as session:
        report = load_report(session, at=now)
    assert [row["attempts"] for row in report["campaigns"]] == [2, 1]
    assert report["metrics"]["contacts"] == 2
    assert report["metrics"]["unique_today"] == 1
    assert report["metrics"]["attempts"] == 6
    assert report["metrics"]["connected"] == report["metrics"]["completed"] == 0


def test_provider_telemetry_preserves_zero_and_false_and_current_opt_out(migrated_database):
    engine, _ = migrated_database
    now = int(datetime.now(timezone.utc).timestamp())
    assert callback_time_hint({"custom_analysis_data": {"callback_preferred_time": "02:30 PM"}}) is None
    with Session(engine) as session, session.begin():
        contact_id = add_contact(session, "+12025550101").id
        record_outbound_consent(session, contact_id, "granted", source="fixture", recorded_at=now - 20)
        campaign = Campaign(
            name="Provider fixture", campaign_type="mortgage_refinancing", provider="retell",
            agent_reference="agent_test", timezone="UTC", daily_contact_limit=100,
            daily_attempt_limit=120, paused=False,
        )
        session.add(campaign)
        session.flush()
        session.add(CallAttempt(
            campaign_id=campaign.id, contact_id=contact_id, provider="retell", provider_call_id="fixture",
            attempt_number=1, state="accepted", created_at=now - 15,
        ))
    call = {"call_id": "fixture", "agent_id": "agent_test"}
    process_retell_event(engine, "call_started", {**call, "call_status": "ongoing"}, at=now - 10)
    process_retell_event(engine, "call_analyzed", {
        **call, "call_status": "ended", "duration_ms": 0, "latency": {"e2e": {"values": [0, 200]}},
        "call_cost": {"combined_cost": 0},
        "call_analysis": {"call_successful": False, "custom_analysis_data": {
            "conversation_consent": "deferred", "callback_requested": True, "opt_out_requested": False,
            "callback_preferred_time": "Try 09:45, personal detail 12025550101",
        }},
    }, at=now - 5)
    process_retell_event(engine, "call_started", {**call, "call_status": "ongoing"}, at=now)
    with Session(engine) as session:
        metrics = load_report(session, at=now)["metrics"]
        assert metrics["connected"] == metrics["completed"] == metrics["scored"] == 1
        assert metrics["successes"] == metrics["duration"] == metrics["cost"] == 0
        assert metrics["latency"] == 100
        assert session.get(CallAttempt, 1).provider_status == "ended"
    with TestClient(create_app(engine)) as client:
        assert "09:45" in client.get("/reviews").text
        assert "personal detail" not in client.get("/calls/1").text
        with Session(engine) as session, session.begin():
            record_outbound_consent(session, contact_id, "opt_out", source="fixture", recorded_at=now)
        assert 'href="/calls/1"' not in client.get("/reviews").text
        assert 'Suppressed' in client.get("/calls/1").text
