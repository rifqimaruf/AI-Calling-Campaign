from time import time

from sqlalchemy import or_, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.db.database import write_transaction
from app.orchestration.dispatch_queue import reclaim_stale
from app.db.models import CallAnalysis, CallAttempt, Campaign
from app.providers.base import ProviderReadError
from app.providers.retell_outbound import RetellRecovery
from app.orchestration.webhooks import process_retell_event


def reconcile_campaign(engine: Engine, campaign_id: int, provider: RetellRecovery, *, at: int | None = None) -> dict:
    now = int(time()) if at is None else at
    with write_transaction(engine) as session:
        campaign = session.get(Campaign, campaign_id)
        if campaign is None or campaign.provider != "retell":
            raise ValueError("Choose an existing Retell campaign.")
        mortgage = campaign.campaign_type == "mortgage_refinancing"
        reclaim_stale(session, "retell", now)
    with Session(engine) as session:
        due = CallAttempt.state.in_(("ambiguous", "accepted"))
        if mortgage:
            due = or_(due, (
                CallAttempt.state.in_(("finished", "failed")) & CallAttempt.provider_call_id.is_not(None)
                & ~select(CallAnalysis.attempt_id).where(CallAnalysis.attempt_id == CallAttempt.id).exists()
            ))
        pending = session.execute(select(
            CallAttempt.dispatch_agent, CallAttempt.dispatch_id, CallAttempt.provider_call_id,
        ).where(
            CallAttempt.campaign_id == campaign_id,
            CallAttempt.provider == "retell", CallAttempt.dispatch_id.is_not(None), due,
        )).all()
    counts = {"matched": 0, "unresolved": 0, "lookup_failed": 0}
    for agent, dispatch_id, call_id in pending:
        try:
            call = provider.lookup_dispatch(agent, dispatch_id, call_id)
        except ProviderReadError:
            counts["lookup_failed"] += 1
            continue
        if not isinstance(call, dict) or (call_id is not None and call.get("call_id") != call_id):
            counts["unresolved"] += 1
            continue
        if call_id is None:
            metadata = call.get("metadata")
            if not isinstance(metadata, dict) or metadata.get("dispatch_id") != dispatch_id:
                counts["unresolved"] += 1
                continue
        result = process_retell_event(
            engine, "reconciled", call, at=int(time()) if at is None else at,
        )
        counts["matched" if result else "unresolved"] += 1
    return counts
