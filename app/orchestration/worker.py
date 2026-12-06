from time import time

from sqlalchemy import exists, select
from sqlalchemy.engine import Engine

from app.db.database import write_transaction
from app.orchestration.dispatch_queue import claim_attempt, commit_send, enqueue_retry
from app.db.models import CallAttempt, Campaign, Contact
from app.orchestration.post_call import record_mortgage_analysis
from app.providers.mock import MockOutcome, MockVoiceProvider
from app.providers.retell_outbound import OutboundSettings, RetellOutboundProvider
from app.db.repositories import has_outbound_consent
from app.orchestration.webhooks import apply_retell_update, bind_retell_call


def enqueue_contacts(
    engine: Engine, campaign_id: int, *, at: int | None = None,
    outbound: OutboundSettings | None = None,
) -> int:
    with write_transaction(engine) as session:
        now = int(time()) if at is None else at
        campaign = session.get(Campaign, campaign_id)
        provider = "retell" if outbound is not None else "mock"
        if campaign is None or campaign.provider != provider:
            raise ValueError("Choose an existing campaign for the configured provider.")
        if outbound is not None and campaign.agent_reference != outbound.agent_id:
            raise ValueError("The campaign agent does not match the authorized agent.")
        has_attempt = exists().where(
            CallAttempt.campaign_id == campaign_id, CallAttempt.contact_id == Contact.id
        )
        can_enroll = Contact.synthetic.is_(True) if outbound is None else Contact.phone_e164.in_(outbound.test_numbers)
        candidates = session.scalars(
            select(Contact.id).where(can_enroll, ~has_attempt).order_by(Contact.id)
        )
        count = 0
        for contact_id in candidates:
            if has_outbound_consent(session, contact_id, at=now):
                session.add(CallAttempt(
                    campaign_id=campaign_id, contact_id=contact_id, attempt_number=1,
                    provider=provider, state="queued", created_at=now, available_at=now,
                ))
                count += 1
        return count


def run_once(
    engine: Engine, campaign_id: int, provider: MockVoiceProvider | RetellOutboundProvider, *,
    at: int | None = None, max_active: int = 5,
) -> str:
    def clock() -> int:
        return int(time()) if at is None else at

    outbound = provider.settings if isinstance(provider, RetellOutboundProvider) else None
    if type(max_active) is not int or not 1 <= max_active <= 5:
        raise ValueError("Maximum active calls must be between 1 and 5.")
    claim = claim_attempt(
        engine, campaign_id, "retell" if outbound is not None else "mock", clock,
        max_active=min(max_active, outbound.max_active) if outbound is not None else max_active,
        agent_id=outbound.agent_id if outbound is not None else None,
    )
    if isinstance(claim, str):
        return claim
    target = commit_send(
        engine, claim, clock, allowed_numbers=outbound.test_numbers if outbound is not None else None,
        send_enabled=outbound.enabled if outbound is not None else True,
    )
    if isinstance(target, str):
        return target

    if isinstance(provider, RetellOutboundProvider):
        result = provider.create_call(target.phone, dispatch_id=claim.dispatch_id, attempt_id=claim.attempt_id)
        with write_transaction(engine) as session:
            attempt = session.get(CallAttempt, claim.attempt_id)
            if result.call is not None and bind_retell_call(session, attempt, result.call["call_id"]):
                apply_retell_update(session, attempt, "create_response", result.call, at=clock())
            elif attempt.provider_call_id is None:
                attempt.state = result.state if result.call is None else "ambiguous"
                enqueue_retry(session, attempt, clock(), result.retry_delay)
            return attempt.state

    outcome, provider_id = provider.simulate(claim.attempt_id)
    analysis = provider.analysis_for(claim.attempt_id) if outcome == MockOutcome.FINISHED else None
    with write_transaction(engine) as session:
        attempt = session.get(CallAttempt, claim.attempt_id)
        attempt.provider_call_id = provider_id
        if outcome in (MockOutcome.FINISHED, MockOutcome.AMBIGUOUS):
            attempt.state = outcome.value
            if analysis is not None and session.get(Campaign, campaign_id).campaign_type == "mortgage_refinancing":
                record_mortgage_analysis(
                    session, attempt, analysis, completed=True, source="mock_analysis", at=clock(),
                )
        else:
            attempt.state = "failed"
            delay = {MockOutcome.TRANSIENT_FAILURE: 60, MockOutcome.RATE_LIMITED: 120}.get(outcome)
            enqueue_retry(session, attempt, clock(), delay)
        return attempt.state
