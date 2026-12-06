from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import distinct, exists, func, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, aliased

from app.db.database import write_transaction
from app.db.models import CallAttempt, Campaign, Contact
from app.db.repositories import has_outbound_consent


SLOT_STATES = ("submitting", "ambiguous", "accepted")
STALE_AFTER = 90


@dataclass(frozen=True)
class Claim:
    attempt_id: int
    dispatch_id: str


@dataclass(frozen=True)
class DispatchTarget:
    phone: str = field(repr=False)


def reclaim_stale(session: Session, provider: str, now: int) -> None:
    stale = (
        CallAttempt.provider == provider, CallAttempt.state == "submitting",
        CallAttempt.reserved_at <= now - STALE_AFTER,
    )
    session.execute(update(CallAttempt).where(
        *stale, CallAttempt.send_started_at.is_(None),
    ).values(state="queued", dispatch_id=None, dispatch_day=None, reserved_at=None, dispatch_agent=None))
    session.execute(update(CallAttempt).where(
        *stale, CallAttempt.send_started_at.is_not(None),
    ).values(state="ambiguous"))


def campaign_date(campaign: Campaign, now: int) -> str | None:
    local = datetime.fromtimestamp(now, timezone.utc).astimezone(ZoneInfo(campaign.timezone))
    minute = local.hour * 60 + local.minute
    if campaign.window_start_minute <= minute < campaign.window_end_minute:
        return local.date().isoformat()
    return None


def claim_attempt(
    engine: Engine, campaign_id: int, provider: str, clock: Callable[[], int], *,
    max_active: int = 5, agent_id: str | None = None,
) -> Claim | str:
    with write_transaction(engine) as session:
        now = clock()
        campaign = session.get(Campaign, campaign_id)
        if campaign is None or campaign.provider != provider:
            raise ValueError("Choose an existing campaign for the configured provider.")
        if agent_id is not None and campaign.agent_reference != agent_id:
            raise ValueError("The campaign agent does not match the authorized agent.")
        if campaign.paused:
            return "paused"
        day = campaign_date(campaign, now)
        if day is None:
            return "outside_window"

        reclaim_stale(session, provider, now)
        count, contacts = session.execute(
            select(func.count(), func.count(distinct(CallAttempt.contact_id))).where(
                CallAttempt.campaign_id == campaign_id, CallAttempt.dispatch_day == day
            )
        ).one()
        if count >= campaign.daily_attempt_limit:
            return "attempt_limit"
        if session.scalar(select(func.count()).where(
            CallAttempt.provider == provider, CallAttempt.state.in_(SLOT_STATES)
        )) >= max_active:
            return "concurrency_limit"

        other = aliased(CallAttempt)
        occupied = exists(select(other.id).where(
            other.contact_id == CallAttempt.contact_id, other.state.in_(SLOT_STATES),
        ))
        due = select(CallAttempt).where(
            CallAttempt.campaign_id == campaign_id,
            CallAttempt.provider == provider,
            CallAttempt.state == "queued",
            func.coalesce(CallAttempt.available_at, CallAttempt.created_at) <= now,
            ~occupied,
        )
        if contacts >= campaign.daily_contact_limit:
            dispatched = select(CallAttempt.contact_id).where(
                CallAttempt.campaign_id == campaign_id, CallAttempt.dispatch_day == day
            )
            due = due.where(CallAttempt.contact_id.in_(dispatched))
        attempt = session.scalar(due.order_by(
            func.coalesce(CallAttempt.available_at, CallAttempt.created_at), CallAttempt.id
        ).limit(1))
        if attempt is None:
            return "contact_limit" if contacts >= campaign.daily_contact_limit else "idle"

        attempt.state = "submitting"
        attempt.dispatch_id = uuid4().hex
        attempt.dispatch_day = day
        attempt.reserved_at = now
        attempt.dispatch_agent = agent_id
        return Claim(attempt.id, attempt.dispatch_id)


def commit_send(
    engine: Engine, claim: Claim, clock: Callable[[], int], *,
    allowed_numbers: frozenset[str] | None = None, send_enabled: bool = True,
) -> DispatchTarget | str:
    with write_transaction(engine) as session:
        now = clock()
        attempt = session.get(CallAttempt, claim.attempt_id)
        if (attempt is None or attempt.dispatch_id != claim.dispatch_id
                or attempt.state != "submitting" or attempt.send_started_at is not None):
            return "claim_lost"
        if attempt.reserved_at <= now - STALE_AFTER:
            reclaim_stale(session, attempt.provider, now)
            return "claim_lost"
        campaign = session.get(Campaign, attempt.campaign_id)
        contact = session.get(Contact, attempt.contact_id)
        if not send_enabled or campaign.provider != attempt.provider or (
            attempt.provider == "retell" and campaign.agent_reference != attempt.dispatch_agent
        ):
            result = "cancelled"
        elif campaign.paused:
            result = "paused"
        elif campaign_date(campaign, now) != attempt.dispatch_day:
            result = "outside_window"
        elif not has_outbound_consent(session, contact.id, at=now) or not (
            contact.synthetic if attempt.provider == "mock"
            else allowed_numbers is not None and contact.phone_e164 in allowed_numbers
        ):
            result = "cancelled"
        else:
            attempt.send_started_at = now
            return DispatchTarget(contact.phone_e164)

        attempt.state = "cancelled" if result == "cancelled" else "queued"
        attempt.dispatch_day = None
        attempt.dispatch_id = None
        attempt.reserved_at = None
        attempt.dispatch_agent = None
        return result


def enqueue_retry(session: Session, attempt: CallAttempt, now: int, delay: int | None) -> None:
    if delay is None:
        return
    campaign = session.get(Campaign, attempt.campaign_id)
    if attempt.attempt_number < campaign.max_attempts_per_contact:
        session.add(CallAttempt(
            campaign_id=campaign.id, contact_id=attempt.contact_id, provider=attempt.provider,
            attempt_number=attempt.attempt_number + 1, state="queued", created_at=now,
            available_at=now + delay,
        ))
