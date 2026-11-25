from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import ceil
from threading import RLock
from typing import Callable
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models import (
    DemoClockState,
    PatientFollowUpOpportunity,
    PatientRecord,
    PatientOnboardingSession,
    PatientReportedVisitReport,
    User,
    Visit,
)
from app.schemas.patient_longitudinal import FollowUpOpportunityOut, PatientReportOut, TimelineEventOut
from app.schemas.patient_story import PatientStory


class FollowUpAccessError(RuntimeError):
    pass


Clock = Callable[[], datetime]


@dataclass(frozen=True)
class MinuteDemoClock:
    """Process-local test clock used only by isolated synthetic staging.

    It deliberately stores no clinical timestamp and does not change the OS or
    database clock. The development server runs a single process, so this is
    sufficient for navigation-safe manual testing without adding a migration.
    """

    opportunity_id: UUID
    target_due_at: datetime
    anchor_real: datetime
    anchor_effective: datetime
    requested_minutes: int


_minute_demo_clocks: dict[UUID, MinuteDemoClock] = {}
_minute_demo_clocks_lock = RLock()


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _read_now(now_provider: Clock | None = None) -> datetime:
    return _utc((now_provider or _now)())


def _minute_clock(patient_id: UUID) -> MinuteDemoClock | None:
    with _minute_demo_clocks_lock:
        return _minute_demo_clocks.get(patient_id)


def clear_minute_demo_clock(patient_id: UUID) -> None:
    with _minute_demo_clocks_lock:
        _minute_demo_clocks.pop(patient_id, None)


def demo_clock_allowed(db: Session, patient: PatientRecord, user: User, settings: Settings | None = None) -> bool:
    config = settings or get_settings()
    environment = config.careloop_environment.strip().lower()
    if environment in {"test", "synthetic-staging"}:
        if not config.synthetic_staging_database:
            return False
        if not user.email.lower().endswith("@example.com"):
            return False
        return bool(db.query(Visit).filter_by(patient_id=patient.id, is_synthetic=True).first())
    elif environment == "development":
        if not config.development_followup_test_mode:
            return False
        if not config.development_followup_test_all_accounts:
            if not config.development_followup_test_patient_id:
                return False
            try:
                designated_patient_id = UUID(config.development_followup_test_patient_id)
            except (TypeError, ValueError):
                return False
            if designated_patient_id != patient.id:
                return False
            if not user.email.lower().endswith("@example.com"):
                return False
            return bool(db.query(Visit).filter_by(patient_id=patient.id, is_synthetic=True).first())
        # Explicit local-development opt-in. Never enabled by production settings.
        return True
    else:
        return False


def effective_now(db: Session, patient_id: UUID, *, now_provider: Clock | None = None) -> datetime:
    real_now = _read_now(now_provider)
    minute_clock = _minute_clock(patient_id)
    if minute_clock is not None:
        return minute_clock.anchor_effective + (real_now - minute_clock.anchor_real)
    state = db.query(DemoClockState).filter_by(patient_id=patient_id).first()
    return real_now + timedelta(days=state.offset_days if state else 0)


def set_demo_clock(db: Session, patient: PatientRecord, user: User, *, advance_days: int | None, reset: bool) -> DemoClockState:
    if not demo_clock_allowed(db, patient, user):
        raise FollowUpAccessError("Demo time is restricted to isolated synthetic staging accounts")
    state = db.query(DemoClockState).filter_by(patient_id=patient.id).first()
    if state is None:
        state = DemoClockState(patient_id=patient.id, offset_days=0)
    clear_minute_demo_clock(patient.id)
    state.offset_days = 0 if reset else state.offset_days + int(advance_days or 0)
    db.add(state)
    db.commit()
    db.refresh(state)
    return state


def _next_scheduled_followup(db: Session, patient_id: UUID) -> PatientFollowUpOpportunity:
    candidates = db.query(PatientFollowUpOpportunity).filter_by(
        patient_id=patient_id,
        status="scheduled",
    ).all()
    if not candidates:
        raise FollowUpAccessError("No scheduled follow-up is available for test mode")
    return min(candidates, key=lambda item: _utc(item.postponed_until or item.due_at))


def schedule_followup_test_minutes(
    db: Session,
    patient: PatientRecord,
    user: User,
    *,
    minutes: int,
    now_provider: Clock | None = None,
) -> MinuteDemoClock:
    if not demo_clock_allowed(db, patient, user):
        raise FollowUpAccessError("Demo time is restricted to isolated synthetic staging accounts")
    if minutes not in {1, 2, 3}:
        raise FollowUpAccessError("Follow-up test minutes must be 1, 2, or 3")
    target = _next_scheduled_followup(db, patient.id)
    target_due_at = _utc(target.postponed_until or target.due_at)
    real_now = _read_now(now_provider)
    state = MinuteDemoClock(
        opportunity_id=target.id,
        target_due_at=target_due_at,
        anchor_real=real_now,
        anchor_effective=target_due_at - timedelta(minutes=minutes),
        requested_minutes=minutes,
    )
    with _minute_demo_clocks_lock:
        _minute_demo_clocks[patient.id] = state
    return state


def skip_followup_test_waiting(
    db: Session,
    patient: PatientRecord,
    user: User,
    *,
    now_provider: Clock | None = None,
) -> MinuteDemoClock:
    if not demo_clock_allowed(db, patient, user):
        raise FollowUpAccessError("Demo time is restricted to isolated synthetic staging accounts")
    target = _next_scheduled_followup(db, patient.id)
    target_due_at = _utc(target.postponed_until or target.due_at)
    real_now = _read_now(now_provider)
    state = MinuteDemoClock(
        opportunity_id=target.id,
        target_due_at=target_due_at,
        anchor_real=real_now,
        anchor_effective=target_due_at,
        requested_minutes=0,
    )
    with _minute_demo_clocks_lock:
        _minute_demo_clocks[patient.id] = state
    return state


def demo_clock_details(
    db: Session,
    patient_id: UUID,
    *,
    now_provider: Clock | None = None,
) -> dict:
    real_now = _read_now(now_provider)
    minute_clock = _minute_clock(patient_id)
    state = db.query(DemoClockState).filter_by(patient_id=patient_id).first()
    offset_days = state.offset_days if state else 0
    effective = effective_now(db, patient_id, now_provider=now_provider)
    mode = "minutes" if minute_clock is not None else ("days" if offset_days else "real")
    next_item: PatientFollowUpOpportunity | None = None
    if minute_clock is not None:
        next_item = db.get(PatientFollowUpOpportunity, minute_clock.opportunity_id)
        if next_item is None or next_item.status in {"completed", "skipped"}:
            clear_minute_demo_clock(patient_id)
            minute_clock = None
            mode = "days" if offset_days else "real"
            effective = real_now + timedelta(days=offset_days)
    if next_item is None:
        candidates = db.query(PatientFollowUpOpportunity).filter_by(
            patient_id=patient_id,
            status="scheduled",
        ).all()
        if candidates:
            next_item = min(candidates, key=lambda item: _utc(item.postponed_until or item.due_at))
    next_due_at = _utc(next_item.postponed_until or next_item.due_at) if next_item else None
    countdown_seconds = max(0, ceil((next_due_at - _utc(effective)).total_seconds())) if next_due_at else None
    return {
        "simulated": mode != "real",
        "mode": mode,
        "offset_days": offset_days,
        "test_minutes": minute_clock.requested_minutes if minute_clock is not None else None,
        "countdown_seconds": countdown_seconds,
        "next_follow_up_id": next_item.id if next_item else None,
        "next_follow_up_at": next_due_at,
        "real_now": real_now,
        "effective_now": effective,
    }


def opportunity_out(item: PatientFollowUpOpportunity, now: datetime) -> FollowUpOpportunityOut:
    effective_due = item.postponed_until or item.due_at
    status = item.status
    available = status == "scheduled" and _utc(effective_due) <= _utc(now)
    if available:
        status = "available"
    return FollowUpOpportunityOut(
        id=item.id,
        visit_id=item.visit_id,
        source_report_id=item.source_report_id,
        interval_days=item.interval_days,
        due_at=item.due_at,
        effective_due_at=effective_due,
        status=status,
        available=available or status == "in_progress",
        active_session_id=item.active_session_id,
        completed_report_id=item.completed_report_id,
    )


def list_followups(
    db: Session,
    patient_id: UUID,
    *,
    now_provider: Clock | None = None,
) -> list[FollowUpOpportunityOut]:
    now = effective_now(db, patient_id, now_provider=now_provider)
    items = db.query(PatientFollowUpOpportunity).filter_by(patient_id=patient_id).order_by(
        PatientFollowUpOpportunity.due_at.asc()
    ).all()
    return [opportunity_out(item, now) for item in items]


def get_available_followup(db: Session, patient_id: UUID, opportunity_id: UUID) -> tuple[PatientFollowUpOpportunity, PatientReportedVisitReport]:
    item = db.query(PatientFollowUpOpportunity).filter_by(id=opportunity_id, patient_id=patient_id).first()
    if not item:
        raise FollowUpAccessError("Follow-up opportunity not found")
    state = opportunity_out(item, effective_now(db, patient_id))
    if not state.available or item.status in {"completed", "skipped"}:
        raise FollowUpAccessError("Follow-up is not currently available")
    prior = (
        db.query(PatientReportedVisitReport)
        .join(PatientOnboardingSession, PatientOnboardingSession.id == PatientReportedVisitReport.session_id)
        .filter(
            PatientReportedVisitReport.patient_id == patient_id,
            PatientReportedVisitReport.visit_id == item.visit_id,
            PatientOnboardingSession.status == "completed",
        )
        .order_by(PatientReportedVisitReport.confirmed_at.desc(), PatientReportedVisitReport.sequence_number.desc())
        .first()
    )
    if not prior or prior.patient_id != patient_id:
        raise FollowUpAccessError("Source report not found")
    return item, prior


def reports_for_patient(db: Session, patient_id: UUID) -> list[PatientReportOut]:
    reports = db.query(PatientReportedVisitReport).filter_by(patient_id=patient_id).order_by(
        PatientReportedVisitReport.confirmed_at.asc(), PatientReportedVisitReport.id.asc()
    ).all()
    return [PatientReportOut(
        report_id=item.id,
        visit_id=item.visit_id,
        report_type=item.report_type,
        sequence_number=item.sequence_number,
        parent_report_id=item.parent_report_id,
        confirmed_at=item.confirmed_at,
        story=PatientStory.model_validate(item.report_json),
    ) for item in reports]


def timeline_for_patient(db: Session, patient_id: UUID) -> list[TimelineEventOut]:
    output: list[TimelineEventOut] = []
    for report in reports_for_patient(db, patient_id):
        story = report.story
        summary: list[str] = []
        for fact in (story.symptoms, story.symptom_progress, story.new_symptoms, story.test_completion):
            if fact.status == "reported":
                summary.extend(fact.values)
        output.append(TimelineEventOut(
            event_id=report.report_id,
            visit_id=report.visit_id,
            event_type="initial_report" if report.report_type == "initial" else "followup_report",
            occurred_at=report.confirmed_at,
            title="التقرير الأول للمريض" if report.report_type == "initial" else "متابعة بصوت المريض",
            summary=summary[:6],
            report=report,
        ))
    return output
