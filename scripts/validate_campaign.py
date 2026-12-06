"""Run the reproducible 200-contact reliability simulation with no provider network calls."""

import argparse
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from time import perf_counter
from xml.etree import ElementTree

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, select
from sqlalchemy.orm import Session

from app.db.database import ROOT, make_engine, write_transaction
from app.db.models import CallAnalysis, CallAttempt, Campaign
from app.providers.mock import MockOutcome, MockVoiceProvider
from app.web.reporting import load_report
from app.db.repositories import add_contact, record_outbound_consent
from app.orchestration.worker import enqueue_contacts, run_once


START = int(datetime(2026, 12, 6, 3, tzinfo=timezone.utc).timestamp())
DAY = "2026-12-06"
CONTACT_LIMIT = 100
ATTEMPT_LIMIT = 120
WORKER_LIMIT = 5
ELIGIBLE = 150
WITHOUT_CONSENT = 30
OPTED_OUT = 20

BASE = {
    "conversation_consent": "granted", "has_active_kpr": "yes", "mortgage_duration_months": 120,
    "primary_concern": "high_interest_rate", "refinancing_interest": "interested",
    "follow_up_consent": "granted", "callback_requested": False, "opt_out_requested": False,
    "callback_preferred_time": "unknown",
}
SCENARIOS = (
    ("interested_with_permission", {}),
    ("interested_without_permission", {"follow_up_consent": "denied"}),
    ("no_active_mortgage", {"has_active_kpr": "no", "mortgage_duration_months": -1,
                           "refinancing_interest": "not_applicable", "follow_up_consent": "unknown"}),
    ("undecided", {"refinancing_interest": "undecided", "follow_up_consent": "denied"}),
    ("busy_callback", {"conversation_consent": "deferred", "callback_requested": True,
                      "follow_up_consent": "unknown", "callback_preferred_time": "tomorrow at 14:30"}),
    ("explicit_rejection", {"refinancing_interest": "not_interested", "follow_up_consent": "denied"}),
    ("explicit_opt_out", {"opt_out_requested": True, "callback_requested": True}),
    ("consent_withdrawal", {"conversation_consent": "denied", "opt_out_requested": True,
                            "follow_up_consent": "denied"}),
    ("incomplete_extraction", {"opt_out_requested": None, "mortgage_duration_months": -2}),
    ("temporary_failure", {}),
)


class InstrumentedMock(MockVoiceProvider):
    def __init__(self):
        self.lock = Lock()
        self.in_flight = 0
        self.peak = 0
        self.calls: Counter = Counter()
        self.failures: Counter = Counter()

    def simulate(self, attempt_id: int) -> tuple[MockOutcome, str | None]:
        with self.lock:
            self.in_flight += 1
            self.peak = max(self.peak, self.in_flight)
            self.calls[attempt_id] += 1
        try:
            if attempt_id <= ELIGIBLE and attempt_id % len(SCENARIOS) == 0:
                outcome = MockOutcome.RATE_LIMITED if attempt_id % 20 == 0 else MockOutcome.TRANSIENT_FAILURE
                with self.lock:
                    self.failures[outcome.value] += 1
                return outcome, None
            return super().simulate(attempt_id)
        finally:
            with self.lock:
                self.in_flight -= 1

    def analysis_for(self, attempt_id: int) -> dict:
        overrides = (
            SCENARIOS[(attempt_id - 1) % len(SCENARIOS)][1] if attempt_id <= ELIGIBLE
            else {"refinancing_interest": "not_interested", "follow_up_consent": "denied"}
        )
        return {"custom_analysis_data": {**BASE, **overrides}}


def populate(engine) -> tuple[int, set[int], set[int], set[int]]:
    eligible, no_consent, opted_out = set(), set(), set()
    with write_transaction(engine) as session:
        campaign = Campaign(
            name="Phase 7 synthetic validation", campaign_type="mortgage_refinancing",
            provider="mock", timezone="Asia/Jakarta", daily_contact_limit=CONTACT_LIMIT,
            daily_attempt_limit=ATTEMPT_LIMIT, max_attempts_per_contact=2, paused=False,
        )
        session.add(campaign)
        session.flush()
        for index in range(ELIGIBLE + WITHOUT_CONSENT + OPTED_OUT):
            contact = add_contact(session, f"+1202555{100 + index:04d}", synthetic=True)
            if index < ELIGIBLE:
                eligible.add(contact.id)
                record_outbound_consent(session, contact.id, "granted", source="simulation", recorded_at=START - 2)
            elif index < ELIGIBLE + WITHOUT_CONSENT:
                no_consent.add(contact.id)
            else:
                opted_out.add(contact.id)
                record_outbound_consent(session, contact.id, "granted", source="simulation", recorded_at=START - 2)
                record_outbound_consent(session, contact.id, "opt_out", source="simulation", recorded_at=START - 1)
        return campaign.id, eligible, no_consent, opted_out


def drain(engine, campaign_id: int, provider: InstrumentedMock, *, at: int) -> Counter:
    stops = {"idle", "contact_limit", "attempt_limit", "paused", "outside_window"}
    results: Counter = Counter()
    with ThreadPoolExecutor(max_workers=WORKER_LIMIT) as pool:
        for _ in range(ATTEMPT_LIMIT + 1):
            batch = list(pool.map(
                lambda _: run_once(engine, campaign_id, provider, at=at), range(WORKER_LIMIT)
            ))
            results.update(batch)
            if all(result in stops for result in batch):
                return results
    raise RuntimeError("Worker did not reach a terminal batch within the validation bound.")


def exercise(path: Path) -> dict:
    start = perf_counter()
    url = URL.create("sqlite", database=str(path.resolve()))
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")

    provider = InstrumentedMock()
    engine = make_engine(url)
    try:
        campaign_id, eligible, no_consent, opted_out = populate(engine)
        enqueued = enqueue_contacts(engine, campaign_id, at=START)
        first_pass = drain(engine, campaign_id, provider, at=START)
    finally:
        engine.dispose()

    # A fresh engine recreates the app's database connections with the same persisted queue.
    engine = make_engine(url)
    try:
        with Session(engine) as session:
            before_retry = load_report(session, at=START)
        second_pass = drain(engine, campaign_id, provider, at=START + 120)
        with Session(engine) as session:
            report = load_report(session, at=START + 120)
            rows = session.scalars(select(CallAttempt).where(CallAttempt.campaign_id == campaign_id)).all()
            analyses = {
                row.attempt_id: row for row in session.scalars(select(CallAnalysis))
            }
    finally:
        engine.dispose()

    dispatched = [row for row in rows if row.dispatch_day == DAY]
    distinct_contacts = {row.contact_id for row in dispatched}
    retries = [row for row in dispatched if row.attempt_number > 1]
    queued = {row.contact_id for row in rows if row.state == "queued"}
    states = Counter(row.state for row in dispatched)
    routes = Counter(item.route for item in analyses.values())
    not_interested = sum(
        item.route == "none" and item.report["extraction"].get("refinancing_interest") == "not_interested"
        for item in analyses.values()
    )
    duplicate_dispatches = sum(count - 1 for count in provider.calls.values() if count > 1)
    consent_violations = len(distinct_contacts - eligible)
    opted_out_during_simulation = {
        row.contact_id for row in dispatched
        if row.id in analyses and analyses[row.id].report["extraction"].get("opt_out_requested") is True
    }
    opt_out_violations = len(opted_out & distinct_contacts) + sum(
        row.contact_id in opted_out_during_simulation for row in retries
    )
    by_key = {(row.contact_id, row.attempt_number): row for row in dispatched}
    retry_without_failed_predecessor = sum(
        (prior := by_key.get((row.contact_id, row.attempt_number - 1))) is None or prior.state != "failed"
        for row in retries
    )
    metrics = report["metrics"]
    reconciliation = {
        "quota_contacts": report["campaigns"][0]["contacts"] == len(distinct_contacts),
        "quota_attempts": report["campaigns"][0]["attempts"] == len(dispatched),
        "attempts": metrics["attempts"] == len(dispatched),
        "simulated_completions": metrics["simulated"] == states["finished"],
        "qualified_leads": metrics["leads"] == routes["lead_review"],
        "callback_candidates": metrics["callbacks"] == routes["callback_review"],
        "opt_out_outcomes": metrics["opt_outs"] == len(opted_out_during_simulation),
        "provider_connections": metrics["connected"] == metrics["completed"] == 0,
        "missing_provider_telemetry": all(metrics[key] is None for key in ("duration", "cost", "latency")),
        "simulation_labels": all(row["simulated"] for row in report["calls"]),
    }
    accepted = {
        "daily_capacity": len(distinct_contacts) == states["finished"] == CONTACT_LIMIT,
        "quota_overflow": queued == eligible - distinct_contacts and len(queued) == ELIGIBLE - CONTACT_LIMIT,
        "consent_enforcement": enqueued == ELIGIBLE and consent_violations == 0 and not (distinct_contacts & no_consent),
        "opt_out_enforcement": opt_out_violations == 0,
        "attempt_quota_and_retry": len(dispatched) <= ATTEMPT_LIMIT and len(retries) == 10
                                   and len(provider.calls) == len(dispatched) and retry_without_failed_predecessor == 0,
        "concurrency": 1 <= provider.peak <= WORKER_LIMIT,
        "duplicate_prevention": duplicate_dispatches == 0,
        "restart_retains_quota": before_retry["metrics"]["contacts"] == CONTACT_LIMIT
                                 and before_retry["metrics"]["attempts"] == CONTACT_LIMIT,
        "callback_review_only": routes["callback_review"] == 10 and all(
            row.attempt_number == 1 for row in dispatched
            if row.id in analyses and analyses[row.id].route == "callback_review"
        ),
        "reporting_reconciliation": all(reconciliation.values()),
    }
    return {
        "executed_at_utc": datetime.now(timezone.utc).isoformat(),
        "mode": "simulation",
        "configuration": {
            "timezone": "Asia/Jakarta", "campaign_date": DAY, "calling_window": "09:00–17:00",
            "unique_contact_limit": CONTACT_LIMIT, "attempt_limit": ATTEMPT_LIMIT,
            "worker_limit": WORKER_LIMIT, "max_attempts_per_contact": 2,
            "scenario_assignment": "First-attempt ID modulo 10; every second temporary failure is rate-limited",
        },
        "population": {"total": ELIGIBLE + WITHOUT_CONSENT + OPTED_OUT, "eligible": ELIGIBLE,
                       "without_consent": WITHOUT_CONSENT, "opted_out": OPTED_OUT},
        "unique_dispatched": len(distinct_contacts),
        "eligible_deferred": len(queued),
        "attempts": len(dispatched),
        "simulated_completions": states["finished"],
        "provider_connections": metrics["connected"],
        "peak_in_flight": provider.peak,
        "retry_count": len(retries),
        "temporary_failures": dict(provider.failures),
        "consent_violations": consent_violations,
        "opt_out_violations": opt_out_violations,
        "duplicate_dispatches": duplicate_dispatches,
        "scenario_counts": dict(Counter(
            SCENARIOS[(row.id - 1) % len(SCENARIOS)][0] for row in dispatched if row.attempt_number == 1
        )),
        "attempt_states": dict(states),
        "review_routes": dict(routes),
        "explicit_not_interested": not_interested,
        "before_restart_ticks": dict(first_pass),
        "after_restart_ticks": dict(second_pass),
        "reporting_reconciliation": reconciliation,
        "acceptance": accepted,
        "failed_acceptance_criteria": [key for key, passed in accepted.items() if not passed],
        "known_limitations": [
            "Five worker threads are configured; SQLite serializes mock dispatch.",
            "Rate limits and conversation outcomes are synthetic. No provider billing, voice or telephone events occurred.",
            "Callback and human follow-up decisions are review-only.",
        ],
        "duration_seconds": round(perf_counter() - start, 3),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, help="New SQLite file. Defaults to a disposable database.")
    parser.add_argument("--output", type=Path, default=ROOT / "output" / "validation" / "campaign_simulation.json")
    parser.add_argument("--pytest-junit", type=Path, help="Optional pytest JUnit report for execution counts.")
    args = parser.parse_args()
    if args.database is not None:
        if args.database.resolve() == args.output.resolve():
            parser.error("The database and report must use separate paths.")
        try:
            with args.database.open("xb"):
                pass
        except FileExistsError:
            parser.error("--database must be a new file.")
        report = exercise(args.database)
    else:
        with TemporaryDirectory(prefix="campaign-reliability-") as directory:
            report = exercise(Path(directory) / "simulation.sqlite3")
    report["automated_tests"] = None
    if args.pytest_junit is not None:
        root = ElementTree.parse(args.pytest_junit).getroot()
        suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
        if not suites:
            parser.error("--pytest-junit must contain a test suite.")
        counts = {name: sum(int(suite.get(name, "0")) for suite in suites)
                  for name in ("tests", "failures", "errors", "skipped")}
        counts["passed"] = counts["tests"] - counts["failures"] - counts["errors"] - counts["skipped"]
        report["automated_tests"] = counts
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Validation report written to {args.output}")
    failed_tests = report["automated_tests"] and (counts["failures"] or counts["errors"])
    return int(bool(report["failed_acceptance_criteria"] or failed_tests))


if __name__ == "__main__":
    raise SystemExit(main())
