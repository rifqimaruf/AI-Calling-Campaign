"""Populate an empty local database with a small, labeled dashboard demo."""

from argparse import ArgumentParser
from time import time

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.db.database import ROOT, make_engine, write_transaction
from app.db.models import CallAnalysis, CallAttempt, Campaign, Contact
from app.providers.mock import MockVoiceProvider
from app.db.repositories import add_contact, record_outbound_consent
from app.orchestration.worker import enqueue_contacts, run_once
from campaigns.mortgage_refinancing.extraction import callback_time_hint, summarize_analysis
from campaigns.mortgage_refinancing.routing import decide_route


def seed(engine) -> None:
    now = int(time())
    with write_transaction(engine) as session:
        if session.scalar(select(Campaign.id).limit(1)) or session.scalar(select(Contact.id).limit(1)):
            raise ValueError("Use an empty migrated database for the dashboard demo.")
        primary = Campaign(
            name="Mortgage Refinancing", campaign_type="mortgage_refinancing", provider="mock",
            timezone="Asia/Jakarta", daily_contact_limit=100, daily_attempt_limit=120,
            window_start_minute=0, window_end_minute=1440, paused=False,
        )
        session.add_all([primary, Campaign(
            name="Customer Survey", campaign_type="survey", provider="mock", timezone="Asia/Jakarta",
            daily_contact_limit=40, daily_attempt_limit=50, paused=True,
        )])
        session.flush()
        campaign_id = primary.id
        for index in range(10):
            contact = add_contact(session, f"+120255501{index:02d}", synthetic=True)
            record_outbound_consent(
                session, contact.id, "denied" if index == 9 else "granted",
                source="dashboard demo", recorded_at=now - 7 * 86400,
            )

    enqueue_contacts(engine, campaign_id, at=now - 6 * 86400)
    for days_ago in (6, 4, 4, 2, 0, 0, 0):
        run_once(engine, campaign_id, MockVoiceProvider(), at=now - days_ago * 86400)

    base = {
        "conversation_consent": "granted", "has_active_kpr": "yes", "mortgage_duration_months": 180,
        "primary_concern": "high_interest_rate", "refinancing_interest": "interested",
        "follow_up_consent": "granted", "callback_requested": False, "opt_out_requested": False,
        "callback_preferred_time": "unknown",
    }
    variants = [
        {},
        {"conversation_consent": "deferred", "follow_up_consent": "unknown",
         "callback_requested": True, "callback_preferred_time": "14:30"},
        {"opt_out_requested": True},
        {"opt_out_requested": "unclear"},
    ]
    sample_opt_out_file = ROOT / "samples" / "voice_recordings" / "example1.txt"
    sample_opt_out_transcript = (
        sample_opt_out_file.read_text(encoding="utf-8").strip()
        if sample_opt_out_file.is_file()
        else None
    )
    sample_lead_transcript = (
        "agent: Halo, selamat siang. Saya Ardi, asisten AI simulasi KPR. Apakah boleh minta waktunya sebentar?\n"
        "user: Iya boleh, ada apa ya?\n"
        "agent: Saat ini apakah Anda memiliki KPR yang masih berjalan?\n"
        "user: Iya masih jalan, sudah sekitar 15 tahun dan bunganya sekarang terasa tinggi.\n"
        "agent: Apakah Anda tertarik mencari tahu opsi takeover KPR agar cicilan lebih ringan?\n"
        "user: Tertarik sih, boleh dijelaskan lebih lanjut.\n"
        "agent: Baik, apakah Anda setuju jika konsultan KPR kami menghubungi Anda untuk detail penawarannya?\n"
        "user: Boleh, silakan hubungi saya."
    )
    media_by_index = {
        0: (sample_lead_transcript, "/media/samples/audio2.wav"),
        2: (sample_opt_out_transcript, "/media/samples/audio1.wav"),
    }
    with write_transaction(engine) as session:
        attempts = session.scalars(select(CallAttempt).where(
            CallAttempt.campaign_id == campaign_id, CallAttempt.state == "finished",
        ).order_by(CallAttempt.id.desc()).limit(len(variants))).all()
        for index, (attempt, variant) in enumerate(zip(attempts, variants, strict=True)):
            analysis = {"custom_analysis_data": {**base, **variant}}
            report = summarize_analysis(analysis)
            route = decide_route(report["extraction"], outbound_consent=True)
            if route == "suppressed":
                record_outbound_consent(
                    session, attempt.contact_id, "opt_out", source="dashboard demo", recorded_at=now,
                )
            transcript, recording_url = media_by_index.get(index, (None, None))
            session.add(CallAnalysis(
                attempt_id=attempt.id, route=route, report=report, received_at=now,
                callback_time_hint=callback_time_hint(analysis) if route == "callback_review" else None,
                transcript=transcript, recording_url=recording_url,
            ))


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.parse_args()
    engine = make_engine()
    try:
        seed(engine)
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
    except SQLAlchemyError:
        parser.exit(1, "Cannot seed the database. Apply the latest migrations first.\n")
    finally:
        engine.dispose()
    print("Dashboard demo seeded with synthetic contacts and mock records.")


if __name__ == "__main__":
    main()
