from sqlalchemy import select, update
from sqlalchemy.engine import Engine

from app.core.database import write_transaction
from app.models import CallAnalysis, CallAttempt, Campaign
from app.providers.retell_telemetry import record_telemetry
from app.repositories import has_outbound_consent, is_suppressed, record_outbound_consent
from campaigns.mortgage_refinancing.extraction import callback_time_hint, summarize_analysis
from campaigns.mortgage_refinancing.routing import decide_route


def process_retell_event(engine: Engine, event: str, call: dict, *, at: int) -> None:
    with write_transaction(engine) as session:
        attempt = session.scalar(select(CallAttempt).where(
            CallAttempt.provider == "retell", CallAttempt.provider_call_id == call["call_id"],
            CallAttempt.state.in_(("submitting", "ambiguous", "accepted", "finished", "failed")),
        ))
        if attempt is None:
            return
        campaign = session.get(Campaign, attempt.campaign_id)
        if campaign.provider != "retell" or not campaign.agent_reference:
            return
        if campaign.agent_reference != call.get("agent_id"):
            return
        record_telemetry(attempt, event, call, at)
        if event == "call_started":
            if attempt.state in ("submitting", "ambiguous"):
                attempt.state = "accepted"
            return

        status = call.get("call_status")
        if status == "ended":
            attempt.state = "finished"
        elif status in ("error", "not_connected") and attempt.state != "finished":
            attempt.state = "failed"
        if event != "call_analyzed" or campaign.campaign_type != "mortgage_refinancing":
            return

        summary = summarize_analysis(call.get("call_analysis"))
        fields = summary["extraction"]
        analysis = session.get(CallAnalysis, attempt.id)
        opt_out = fields.get("opt_out_requested") is True
        suppressed = is_suppressed(session, attempt.contact_id, at=at)
        if opt_out and not suppressed:
            record_outbound_consent(
                session, attempt.contact_id, "opt_out", source="retell_analysis", recorded_at=at,
            )
            session.execute(update(CallAttempt).where(
                CallAttempt.contact_id == attempt.contact_id, CallAttempt.state == "queued",
            ).values(state="cancelled"))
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
        elif status != "ended":
            route = "review"
        else:
            route = decide_route(fields, outbound_consent=has_outbound_consent(
                session, attempt.contact_id, at=at
            ))
        session.add(CallAnalysis(
            attempt_id=attempt.id, route=route, report=summary, received_at=at,
            callback_time_hint=callback_time_hint(call.get("call_analysis")) if route == "callback_review" else None,
        ))
