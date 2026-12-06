import csv
from datetime import datetime, timezone
import io

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.requests import Request

from app.main import create_app
from app.db.models import CallAnalysis, CallAttempt, Campaign
from app.web.dashboard import export_reviews_csv, sample_audio, templates
from app.web.reporting import build_reviews_csv, load_report
from app.db.repositories import add_contact, record_outbound_consent
from app.orchestration.webhooks import process_retell_event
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


def test_call_detail_renders_recording_transcript_and_guards_sample_audio(migrated_database):
    engine, _ = migrated_database
    seed(engine)
    with Session(engine) as session:
        report = load_report(session, at=int(datetime.now(timezone.utc).timestamp()))
    with_media = [row for row in report["calls"] if row["recording_url"] and row["transcript_turns"]]
    assert len(with_media) == 2
    sample_call = next(row for row in with_media if row["recording_url"] == "/media/samples/audio1.wav")
    assert sample_call["transcript_turns"][0]["speaker"] == "agent"
    assert sample_call["transcript_turns"][1]["speaker"] == "user"

    request = Request({
        "type": "http", "app": create_app(engine), "method": "GET",
        "path": f"/calls/{sample_call['id']}", "headers": [],
        "scheme": "http", "server": ("test", 80), "query_string": b"",
    })
    html = templates.get_template("detail.html").render(
        request=request, page="history", call=sample_call, **report,
    )
    assert "<audio controls" in html
    assert 'src="/media/samples/audio1.wav"' in html
    assert "Agent Ardi" in html
    assert "Customer" in html

    assert sample_audio("audio1.wav").status_code == 200
    assert sample_audio("audio2.wav").status_code == 200
    assert sample_audio("../README.md").status_code == 404
    assert sample_audio("example1.txt").status_code == 404
    assert sample_audio("missing.wav").status_code == 404


def test_reviews_csv_export_excludes_suppressed_and_neutralizes_formulas(migrated_database):
    engine, _ = migrated_database
    seed(engine)
    app = create_app(engine, "synthetic-secret")
    app.state.engine = engine

    def make_request(query: str = ""):
        return Request({
            "type": "http", "app": app, "method": "GET", "path": "/reviews/export.csv",
            "headers": [], "scheme": "http", "server": ("test", 80),
            "query_string": query.encode(),
        })

    all_resp = export_reviews_csv(make_request())
    assert all_resp.status_code == 200
    assert all_resp.headers["cache-control"] == "no-store"
    assert "kpr-all-export.csv" in all_resp.headers["content-disposition"]
    body = all_resp.body.decode("utf-8")
    assert "12025550100" not in body
    assert "suppressed" not in body
    rows = list(csv.DictReader(io.StringIO(body)))
    assert [row["queue"] for row in rows] == ["lead_review", "callback_review"]
    assert all(row["contact_alias"].startswith("C-") for row in rows)
    assert rows[1]["callback_time_hint"] == "14:30"

    leads_only = list(csv.DictReader(io.StringIO(
        export_reviews_csv(make_request("queue=leads")).body.decode("utf-8")
    )))
    assert [row["queue"] for row in leads_only] == ["lead_review"]

    formula_report = {
        "reviews": {"leads": [{
            "id": 99, "contact": "C-0099", "campaign": "=CMD|' /C calc'!A0", "mode": "Simulation",
            "consent": "Granted", "hint": None, "timestamp": "06 Dec 2026 · 10:00 UTC",
            "report": {"extraction": {}},
        }], "callbacks": []},
    }
    escaped_rows = list(csv.DictReader(io.StringIO(build_reviews_csv(formula_report, queue="leads"))))
    assert escaped_rows[0]["campaign"].startswith("'=CMD")

    with Session(engine) as session:
        report = load_report(session, at=int(datetime.now(timezone.utc).timestamp()))
    html = templates.get_template("reviews.html").render(
        request=make_request(), page="reviews", **report,
    )
    assert 'href="/reviews/export.csv"' in html
    assert 'href="/reviews/export.csv?queue=leads"' in html
