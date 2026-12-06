import json
from dataclasses import replace
from datetime import datetime, timezone

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.orchestration.dispatch_queue import claim_attempt, commit_send
from app.main import create_app
from app.db.models import CallAnalysis, CallAttempt, Campaign
from app.providers.retell_outbound import OutboundSettings, RetellOutboundProvider, RetellRecovery
from app.orchestration.reconciliation import reconcile_campaign
from app.web.reporting import load_report
from app.db.repositories import add_contact, record_outbound_consent
from app.orchestration.worker import enqueue_contacts, run_once
from test_persistence import migrated_database
from test_webhooks import KEY, post


AT = int(datetime(2026, 12, 6, 3, tzinfo=timezone.utc).timestamp())
NUMBERS = frozenset({"+12025550101", "+12025550102", "+12025550103"})
SENDER = "+12025550199"


def settings(**overrides):
    base = OutboundSettings(
        api_key="synthetic-api", webhook_key=KEY, sender=SENDER, agent_id="agent_fixture",
        test_numbers=NUMBERS, enabled=True,
    )
    return replace(base, **overrides)


def seed(engine, config):
    with Session(engine) as session, session.begin():
        campaign = Campaign(
            name="Outbound fixture", campaign_type="mortgage_refinancing",
            provider="retell", agent_reference=config.agent_id,
            timezone="Asia/Jakarta", daily_contact_limit=100, daily_attempt_limit=120, paused=False,
        )
        session.add(campaign)
        for number in sorted(NUMBERS):
            contact = add_contact(session, number, synthetic=True)
            record_outbound_consent(session, contact.id, "granted", source="fixture", recorded_at=AT - 1)
        session.flush()
        return campaign.id


def provider_call(body, *, status="registered", **updates):
    return {
        "call_type": "phone_call", "direction": "outbound", "agent_id": body["override_agent_id"],
        "call_id": "call_" + body["metadata"]["attempt_id"], "call_status": status,
        "from_number": body["from_number"], "to_number": body["to_number"],
        "metadata": body["metadata"], **updates,
    }


@pytest.mark.parametrize("invalid", [
    {"enabled": False}, {"sender": "invalid"}, {"agent_id": ""}, {"webhook_key": ""},
    {"test_numbers": frozenset()}, {"max_active": 6}, {"api_key": "bad key"}, {"sender": min(NUMBERS)},
])
def test_reject_invalid_configuration(invalid):
    with pytest.raises(ValueError):
        settings(**invalid)


def test_default_denies_dispatch_even_when_other_settings_are_present(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("CALL_PROVIDER=mock\nLIVE_CALLS_ENABLED=false\n")
    monkeypatch.delenv("CALL_PROVIDER", raising=False)
    monkeypatch.delenv("LIVE_CALLS_ENABLED", raising=False)
    with pytest.raises(ValueError, match="disabled"):
        OutboundSettings.load(env, authorized=True)
    monkeypatch.setenv("CALL_PROVIDER", "retell")
    monkeypatch.setenv("LIVE_CALLS_ENABLED", "true")
    with pytest.raises(ValueError, match="authorization"):
        OutboundSettings.load(env)


@pytest.mark.parametrize(("status", "expected", "retry"), [
    (401, "failed", None), (429, "failed", 180), (500, "ambiguous", None),
])
def test_http_failure_preserves_reservation_semantics(migrated_database, status, expected, retry):
    engine, _ = migrated_database
    config = settings()
    campaign_id = seed(engine, config)
    enqueue_contacts(engine, campaign_id, outbound=config, at=AT)
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(status, headers={"Retry-After": "180"}, json={"message": "do not log"})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        assert run_once(engine, campaign_id, RetellOutboundProvider(config, client), at=AT) == expected
    assert len(calls) == 1
    with Session(engine) as session:
        row = session.get(CallAttempt, 1)
        assert row.dispatch_id and row.send_started_at == AT and row.dispatch_day == "2026-12-06"
        next_attempt = session.scalar(select(CallAttempt).where(
            CallAttempt.contact_id == row.contact_id, CallAttempt.attempt_number == 2,
        ))
        assert (next_attempt.available_at if next_attempt else None) == (AT + retry if retry else None)


@pytest.mark.parametrize("decision", ["denied", "opt_out"])
def test_committed_revocation_between_claim_and_send_blocks_http(migrated_database, monkeypatch, decision):
    engine, _ = migrated_database
    config = settings(test_numbers=frozenset({min(NUMBERS)}))
    campaign_id = seed(engine, config)
    assert enqueue_contacts(engine, campaign_id, outbound=config, at=AT) == 1

    def revoke_after_claim(*args, **kwargs):
        with Session(engine) as session, session.begin():
            record_outbound_consent(session, 1, decision, source="fixture", recorded_at=AT)
        return commit_send(*args, **kwargs)

    def unexpected(request):
        pytest.fail("Unconsented contact reached the provider")

    monkeypatch.setattr("app.orchestration.worker.commit_send", revoke_after_claim)
    with httpx.Client(transport=httpx.MockTransport(unexpected)) as client:
        assert run_once(engine, campaign_id, RetellOutboundProvider(config, client), at=AT) == "cancelled"
    with Session(engine) as session:
        attempt = session.get(CallAttempt, 1)
        assert attempt.dispatch_day is None and attempt.send_started_at is None


def test_early_signed_terminal_events_link_and_release_without_start(migrated_database):
    engine, _ = migrated_database
    config = settings(max_active=1)
    campaign_id = seed(engine, config)
    enqueue_contacts(engine, campaign_id, outbound=config, at=AT)
    posts = []

    with TestClient(create_app(engine, KEY)) as webhook:
        def respond(request):
            body = json.loads(request.content)
            posts.append(body)
            assert request.method == "POST" and request.url.path == "/v2/create-phone-call"
            assert request.headers["Authorization"] == "Bearer synthetic-api"
            assert body["honor_internal_dnc"] is True
            assert body["idempotency_key"] == body["metadata"]["dispatch_id"]
            assert body["override_agent_version"] == "latest_published"
            with Session(engine) as session:
                row = session.get(CallAttempt, int(body["metadata"]["attempt_id"]))
                assert row.state == "submitting" and row.send_started_at == AT
                assert row.dispatch_id == body["metadata"]["dispatch_id"]
            if len(posts) == 1:
                ended = provider_call(body, status="not_connected")
                analyzed = {**ended, "call_analysis": {"custom_analysis_data": {"opt_out_requested": False}}}
                assert webhook.post("/webhooks/retell", content=b"{}").status_code == 401
                assert post(webhook, {"event": "call_ended", "call": ended}).status_code == 204
                assert post(webhook, {"event": "call_analyzed", "call": analyzed}).status_code == 204
                assert post(webhook, {"event": "call_analyzed", "call": analyzed}).status_code == 204
                late = provider_call(body, status="ongoing")
                assert post(webhook, {"event": "call_started", "call": late}).status_code == 204
            return httpx.Response(201, json=provider_call(body))

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            provider = RetellOutboundProvider(config, client)
            assert run_once(engine, campaign_id, provider, at=AT) == "failed"
            assert run_once(engine, campaign_id, provider, at=AT) == "accepted"
            assert run_once(engine, campaign_id, provider, at=AT) == "concurrency_limit"
    assert len(posts) == 2
    with Session(engine) as session:
        first = session.get(CallAttempt, 1)
        assert first.provider_call_id == "call_1"
        assert first.provider_status == "not_connected" and first.connected_at is None
        assert len(session.scalars(select(CallAnalysis)).all()) == 1


def test_ambiguous_timeout_is_not_resent_and_reconciliation_releases_slot(migrated_database):
    engine, _ = migrated_database
    config = settings(max_active=1)
    campaign_id = seed(engine, config)
    enqueue_contacts(engine, campaign_id, outbound=config, at=AT)
    sent = []
    lookups = []

    def respond(request):
        if request.url.path == "/v2/create-phone-call":
            sent.append(json.loads(request.content))
            raise httpx.ReadTimeout("simulated lost response", request=request)
        lookups.append(request.url.path)
        assert request.url.path == "/v3/list-calls"
        criteria = json.loads(request.content)["filter_criteria"]
        assert criteria["metadata"][0]["value"] == sent[0]["metadata"]["dispatch_id"]
        if len(lookups) == 1:
            return httpx.Response(200, json={"items": [], "has_more": False})
        return httpx.Response(200, json={
            "items": [provider_call(sent[0], status="ended", call_analysis={
                "custom_analysis_data": {"opt_out_requested": True},
            })], "has_more": False,
        })

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        provider = RetellOutboundProvider(config, client)
        recovery = RetellRecovery(config.api_key, client)
        assert run_once(engine, campaign_id, provider, at=AT) == "ambiguous"
        engine.dispose()
        assert run_once(engine, campaign_id, provider, at=AT + 120) == "concurrency_limit"
        assert reconcile_campaign(engine, campaign_id, recovery, at=AT + 120)["unresolved"] == 1
        assert reconcile_campaign(engine, campaign_id, recovery, at=AT + 120)["matched"] == 1
        assert reconcile_campaign(engine, campaign_id, recovery, at=AT + 121)["matched"] == 0
    assert len(sent) == 1
    with Session(engine) as session:
        assert session.get(CallAttempt, 1).state == "finished"
        assert session.get(CallAnalysis, 1).route == "suppressed"


def test_stale_unsent_claim_can_be_reclaimed_but_started_claim_only_reconciled(migrated_database):
    engine, _ = migrated_database
    config = settings(max_active=1)
    campaign_id = seed(engine, config)
    enqueue_contacts(engine, campaign_id, outbound=config, at=AT)
    old = claim_attempt(engine, campaign_id, "retell", lambda: AT, max_active=1, agent_id=config.agent_id)
    engine.dispose()
    replacement = claim_attempt(
        engine, campaign_id, "retell", lambda: AT + 90, max_active=1, agent_id=config.agent_id,
    )
    assert replacement.attempt_id == old.attempt_id and replacement.dispatch_id != old.dispatch_id
    assert commit_send(engine, old, lambda: AT + 90, allowed_numbers=NUMBERS) == "claim_lost"
    assert not isinstance(commit_send(engine, replacement, lambda: AT + 90, allowed_numbers=NUMBERS), str)
    engine.dispose()
    assert claim_attempt(engine, campaign_id, "retell", lambda: AT + 180, max_active=1,
                         agent_id=config.agent_id) == "concurrency_limit"
    with Session(engine) as session:
        assert session.get(CallAttempt, 1).state == "ambiguous"


def test_known_provider_id_reconciles_missing_events_and_releases_slot(migrated_database):
    engine, _ = migrated_database
    config = settings(max_active=1)
    campaign_id = seed(engine, config)
    enqueue_contacts(engine, campaign_id, outbound=config, at=AT)
    sent = []

    def respond(request):
        if request.method == "POST":
            sent.append(json.loads(request.content))
            return httpx.Response(201, json=provider_call(sent[-1]))
        assert request.url.path == "/v2/get-call/call_1"
        return httpx.Response(200, json=provider_call(sent[0], status="ended"))

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        provider = RetellOutboundProvider(config, client)
        assert run_once(engine, campaign_id, provider, at=AT) == "accepted"
        assert run_once(engine, campaign_id, provider, at=AT) == "concurrency_limit"
        assert reconcile_campaign(engine, campaign_id, RetellRecovery(config.api_key, client), at=AT)["matched"] == 1
        assert run_once(engine, campaign_id, provider, at=AT) == "accepted"
    assert len(sent) == 2



@pytest.mark.parametrize(("contact_limit", "slot_limit", "expected", "blocked"), [
    (100, 2, 2, "concurrency_limit"), (1, 5, 1, "contact_limit"),
])
def test_competing_workers_cannot_overreserve(migrated_database, contact_limit, slot_limit, expected, blocked):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier, Lock

    engine, _ = migrated_database
    config = settings(max_active=slot_limit)
    campaign_id = seed(engine, config)
    with Session(engine) as session, session.begin():
        session.get(Campaign, campaign_id).daily_contact_limit = contact_limit
    enqueue_contacts(engine, campaign_id, outbound=config, at=AT)
    contenders = Barrier(8, timeout=10)
    overlapping_requests = Barrier(expected, timeout=10)
    lock = Lock()
    dispatch_ids = []

    def respond(request):
        body = json.loads(request.content)
        with lock:
            dispatch_ids.append(body["idempotency_key"])
        overlapping_requests.wait()
        return httpx.Response(201, json=provider_call(body))

    with httpx.Client(transport=httpx.MockTransport(respond)) as client, ThreadPoolExecutor(max_workers=8) as pool:
        provider = RetellOutboundProvider(config, client)

        def tick(_):
            contenders.wait()
            return run_once(engine, campaign_id, provider, at=AT)

        outcomes = list(pool.map(tick, range(8)))
    assert outcomes.count("accepted") == expected
    assert outcomes.count(blocked) == 8 - expected
    assert len(set(dispatch_ids)) == len(dispatch_ids) == expected
    with Session(engine) as session:
        claimed = session.scalars(select(CallAttempt).where(CallAttempt.dispatch_day.is_not(None))).all()
        assert len(claimed) == expected
        assert all(attempt.state == "accepted" for attempt in claimed)


def test_outbound_benchmark(tmp_path):
    from scripts.validate_outbound import benchmark

    report = benchmark(tmp_path / "outbound-benchmark.sqlite3")
    assert report["failed_checks"] == []
    assert report["peak_concurrent_http_requests"] == report["peak_simulated_active_calls"] == 5
    assert report["real_phone_calls"] == 0


def test_create_response_with_different_correlation_is_ambiguous():
    def respond(request):
        body = json.loads(request.content)
        return httpx.Response(201, json=provider_call(body, metadata={"dispatch_id": "wrong"}))

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = RetellOutboundProvider(settings(), client).create_call(
            min(NUMBERS), dispatch_id="0" * 32, attempt_id=1,
        )
    assert result.state == "ambiguous" and result.call is None


def test_reservation_counts_against_quota_before_it_counts_as_a_sent_attempt(migrated_database):
    engine, _ = migrated_database
    config = settings()
    campaign_id = seed(engine, config)
    enqueue_contacts(engine, campaign_id, outbound=config, at=AT)
    claim = claim_attempt(engine, campaign_id, "retell", lambda: AT, agent_id=config.agent_id)
    with Session(engine) as session:
        before = load_report(session, at=AT)
    assert before["campaigns"][0]["attempts"] == 1
    assert before["metrics"]["attempts"] == before["metrics"]["unique_today"] == 0
    assert not isinstance(commit_send(engine, claim, lambda: AT, allowed_numbers=NUMBERS), str)
    with Session(engine) as session:
        after = load_report(session, at=AT)
    assert after["metrics"]["attempts"] == after["metrics"]["unique_today"] == 1
