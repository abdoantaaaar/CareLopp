from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_linked_patient, get_patient_record_for_user, require_doctor, require_patient
from app.db.session import get_db
from app.models import Notification, PatientFollowUpOpportunity, User
from app.schemas.onboarding import OnboardingSessionOut
from app.schemas.patient_longitudinal import (
    DemoClockOut,
    DemoClockUpdateIn,
    FollowUpOpportunityOut,
    FollowUpPostponeIn,
    FollowUpStartOut,
    PatientReportOut,
    TimelineEventOut,
)
from app.services.onboarding_manager import PatientOnboardingConversationManager
from app.services.patient_longitudinal_service import (
    FollowUpAccessError,
    demo_clock_details,
    demo_clock_allowed,
    effective_now,
    get_available_followup,
    list_followups,
    opportunity_out,
    reports_for_patient,
    schedule_followup_test_minutes,
    set_demo_clock,
    skip_followup_test_waiting,
    timeline_for_patient,
)


router = APIRouter(tags=["patient-longitudinal"])


def _manager() -> PatientOnboardingConversationManager:
    return PatientOnboardingConversationManager()


def _not_found(exc: FollowUpAccessError) -> HTTPException:
    message = str(exc)
    return HTTPException(status_code=404 if "not found" in message.lower() else 409, detail=message)


@router.get("/api/v1/patient/followups", response_model=list[FollowUpOpportunityOut])
def patient_followups(user: User = Depends(require_patient), db: Session = Depends(get_db)):
    patient = get_patient_record_for_user(db, user.id)
    items = list_followups(db, patient.id)
    available = [item for item in items if item.available]
    if available and patient.portal_user_id:
        existing_ids = {
            row.related_entity_id
            for row in db.query(Notification.related_entity_id).filter(
                Notification.recipient_user_id == patient.portal_user_id,
                Notification.type == "follow_up",
                Notification.related_entity_id.in_([item.id for item in available]),
            ).all()
        }
        for item in available:
            if item.id not in existing_ids:
                db.add(Notification(
                    recipient_user_id=patient.portal_user_id,
                    type="follow_up",
                    title="معاد متابعتك جه",
                    body=f"يا {patient.full_name.split()[0]}، معاد متابعتك مع CareLoop جه!",
                    related_entity_id=item.id,
                ))
        if len(existing_ids) != len(available):
            db.commit()
    return items


@router.post("/api/v1/patient/followups/{opportunity_id}/start", response_model=FollowUpStartOut)
async def start_followup(
    opportunity_id: UUID,
    user: User = Depends(require_patient),
    db: Session = Depends(get_db),
    manager: PatientOnboardingConversationManager = Depends(_manager),
):
    patient = get_patient_record_for_user(db, user.id)
    try:
        item, prior = get_available_followup(db, patient.id, opportunity_id)
        session: OnboardingSessionOut = await manager.start_or_resume_followup(db, patient, item, prior)
        db.refresh(item)
        return FollowUpStartOut(opportunity=opportunity_out(item, effective_now(db, patient.id)), session=session)
    except FollowUpAccessError as exc:
        raise _not_found(exc) from exc


@router.post("/api/v1/patient/followups/{opportunity_id}/skip", response_model=FollowUpOpportunityOut)
def skip_followup(opportunity_id: UUID, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    patient = get_patient_record_for_user(db, user.id)
    item = db.query(PatientFollowUpOpportunity).filter_by(id=opportunity_id, patient_id=patient.id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Follow-up opportunity not found")
    if item.status in {"completed", "skipped"}:
        raise HTTPException(status_code=409, detail="Follow-up is already closed")
    item.status = "skipped"
    db.commit()
    db.refresh(item)
    return opportunity_out(item, effective_now(db, patient.id))


@router.post("/api/v1/patient/followups/{opportunity_id}/postpone", response_model=FollowUpOpportunityOut)
def postpone_followup(
    opportunity_id: UUID,
    payload: FollowUpPostponeIn,
    user: User = Depends(require_patient),
    db: Session = Depends(get_db),
):
    patient = get_patient_record_for_user(db, user.id)
    item = db.query(PatientFollowUpOpportunity).filter_by(id=opportunity_id, patient_id=patient.id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Follow-up opportunity not found")
    if item.status in {"completed", "skipped", "in_progress"}:
        raise HTTPException(status_code=409, detail="Follow-up cannot be postponed")
    item.postponed_until = effective_now(db, patient.id) + timedelta(days=payload.days)
    item.status = "scheduled"
    db.commit()
    db.refresh(item)
    return opportunity_out(item, effective_now(db, patient.id))


@router.get("/api/v1/patient/reports", response_model=list[PatientReportOut])
def patient_reports(user: User = Depends(require_patient), db: Session = Depends(get_db)):
    patient = get_patient_record_for_user(db, user.id)
    return reports_for_patient(db, patient.id)


@router.get("/api/v1/patient/timeline", response_model=list[TimelineEventOut])
def patient_timeline(user: User = Depends(require_patient), db: Session = Depends(get_db)):
    patient = get_patient_record_for_user(db, user.id)
    return timeline_for_patient(db, patient.id)


@router.get("/api/v1/doctor/patients/{patient_id}/reports", response_model=list[PatientReportOut])
def doctor_patient_reports(patient_id: UUID, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    patient = get_linked_patient(db, user.id, patient_id)
    return reports_for_patient(db, patient.id)


@router.get("/api/v1/doctor/patients/{patient_id}/timeline", response_model=list[TimelineEventOut])
def doctor_patient_timeline(patient_id: UUID, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    patient = get_linked_patient(db, user.id, patient_id)
    return timeline_for_patient(db, patient.id)


@router.get("/api/v1/patient/demo-clock", response_model=DemoClockOut)
def get_demo_clock(user: User = Depends(require_patient), db: Session = Depends(get_db)):
    patient = get_patient_record_for_user(db, user.id)
    if not demo_clock_allowed(db, patient, user):
        raise HTTPException(status_code=404, detail="Demo time is unavailable")
    return DemoClockOut(enabled=True, **demo_clock_details(db, patient.id))


@router.post("/api/v1/patient/demo-clock", response_model=DemoClockOut)
def update_demo_clock(payload: DemoClockUpdateIn, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    patient = get_patient_record_for_user(db, user.id)
    try:
        if payload.after_minutes is not None:
            schedule_followup_test_minutes(db, patient, user, minutes=payload.after_minutes)
        elif payload.skip_waiting:
            skip_followup_test_waiting(db, patient, user)
        else:
            set_demo_clock(db, patient, user, advance_days=payload.advance_days, reset=payload.reset)
    except FollowUpAccessError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return DemoClockOut(enabled=True, **demo_clock_details(db, patient.id))
