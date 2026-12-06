from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.db.database import write_transaction
from app.db.models import CallAnalysis, CallAttempt, Campaign, Contact
from app.orchestration.post_call import attach_call_media, record_mortgage_analysis
from app.providers.retell_outbound import IDENTIFIER, matches_outbound_call
from app.providers.retell_telemetry import record_telemetry


TERMINAL = ("ended", "error", "not_connected")


def bind_retell_call(session: Session, attempt: CallAttempt, call_id: str) -> bool:
    if attempt.provider_call_id is not None:
        return attempt.provider_call_id == call_id
    other = session.scalar(select(CallAttempt.id).where(
        CallAttempt.provider == "retell", CallAttempt.provider_call_id == call_id,
    ))
    if other is not None:
        return False
    attempt.provider_call_id = call_id
    return True


def apply_retell_update(session: Session, attempt: CallAttempt, event: str, call: dict, *, at: int) -> None:
    status = call.get("call_status")
    previous = attempt.provider_status
    conflicting_terminal = previous in TERMINAL and status in TERMINAL and previous != status
    if not conflicting_terminal and not (event == "call_started" and previous == "not_connected"):
        telemetry_event = "call_started" if event == "reconciled" and status == "ongoing" else event
        record_telemetry(attempt, telemetry_event, call, at)
    if attempt.state not in ("finished", "failed"):
        if status == "ended":
            attempt.state = "finished"
        elif status in ("error", "not_connected"):
            attempt.state = "failed"
        elif event in ("call_started", "create_response", "reconciled") and status in ("registered", "ongoing"):
            attempt.state = "accepted"
    raw_transcript = call.get("transcript") if isinstance(call.get("transcript"), str) and call.get("transcript").strip() else call.get("transcript_object")
    raw_recording = call.get("recording_url")
    if event not in ("call_analyzed", "reconciled") or not isinstance(call.get("call_analysis"), dict):
        if event == "call_ended":
            existing = session.get(CallAnalysis, attempt.id)
            if existing is not None:
                attach_call_media(existing, transcript=raw_transcript, recording_url=raw_recording)
        return
    if session.get(Campaign, attempt.campaign_id).campaign_type == "mortgage_refinancing":
        record_mortgage_analysis(
            session, attempt, call.get("call_analysis"),
            completed=attempt.state == "finished" and status == "ended", source="retell_analysis", at=at,
            transcript=raw_transcript, recording_url=raw_recording,
        )


def process_retell_event(engine: Engine, event: str, call: dict, *, at: int) -> bool:
    call_id = call.get("call_id")
    if not isinstance(call_id, str) or not IDENTIFIER.fullmatch(call_id):
        return False
    with write_transaction(engine) as session:
        attempt = session.scalar(select(CallAttempt).where(
            CallAttempt.provider == "retell", CallAttempt.provider_call_id == call_id,
            CallAttempt.state.in_(("submitting", "ambiguous", "accepted", "finished", "failed")),
        ))
        campaign = None
        if attempt is None:
            metadata = call.get("metadata")
            dispatch_id = metadata.get("dispatch_id") if isinstance(metadata, dict) else None
            if not isinstance(dispatch_id, str):
                return False
            attempt = session.scalar(select(CallAttempt).where(
                CallAttempt.provider == "retell", CallAttempt.dispatch_id == dispatch_id,
                CallAttempt.send_started_at.is_not(None),
                CallAttempt.state.in_(("submitting", "ambiguous", "accepted")),
            ))
            if (
                attempt is None or metadata.get("attempt_id") != str(attempt.id)
                or not matches_outbound_call(call, attempt.dispatch_agent)
                or call.get("to_number") != session.get(Contact, attempt.contact_id).phone_e164
                or not bind_retell_call(session, attempt, call_id)
            ):
                return False
        if attempt.dispatch_agent is None:
            campaign = session.get(Campaign, attempt.campaign_id)
            if campaign.provider != "retell":
                return False
        agent = attempt.dispatch_agent if campaign is None else campaign.agent_reference
        if not agent or agent != call.get("agent_id"):
            return False
        if attempt.dispatch_id is not None and not matches_outbound_call(call, agent):
            return False
        apply_retell_update(session, attempt, event, call, at=at)
        return True
