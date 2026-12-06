"""Measure outbound reservation and lifecycle behavior using only HTTP mock transport."""

import argparse
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Lock
from time import perf_counter, sleep

import httpx
from alembic import command
from alembic.config import Config
from sqlalchemy import URL, select
from sqlalchemy.orm import Session

from app.db.database import ROOT, make_engine, write_transaction
from app.db.models import CallAttempt, Campaign, Contact
from app.providers.retell_outbound import OutboundSettings, RetellOutboundProvider
from app.db.repositories import add_contact, record_outbound_consent
from app.orchestration.webhooks import process_retell_event
from app.orchestration.worker import enqueue_contacts, run_once


AT = int(datetime(2026, 12, 6, 3, tzinfo=timezone.utc).timestamp())
LIMIT = 5


class DelayedPhoneAPI:
    def __init__(self):
        self.lock = Lock()
        self.barrier = Barrier(LIMIT, timeout=10)
        self.http_active = 0
        self.http_peak = 0
        self.call_peak = 0
        self.dispatches: Counter = Counter()
        self.registered: dict = {}
        self.active: dict = {}

    def __call__(self, request):
        if request.method != "POST" or request.url.path != "/v2/create-phone-call":
            raise AssertionError("Unexpected route in mock transport.")
        body = json.loads(request.content)
        dispatch_id = body["idempotency_key"]
        with self.lock:
            self.dispatches[dispatch_id] += 1
            self.http_active += 1
            self.http_peak = max(self.http_peak, self.http_active)
        try:
            self.barrier.wait()
            sleep(0.025)
            call = {
                "call_id": "mock_call_" + body["metadata"]["attempt_id"],
                "call_type": "phone_call", "direction": "outbound", "call_status": "registered",
                "agent_id": body["override_agent_id"], "metadata": body["metadata"],
                "from_number": body["from_number"], "to_number": body["to_number"],
            }
            with self.lock:
                self.registered[call["call_id"]] = call
            return httpx.Response(201, json=call)
        finally:
            with self.lock:
                self.http_active -= 1


def benchmark(path: Path) -> dict:
    start = perf_counter()
    url = URL.create("sqlite", database=str(path))
    migration = Config(str(ROOT / "alembic.ini"))
    migration.attributes["database_url"] = url
    command.upgrade(migration, "head")
    engine = make_engine(url)
    numbers = frozenset(
        f"+1{area}55501{index:02d}" for area, count in ((202, 100), (415, 50)) for index in range(count)
    )
    settings = OutboundSettings(
        api_key="synthetic-key", webhook_key="synthetic-webhook", sender="+14155550197",
        agent_id="agent_benchmark_fixture", test_numbers=numbers, enabled=True,
    )
    fake = DelayedPhoneAPI()
    without_consent, opted_out = "+14155550198", "+14155550199"
    try:
        with write_transaction(engine) as session:
            campaign = Campaign(
                name="Synthetic outbound benchmark", campaign_type="mortgage_refinancing",
                provider="retell", agent_reference=settings.agent_id, timezone="Asia/Jakarta",
                daily_contact_limit=100, daily_attempt_limit=120, paused=False,
            )
            session.add(campaign)
            session.flush()
            campaign_id = campaign.id
            for number in sorted(numbers):
                contact = add_contact(session, number, synthetic=True)
                record_outbound_consent(session, contact.id, "granted", source="benchmark", recorded_at=AT - 1)
            # These two test numbers are authorized by the allowlist but not eligible by consent.
            for number in (without_consent, opted_out):
                contact = add_contact(session, number, synthetic=True)
                if number == opted_out:
                    record_outbound_consent(session, contact.id, "granted", source="benchmark", recorded_at=AT - 2)
                    record_outbound_consent(session, contact.id, "opt_out", source="benchmark", recorded_at=AT - 1)
        settings = replace(settings, test_numbers=numbers | {without_consent, opted_out})
        enqueued = enqueue_contacts(engine, campaign_id, outbound=settings, at=AT)
        accepted = limit_blocks = max_persisted_slots = max_persisted_active = 0
        with (
            httpx.Client(transport=httpx.MockTransport(fake)) as client,
            ThreadPoolExecutor(max_workers=LIMIT) as pool,
        ):
            provider = RetellOutboundProvider(settings, client)
            for _ in range(100 // LIMIT):
                results = list(pool.map(lambda _: run_once(engine, campaign_id, provider, at=AT), range(LIMIT)))
                if results != ["accepted"] * LIMIT:
                    raise RuntimeError("Mock batch did not produce five accepted calls.")
                accepted += len(results)
                limit_blocks += run_once(engine, campaign_id, provider, at=AT) == "concurrency_limit"
                with Session(engine) as session:
                    reserved = session.scalars(select(CallAttempt.id).where(
                        CallAttempt.state.in_(("submitting", "accepted", "ambiguous")),
                    )).all()
                    max_persisted_slots = max(max_persisted_slots, len(reserved))
                for identifier, call in list(fake.registered.items()):
                    if not process_retell_event(engine, "call_started", {**call, "call_status": "ongoing"}, at=AT):
                        raise RuntimeError("Synthetic call start did not match the accepted reservation.")
                    fake.active[identifier] = fake.registered.pop(identifier)
                    fake.call_peak = max(fake.call_peak, len(fake.active))
                with Session(engine) as session:
                    active = session.scalars(select(CallAttempt.id).where(
                        CallAttempt.state == "accepted", CallAttempt.provider_status == "ongoing",
                    )).all()
                    max_persisted_active = max(max_persisted_active, len(active))
                for identifier, call in list(fake.active.items()):
                    analysis = {"custom_analysis_data": {"opt_out_requested": False}}
                    process_retell_event(engine, "call_analyzed", {
                        **call, "call_status": "ended", "call_analysis": analysis,
                    }, at=AT)
                    del fake.active[identifier]
            overflow_result = run_once(engine, campaign_id, provider, at=AT)
        with Session(engine) as session:
            attempts = session.scalars(select(CallAttempt)).all()
            dispatched = [attempt for attempt in attempts if attempt.send_started_at is not None]
            queued = sum(attempt.state == "queued" for attempt in attempts)
            unique = len({attempt.contact_id for attempt in dispatched})
            dialed = Counter(session.get(Contact, attempt.contact_id).phone_e164 for attempt in dispatched)
            violations = sum(count for number, count in dialed.items() if number not in numbers)
            finished = sum(attempt.state == "finished" for attempt in dispatched)
            connected = sum(attempt.connected_at is not None for attempt in dispatched)
    finally:
        engine.dispose()

    duplicates = sum(count - 1 for count in fake.dispatches.values())
    checks = {
        "five_overlapping_http_requests": fake.http_peak == LIMIT,
        "five_simulated_active_calls": fake.call_peak == max_persisted_active == LIMIT,
        "persisted_slot_limit": max_persisted_slots == LIMIT and limit_blocks == 20,
        "daily_contact_limit": unique == 100 and enqueued == 150 and queued == 50 and overflow_result == "contact_limit",
        "completed_lifecycle": accepted == connected == finished == 100 and not fake.active,
        "no_unconsented_or_opted_out_dispatch": violations == 0,
        "no_duplicate_requests": duplicates == 0 and len(fake.dispatches) == len(dispatched) == 100,
    }
    return {
        "executed_at_utc": datetime.now(timezone.utc).isoformat(),
        "mode": "httpx_mock_transport",
        "eligible_synthetic_contacts": 150,
        "ineligible_synthetic_contacts": 2,
        "daily_contact_limit": 100,
        "daily_attempt_limit": 120,
        "configured_slot_limit": LIMIT,
        "peak_concurrent_http_requests": fake.http_peak,
        "peak_simulated_active_calls": fake.call_peak,
        "peak_observed_persisted_slots": max_persisted_slots,
        "peak_persisted_simulated_ongoing_calls": max_persisted_active,
        "dispatch_attempts": len(dispatched),
        "unique_contacts_dispatched": unique,
        "eligible_deferred": queued,
        "simulated_connected": connected,
        "simulated_finished": finished,
        "real_phone_calls": 0,
        "duplicate_requests": duplicates,
        "eligibility_violations": violations,
        "missing_consent_dispatches": dialed[without_consent],
        "opt_out_dispatches": dialed[opted_out],
        "extra_ticks_blocked_at_slot_limit": limit_blocks,
        "checks": checks,
        "failed_checks": [name for name, passed in checks.items() if not passed],
        "elapsed_seconds": round(perf_counter() - start, 3),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "output" / "validation" / "phase9_outbound_benchmark.json")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="retell-outbound-benchmark-") as tmp:
        report = benchmark(Path(tmp) / "outbound.sqlite3")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return int(bool(report["failed_checks"]))


if __name__ == "__main__":
    raise SystemExit(main())
