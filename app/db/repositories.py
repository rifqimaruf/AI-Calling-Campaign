import re
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ConsentEvent, Contact


def add_contact(session: Session, phone_e164: str, *, synthetic: bool = False) -> Contact:
    if not re.fullmatch(r"\+[1-9][0-9]{1,14}", phone_e164):
        raise ValueError("Use a phone number in E.164 format.")
    contact = Contact(phone_e164=phone_e164, synthetic=synthetic)
    session.add(contact)
    session.flush()
    return contact


def record_outbound_consent(
    session: Session,
    contact_id: int,
    decision: Literal["granted", "denied", "opt_out"],
    *,
    source: str,
    recorded_at: int,
    expires_at: int | None = None,
) -> ConsentEvent:
    event = ConsentEvent(
        contact_id=contact_id,
        decision=decision,
        source=source,
        recorded_at=recorded_at,
        expires_at=expires_at,
    )
    session.add(event)
    session.flush()
    return event


def consent_history(at: int):
    # Any recorded opt-out wins. At equal timestamps, denial wins over a grant.
    return (
        select(ConsentEvent)
        .where(ConsentEvent.recorded_at <= at)
        .order_by(
            (ConsentEvent.decision == "opt_out").desc(),
            ConsentEvent.recorded_at.desc(),
            (ConsentEvent.decision == "denied").desc(),
            ConsentEvent.id.desc(),
        )
    )


def consent_status(decision: ConsentEvent | None, *, at: int) -> str:
    if decision is None:
        return "Missing"
    if decision.decision == "opt_out":
        return "Opted out"
    if decision.decision == "denied":
        return "Denied or conflicting"
    if decision.expires_at is not None and at >= decision.expires_at:
        return "Expired"
    return "Granted"


def has_outbound_consent(session: Session, contact_id: int, *, at: int) -> bool:
    decision = session.scalar(consent_history(at).where(ConsentEvent.contact_id == contact_id).limit(1))
    return consent_status(decision, at=at) == "Granted"


def is_suppressed(session: Session, contact_id: int, *, at: int) -> bool:
    opt_out = select(ConsentEvent.id).where(
        ConsentEvent.contact_id == contact_id,
        ConsentEvent.recorded_at <= at,
        ConsentEvent.decision == "opt_out",
    )
    return bool(session.scalar(opt_out.exists().select()))
