"""Run authorized Retell test dispatch or reconcile existing provider records."""

import argparse
import json
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import httpx
from dotenv import dotenv_values
from sqlalchemy.exc import SQLAlchemyError

from app.db.database import ROOT, make_engine
from app.providers.base import ProviderReadError
from app.providers.retell_outbound import OutboundSettings, RetellOutboundProvider, RetellRecovery
from app.orchestration.reconciliation import reconcile_campaign
from app.orchestration.worker import enqueue_contacts, run_once


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--campaign-id", type=int, required=True)
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--authorize-test-dispatch", action="store_true")
    operation.add_argument("--reconcile-only", action="store_true")
    args = parser.parse_args()
    env_file = ROOT / ".env"
    engine = make_engine()
    try:
        with httpx.Client(timeout=15, trust_env=False) as client:
            if args.reconcile_only:
                key = (os.environ.get("RETELL_API_KEY", dotenv_values(env_file, interpolate=False).get("RETELL_API_KEY")) or "").strip()
                if not key:
                    raise ValueError("Retell API key is required for reconciliation.")
                report = reconcile_campaign(engine, args.campaign_id, RetellRecovery(key, client))
            else:
                settings = OutboundSettings.load(env_file, authorized=args.authorize_test_dispatch)
                provider = RetellOutboundProvider(settings, client)
                enqueued = enqueue_contacts(engine, args.campaign_id, outbound=settings)
                with ThreadPoolExecutor(max_workers=settings.max_active) as pool:
                    states = Counter(pool.map(
                        lambda _: run_once(engine, args.campaign_id, provider), range(settings.max_active),
                    ))
                report = {"enqueued": enqueued, "dispatch_results": dict(states)}
        print(json.dumps(report))
        return 1 if report.get("lookup_failed") or report.get("unresolved") else 0
    except (LookupError, ProviderReadError, SQLAlchemyError, ValueError):
        print("Operation stopped. Check campaign, authorization, provider settings and database schema.")
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
