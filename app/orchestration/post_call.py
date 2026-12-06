import re
from urllib.parse import urlsplit

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from app.db.models import CallAnalysis, CallAttempt
from app.db.repositories import has_outbound_consent, is_suppressed, record_outbound_consent
from campaigns.mortgage_refinancing.extraction import callback_time_hint, summarize_analysis
from campaigns.mortgage_refinancing.routing import decide_route


MAX_TRANSCRIPT_CHARS = 50_000
MAX_RECORDING_URL_CHARS = 512
LOCAL_SAMPLE_URL = re.compile(r"^/media/samples/[A-Za-z0-9._-]+$")


def clean_transcript(raw: object) -> str | None:
    if isinstance(raw, str):
        text = raw.strip()
        return text[:MAX_TRANSCRIPT_CHARS] if text else None
    if isinstance(raw, list):
        lines = []
        for turn in raw:
            if not isinstance(turn, dict):
                continue
            role = turn.get("role")
            content = turn.get("content")
            if isinstance(role, str) and isinstance(content, str) and content.strip():
                label = "Agent" if role.strip().lower() == "agent" else "User"
                lines.append(f"{label}: {content.strip()}")
        joined = "\n".join(lines).strip()
        return joined[:MAX_TRANSCRIPT_CHARS] if joined else None
    return None


def clean_recording_url(raw: object) -> str | None:
    if not isinstance(raw, str):
        return None
    url = raw.strip()
    if not url or len(url) > MAX_RECORDING_URL_CHARS or any(ch.isspace() or ord(ch) < 32 for ch in url):
        return None
    if LOCAL_SAMPLE_URL.fullmatch(url) and ".." not in url:
        return url
    parsed = urlsplit(url)
    if parsed.scheme == "https" and parsed.netloc and not parsed.username and not parsed.password:
        return url
    return None


def attach_call_media(
    analysis: CallAnalysis, *, transcript: object = None, recording_url: object = None,
) -> None:
    if analysis.transcript is None:
        cleaned = clean_transcript(transcript)
        if cleaned is not None:
            analysis.transcript = cleaned
    if analysis.recording_url is None:
        cleaned_url = clean_recording_url(recording_url)
        if cleaned_url is not None:
            analysis.recording_url = cleaned_url


def record_mortgage_analysis(
    session: Session, attempt: CallAttempt, raw_analysis: object, *,
    completed: bool, source: str, at: int,
    transcript: object = None, recording_url: object = None,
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
        attach_call_media(analysis, transcript=transcript, recording_url=recording_url)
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
        transcript=clean_transcript(transcript),
        recording_url=clean_recording_url(recording_url),
    ))
