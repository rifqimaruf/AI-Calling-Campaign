from collections import Counter, defaultdict
import csv
from datetime import datetime, timedelta, timezone
import io
from statistics import mean
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import CallAnalysis, CallAttempt, Campaign, Contact
from app.db.repositories import consent_history, consent_status
from app.orchestration.post_call import clean_recording_url


def display_label(value: str | None) -> str:
    return value.replace("_", " ").capitalize() if value else "Not recorded"


def parse_transcript(text: str | None) -> list[dict[str, str]]:
    if not text:
        return []
    turns = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        lower = line.lower()
        if lower.startswith("agent:"):
            turns.append({"speaker": "agent", "label": "Agent Ardi", "text": line[6:].strip()})
        elif lower.startswith("user:") or lower.startswith("customer:"):
            content = line.split(":", 1)[1].strip()
            turns.append({"speaker": "user", "label": "Customer", "text": content})
        else:
            turns.append({"speaker": "note", "label": "Note", "text": line})
    return turns


def contact_label(contact_id: int) -> str:
    return f"C-{contact_id:04d}"


def stamp(seconds: int | None) -> str:
    if seconds is None:
        return "Not recorded"
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%d %b %Y · %H:%M UTC")


def clock(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def recorded_average(values):
    recorded = [value for value in values if value is not None]
    return (mean(recorded) if recorded else None), len(recorded)


def load_report(session: Session, *, at: int) -> dict:
    campaigns = {item.id: item for item in session.scalars(select(Campaign).order_by(Campaign.id))}
    contacts = {
        item.id: {"id": item.id, "label": contact_label(item.id), "synthetic": item.synthetic,
                  "consent": "Missing", "latest": None, "interaction": None, "callback": False}
        for item in session.execute(select(Contact.id, Contact.synthetic).order_by(Contact.id))
    }
    current_decisions = {}
    for decision in session.scalars(consent_history(at)):
        current_decisions.setdefault(decision.contact_id, decision)
    for contact_id, contact in contacts.items():
        contact["consent"] = consent_status(current_decisions.get(contact_id), at=at)
        contact["eligible"] = contact["consent"] == "Granted"
        contact["suppressed"] = contact["consent"] == "Opted out"

    calls = []
    interactions = {}
    by_campaign = defaultdict(list)
    reviews = defaultdict(list)
    for attempt, analysis in session.execute(
        select(CallAttempt, CallAnalysis)
        .outerjoin(CallAnalysis, CallAnalysis.attempt_id == CallAttempt.id)
        .order_by(CallAttempt.created_at.desc(), CallAttempt.id.desc())
    ):
        contact = contacts[attempt.contact_id]
        summary = analysis.report if analysis else {}
        fields = summary.get("extraction", {})
        route = "suppressed" if contact["suppressed"] else analysis.route if analysis else None
        conflict = (
            route == "callback_review" and not contact["eligible"]
            or route == "lead_review" and contact["consent"] == "Denied or conflicting"
            or route in {"review", "none"} and (
                fields.get("conversation_consent") == "denied"
                and (fields.get("follow_up_consent") == "granted" or fields.get("callback_requested") is True)
            )
        )
        call = {
            "id": attempt.id, "campaign": campaigns[attempt.campaign_id].name,
            "contact": contact["label"], "contact_id": attempt.contact_id,
            "mode": "Simulation" if attempt.provider == "mock" else "Live record",
            "simulated": attempt.provider == "mock", "state": attempt.state,
            "provider": attempt.provider, "provider_status": attempt.provider_status,
            "dispatched": (
                attempt.dispatch_day is not None
                and (attempt.dispatch_id is None or attempt.send_started_at is not None)
            ) or (
                attempt.provider != "mock" and (
                    attempt.provider_status is not None or attempt.provider_call_id is not None
                )
            ),
            "connected": attempt.connected_at is not None, "duration": attempt.duration_ms,
            "latency": attempt.latency_ms, "cost": attempt.provider_cost,
            "day": attempt.dispatch_day, "number": attempt.attempt_number,
            "timestamp": stamp(attempt.created_at), "route": "consent_conflict" if conflict else route,
            "report": summary, "hint": analysis.callback_time_hint if analysis else None,
            "consent": contact["consent"],
            "transcript": analysis.transcript if analysis else None,
            "transcript_turns": parse_transcript(analysis.transcript) if analysis else [],
            "recording_url": clean_recording_url(analysis.recording_url) if analysis else None,
        }
        if contact["latest"] is None:
            contact["latest"] = call
        if analysis is not None or attempt.connected_at is not None:
            activity_at = analysis.received_at if analysis is not None else attempt.connected_at
            interactions[attempt.contact_id] = max(interactions.get(attempt.contact_id, 0), activity_at)
        calls.append(call)
        by_campaign[attempt.campaign_id].append(call)
        if conflict:
            reviews["conflicts"].append(call)
        elif route == "callback_review":
            reviews["callbacks"].append(call)
            contact["callback"] = True
        elif route == "lead_review":
            reviews["leads"].append(call)
        elif route == "review" or (
            route == "none" and (summary.get("missing_fields") or summary.get("invalid_fields"))
        ) or (attempt.state == "ambiguous" and not contact["suppressed"]):
            reviews["incomplete"].append(call)

    for contact_id, activity_at in interactions.items():
        contacts[contact_id]["interaction"] = stamp(activity_at)

    campaign_rows = []
    trend = [0] * 7
    unique_today = set()
    for campaign in campaigns.values():
        rows = by_campaign[campaign.id]
        try:
            today = datetime.fromtimestamp(at, timezone.utc).astimezone(ZoneInfo(campaign.timezone)).date()
        except ZoneInfoNotFoundError:
            today = None
        days = Counter(row["day"] for row in rows)
        if today is not None:
            for index in range(7):
                trend[index] += days[(today - timedelta(days=6 - index)).isoformat()]
        today_rows = [row for row in rows if today is not None and row["day"] == today.isoformat()]
        unique_today.update(row["contact_id"] for row in today_rows if row["dispatched"])
        outcomes = Counter(row["state"] for row in rows)
        campaign_rows.append({
            "campaign": campaign, "day": today, "status": "Paused" if campaign.paused else "Active",
            "contacts": len({row["contact_id"] for row in today_rows}) if today is not None else None,
            "attempts": len(today_rows) if today is not None else None,
            "window": f"{clock(campaign.window_start_minute)}–{clock(campaign.window_end_minute)}",
            "pending": sum(outcomes[state] for state in ("queued", "submitting", "accepted", "ambiguous")),
            "completed": outcomes["finished"], "outcomes": outcomes,
        })

    provider = [row for row in calls if not row["simulated"]]
    completed = [row for row in provider if row["state"] == "finished"]
    scored = [row["report"].get("call_successful") for row in completed]
    scored = [value for value in scored if type(value) is bool]
    cost = [row["cost"] for row in provider if row["cost"] is not None]
    duration, duration_count = recorded_average(row["duration"] for row in completed)
    latency, latency_count = recorded_average(row["latency"] for row in completed)
    metrics = {
        "active": sum(row["status"] == "Active" for row in campaign_rows),
        "contacts": sum((row["contacts"] or 0) for row in campaign_rows),
        "unique_today": len(unique_today),
        "quota": sum(row["campaign"].daily_contact_limit for row in campaign_rows if row["day"] is not None),
        "attempts": sum(row["dispatched"] for row in calls),
        "connected": sum(row["connected"] for row in provider), "completed": len(completed),
        "simulated": sum(row["simulated"] and row["state"] == "finished" for row in calls),
        "leads": len({row["contact_id"] for row in reviews["leads"]}),
        "callbacks": len(reviews["callbacks"]), "follow_up": len(reviews["leads"]),
        "opt_outs": sum(
            row["report"].get("extraction", {}).get("opt_out_requested") is True for row in calls
        ),
        "successes": sum(scored), "scored": len(scored),
        "duration": duration, "duration_count": duration_count,
        "latency": latency, "latency_count": latency_count,
        "cost": sum(cost) if cost else None, "cost_count": len(cost),
    }
    return {
        "metrics": metrics, "campaigns": campaign_rows, "contacts": list(contacts.values()),
        "calls": calls, "reviews": reviews, "trend": trend,
        "distribution": Counter(row["state"] for row in calls),
    }


def _safe_csv_cell(value: object) -> str:
    if value is None:
        return ""
    text = str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def build_reviews_csv(report: dict, *, queue: str = "all") -> str:
    buckets = {
        "leads": [("lead_review", report["reviews"].get("leads", []))],
        "callbacks": [("callback_review", report["reviews"].get("callbacks", []))],
        "all": [
            ("lead_review", report["reviews"].get("leads", [])),
            ("callback_review", report["reviews"].get("callbacks", [])),
        ],
    }.get(queue, [
        ("lead_review", report["reviews"].get("leads", [])),
        ("callback_review", report["reviews"].get("callbacks", [])),
    ])
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        "call_id", "contact_alias", "campaign", "mode", "queue", "current_consent",
        "has_active_kpr", "mortgage_duration_months", "primary_concern",
        "refinancing_interest", "follow_up_consent", "callback_requested",
        "callback_time_hint", "recorded_at",
    ])
    for queue_name, items in buckets:
        for row in items:
            fields = row["report"].get("extraction", {})
            writer.writerow([_safe_csv_cell(value) for value in (
                row["id"], row["contact"], row["campaign"], row["mode"], queue_name, row["consent"],
                fields.get("has_active_kpr"), fields.get("mortgage_duration_months"),
                fields.get("primary_concern"), fields.get("refinancing_interest"),
                fields.get("follow_up_consent"), fields.get("callback_requested"),
                row["hint"] if queue_name == "callback_review" else "", row["timestamp"],
            )])
    return buffer.getvalue()
