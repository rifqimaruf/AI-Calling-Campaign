import hashlib
import hmac
import json
from time import time_ns

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.main import create_app
from app.db.models import CallAnalysis, CallAttempt, Campaign, ConsentEvent
from app.db.repositories import add_contact, has_outbound_consent, record_outbound_consent
from app.orchestration.webhooks import process_retell_event
from test_persistence import migrated_database


KEY = "synthetic-webhook-key"


def signed(body, *, age_ms=0):
    timestamp = str(time_ns() // 1_000_000 - age_ms)
    digest = hmac.new(KEY.encode(), body + timestamp.encode(), hashlib.sha256).hexdigest()
    return {"X-Retell-Signature": f"v={timestamp},d={digest}"}


def fixture_attempts(engine):
    with Session(engine) as session, session.begin():
        contact = add_contact(session, "+12025550101", synthetic=True)
        record_outbound_consent(session, contact.id, "granted", source="fixture", recorded_at=1)
        campaign = Campaign(
            name="Synthetic", campaign_type="mortgage_refinancing", provider="retell",
            agent_reference="agent_fixture", timezone="Asia/Jakarta", daily_contact_limit=100,
            daily_attempt_limit=120, paused=False,
        )
        session.add(campaign)
        session.flush()
        for number, state in enumerate(("accepted", "queued"), start=1):
            session.add(CallAttempt(
                campaign_id=campaign.id, contact_id=contact.id, provider="retell",
                attempt_number=number, state=state, created_at=1,
                provider_call_id="call_fixture" if number == 1 else None,
            ))


def analyzed(**updates):
    fields = {
        "opt_out_requested": False, "conversation_consent": "granted",
        "callback_requested": False, "has_active_kpr": "yes",
        "refinancing_interest": "interested", "follow_up_consent": "granted",
    }
    fields.update(updates)
    return {
        "event": "call_analyzed",
        "call": {"call_id": "call_fixture", "agent_id": "agent_fixture", "call_status": "ended",
                 "transcript": "sensitive transcript", "call_analysis": {
                     "call_summary": "sensitive summary", "custom_analysis_data": fields
                 }},
    }


def post(client, payload):
    raw = json.dumps(payload, ensure_ascii=False, indent=2).encode()
    return client.post("/webhooks/retell", content=raw, headers=signed(raw))


def test_signature_checks_exact_body_freshness_and_configuration(migrated_database):
    engine, _ = migrated_database
    body = b'{"event":"ignored"}'
    endpoint = "/webhooks/retell"
    with TestClient(create_app(engine, "")) as client:
        assert client.post(endpoint, content=body, headers=signed(body)).status_code == 503
    with TestClient(create_app(engine, KEY)) as client:
        assert client.post(endpoint, content=body, headers=signed(body)).status_code == 204
        assert client.post(endpoint, content=body + b" ", headers=signed(body)).status_code == 401
        assert client.post(endpoint, content=body).status_code == 401
        assert client.post(endpoint, content=body, headers=signed(body, age_ms=301_000)).status_code == 401


def test_lead_review_is_idempotent_and_opt_out_revokes_it(migrated_database):
    engine, _ = migrated_database
    fixture_attempts(engine)
    with TestClient(create_app(engine, KEY)) as client:
        payload = analyzed()
        wrong = analyzed(opt_out_requested=True)
        wrong["call"]["agent_id"] = "other_agent"
        assert post(client, wrong).status_code == 204
        assert post(client, payload).status_code == 204
        assert post(client, payload).status_code == 204
        late = {"event": "call_started", "call": payload["call"]}
        assert post(client, late).status_code == 204
        with Session(engine) as session:
            assert session.get(CallAnalysis, 1).route == "lead_review"
            assert session.get(CallAttempt, 1).state == "finished"
            assert "sensitive" not in json.dumps(session.get(CallAnalysis, 1).report)
        withdrawal = analyzed(opt_out_requested=True, callback_requested=True)
        assert post(client, withdrawal).status_code == 204
        assert post(client, withdrawal).status_code == 204
        assert post(client, payload).status_code == 204

    with Session(engine) as session:
        assert session.get(CallAnalysis, 1).route == "suppressed"
        assert session.get(CallAttempt, 2).state == "cancelled"
        assert not has_outbound_consent(session, 1, at=time_ns() // 1_000_000_000)
        assert session.scalar(select(func.count()).select_from(ConsentEvent)) == 2


def test_callback_creates_review_only_and_redacts_preference(migrated_database):
    engine, _ = migrated_database
    fixture_attempts(engine)
    with TestClient(create_app(engine, KEY)) as client:
        payload = analyzed(callback_requested=True, conversation_consent="deferred",
                           callback_preferred_time="besok, private note")
        assert post(client, payload).status_code == 204
    with Session(engine) as session:
        result = session.get(CallAnalysis, 1)
        assert result.route == "callback_review"
        assert result.report["extraction"]["callback_preferred_time"] == "provided"
        assert session.scalar(select(func.count()).select_from(CallAttempt)) == 2


def test_retell_event_persists_safe_media_and_backfills_out_of_order(migrated_database):
    engine, _ = migrated_database
    fixture_attempts(engine)
    payload = analyzed()
    payload["call"]["recording_url"] = "javascript:alert(1)"
    payload["call"]["transcript"] = ""
    payload["call"]["transcript_object"] = [
        {"role": "agent", "content": "Halo, saya Ardi."},
        {"role": "user", "content": "Ya, saya punya KPR aktif."},
    ]
    assert process_retell_event(engine, "call_analyzed", payload["call"], at=100) is True
    with Session(engine) as session:
        saved = session.get(CallAnalysis, 1)
        assert saved.transcript == "Agent: Halo, saya Ardi.\nUser: Ya, saya punya KPR aktif."
        assert saved.recording_url is None
        assert "Ardi" not in json.dumps(saved.report)

    late_ended = {
        "call_id": "call_fixture",
        "agent_id": "agent_fixture",
        "call_status": "ended",
        "transcript": "Should not overwrite existing transcript",
        "recording_url": "https://recordings.retellai.com/call_fixture.wav",
    }
    assert process_retell_event(engine, "call_ended", late_ended, at=105) is True
    with Session(engine) as session:
        saved = session.get(CallAnalysis, 1)
        assert saved.transcript == "Agent: Halo, saya Ardi.\nUser: Ya, saya punya KPR aktif."
        assert saved.recording_url == "https://recordings.retellai.com/call_fixture.wav"
