from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from app.models import CallAnalysis, CallAttempt
from app.repositories import has_outbound_consent, is_suppressed, record_outbound_consent
from campaigns.mortgage_refinancing.extraction import callback_time_hint, summarize_analysis
from campaigns.mortgage_refinancing.routing import decide_route


def record_mortgage_analysis(
    session: Session, attempt: CallAttempt, raw_analysis: object, *,
    completed: bool, source: str, at: int,
) -> None:
    summary = summarize_analysis(raw_analysis)
    fields = summary["extraction"]
    if fields.get("mortgage_duration_months") == -1:
        fields["mortgage_duration_months"] = None
    analysis = session.get(CallAnalysis, attempt.id)
    opt_out = fields.get("opt_out_requested") is True
    suppressed = is_suppressed(session, attempt.contact_id, at=at)
    if opt_out and not suppressed:
        record_outbound_consent(
            session, attempt.contact_id, "opt_out", source=source, recorded_at=at,
        )
        session.execute(update(CallAttempt).where(
            CallAttempt.contact_id == attempt.contact_id,
            or_(CallAttempt.state == "queued", and_(
                CallAttempt.state == "submitting", CallAttempt.send_started_at.is_(None),
            )),
        ).values(state="cancelled", dispatch_day=None, dispatch_id=None, reserved_at=None, dispatch_agent=None))
        session.execute(update(CallAnalysis).where(
            CallAnalysis.attempt_id.in_(select(CallAttempt.id).where(
                CallAttempt.contact_id == attempt.contact_id
            )),
        ).values(route="suppressed"))
    if analysis is not None:
        if opt_out and analysis.report["extraction"].get("opt_out_requested") is not True:
            analysis.route = "suppressed"
            analysis.report = summary
            analysis.callback_time_hint = None
        return

    if opt_out or suppressed:
        route = "suppressed"
    elif not completed:
        route = "review"
    else:
        route = decide_route(fields, outbound_consent=has_outbound_consent(
            session, attempt.contact_id, at=at
        ))
    session.add(CallAnalysis(
        attempt_id=attempt.id, route=route, report=summary, received_at=at,
        callback_time_hint=callback_time_hint(raw_analysis) if route == "callback_review" else None,
    ))
