import argparse
import json
from collections import Counter
from time import time
from zoneinfo import ZoneInfoNotFoundError

from sqlalchemy.exc import SQLAlchemyError

from app.db.database import make_engine, write_transaction
from app.db.models import Campaign
from app.providers.mock import MockVoiceProvider
from app.db.repositories import add_contact, record_outbound_consent
from app.orchestration.worker import enqueue_contacts, run_once


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a finite batch of mock campaign work.")
    campaign = parser.add_mutually_exclusive_group(required=True)
    campaign.add_argument("--campaign-id", type=int)
    campaign.add_argument("--seed-demo", action="store_true")
    parser.add_argument("--steps", type=int, default=5)
    args = parser.parse_args()
    if args.steps < 1:
        parser.error("--steps must be positive")

    engine = make_engine()
    try:
        campaign_id = args.campaign_id
        if args.seed_demo:
            with write_transaction(engine) as session:
                demo = Campaign(
                    name="Synthetic demo", campaign_type="mortgage_refinancing",
                    provider="mock", timezone="Asia/Jakarta", daily_contact_limit=100,
                    daily_attempt_limit=120, window_start_minute=0, window_end_minute=1440,
                    paused=False,
                )
                session.add(demo)
                session.flush()
                campaign_id = demo.id
                for index in range(100, 105):
                    contact = add_contact(session, f"+1202555{index:04d}", synthetic=True)
                    record_outbound_consent(
                        session, contact.id, "granted", source="demo fixture", recorded_at=int(time())
                    )

        enqueued = enqueue_contacts(engine, campaign_id)
        results = Counter()
        provider = MockVoiceProvider()
        for _ in range(args.steps):
            result = run_once(engine, campaign_id, provider)
            results[result] += 1
            if result in {"idle", "paused", "outside_window", "attempt_limit", "contact_limit"}:
                break
    except (SQLAlchemyError, ValueError, ZoneInfoNotFoundError):
        parser.exit(1, "Simulation failed. Check migrations, campaign settings and whether demo contacts already exist.\n")
    finally:
        engine.dispose()
    print(json.dumps({"campaign_id": campaign_id, "enqueued": enqueued, "simulated": dict(results)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
