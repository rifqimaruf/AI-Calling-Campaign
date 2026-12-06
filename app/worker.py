from contextlib import contextmanager
from datetime import datetime, timezone
from time import time
from zoneinfo import ZoneInfo

from sqlalchemy import distinct, exists, func, or_, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.models import CallAttempt, Campaign, Contact
from app.providers.mock import MockOutcome, MockVoiceProvider
from app.repositories import has_outbound_consent


@contextmanager
def write_transaction(engine: Engine):
    if engine.dialect.name != "sqlite":
        raise ValueError("The mock worker requires SQLite.")
    with Session(engine) as session, session.begin():
        session.execute(text("BEGIN IMMEDIATE"))
        yield session


def enqueue_contacts(engine: Engine, campaign_id: int, *, at: int | None = None) -> int:
    with write_transaction(engine) as session:
        now = int(time()) if at is None else at
        campaign = session.get(Campaign, campaign_id)
        if campaign is None or campaign.provider != "mock":
            raise ValueError("Choose an existing mock campaign.")
        has_attempt = exists().where(
            CallAttempt.campaign_id == campaign_id, CallAttempt.contact_id == Contact.id
        )
        candidates = session.scalars(
            select(Contact.id).where(Contact.synthetic.is_(True), ~has_attempt).order_by(Contact.id)
        )
        count = 0
        for contact_id in candidates:
            if has_outbound_consent(session, contact_id, at=now):
                session.add(CallAttempt(
                    campaign_id=campaign_id, contact_id=contact_id, attempt_number=1,
                    provider="mock", state="queued", created_at=now, available_at=now,
                ))
                count += 1
        return count


def run_once(
    engine: Engine, campaign_id: int, provider: MockVoiceProvider, *, at: int | None = None
) -> str:
    with write_transaction(engine) as session:
        now = int(time()) if at is None else at
        campaign = session.get(Campaign, campaign_id)
        if campaign is None or campaign.provider != "mock":
            raise ValueError("Choose an existing mock campaign.")
        if campaign.paused:
            return "paused"

        local = datetime.fromtimestamp(now, timezone.utc).astimezone(ZoneInfo(campaign.timezone))
        minute = local.hour * 60 + local.minute
        if not campaign.window_start_minute <= minute < campaign.window_end_minute:
            return "outside_window"
        day = local.date().isoformat()
        dispatched = select(CallAttempt.contact_id).where(
            CallAttempt.campaign_id == campaign_id, CallAttempt.dispatch_day == day
        )
        count, contacts = session.execute(
            select(func.count(), func.count(distinct(CallAttempt.contact_id))).where(
                CallAttempt.campaign_id == campaign_id, CallAttempt.dispatch_day == day
            )
        ).one()
        if count >= campaign.daily_attempt_limit:
            return "attempt_limit"

        due = select(CallAttempt).where(
            CallAttempt.campaign_id == campaign_id,
            CallAttempt.provider == "mock",
            CallAttempt.state == "queued",
            func.coalesce(CallAttempt.available_at, CallAttempt.created_at) <= now,
        )
        if contacts >= campaign.daily_contact_limit:
            due = due.where(CallAttempt.contact_id.in_(dispatched))
        attempt = session.scalar(due.order_by(
            func.coalesce(CallAttempt.available_at, CallAttempt.created_at), CallAttempt.id
        ).limit(1))
        if attempt is None:
            return "contact_limit" if contacts >= campaign.daily_contact_limit else "idle"

        contact = session.get(Contact, attempt.contact_id)
        if not contact.synthetic or not has_outbound_consent(session, contact.id, at=now):
            attempt.state = "cancelled"
            return "cancelled"

        outcome, provider_id = provider.simulate(attempt.id)
        attempt.dispatch_day = day
        attempt.provider_call_id = provider_id
        if outcome in (MockOutcome.FINISHED, MockOutcome.AMBIGUOUS):
            attempt.state = outcome.value
            return attempt.state

        attempt.state = "failed"
        if outcome == MockOutcome.TRANSIENT_FAILURE and attempt.attempt_number < campaign.max_attempts_per_contact:
            session.add(CallAttempt(
                campaign_id=campaign_id, contact_id=contact.id, provider="mock",
                attempt_number=attempt.attempt_number + 1, state="queued", created_at=now,
                available_at=now + 60,
            ))
        return "failed"
