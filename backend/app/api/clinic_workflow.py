from datetime import datetime, time, timedelta, timezone
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_staff_clinic_id
from app.db.session import get_db
from app.models import (
    ClinicStaffMembership,
    DoctorPatientLink,
    DoctorProfile,
    FollowUpSchedule,
    PatientRecord,
    Prescription,
    PrescriptionImage,
    User,
    UserRole,
    Visit,
    VisitStatus,
)
from app.schemas.api import (
    FollowUpCheckInIn,
    FollowUpScheduleIn,
    FollowUpSchedulePatch,
    VisitIntakeIn,
    VisitIntakePatch,
)

router = APIRouter(prefix="/api/v1/workflow", tags=["clinic workflow"])
CAIRO = ZoneInfo("Africa/Cairo")
INTAKE_ROLES = {UserRole.DOCTOR, UserRole.RECEPTIONIST}


def _require_staff(user: User) -> None:
    if user.role not in INTAKE_ROLES:
        raise HTTPException(status_code=403, detail="Clinic staff access required")


def _normalize_datetime(value: datetime) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=CAIRO)
    return value.astimezone(timezone.utc)


def _stored_utc(value: datetime) -> datetime:
    """SQLite drops timezone offsets; PostgreSQL preserves them."""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _doctor_in_clinic(db: Session, clinic_id: UUID, doctor_id: UUID) -> tuple[User, str | None]:
    row = (
        db.query(User, DoctorProfile.specialty)
        .join(ClinicStaffMembership, ClinicStaffMembership.user_id == User.id)
        .outerjoin(DoctorProfile, DoctorProfile.user_id == User.id)
        .filter(
            User.id == doctor_id,
            User.role == UserRole.DOCTOR,
            User.is_active.is_(True),
            ClinicStaffMembership.clinic_id == clinic_id,
            ClinicStaffMembership.is_active.is_(True),
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=400, detail="Selected doctor is not available in this clinic")
    return row[0], row[1]


def _age(record: PatientRecord) -> int | None:
    if not record.date_of_birth:
        return None
    today = datetime.now(CAIRO).date()
    dob = record.date_of_birth.date()
    return max(0, today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day)))


def _prescription_payloads(db: Session, visit_id: UUID) -> list[dict]:
    items = db.query(Prescription).filter(Prescription.visit_id == visit_id).order_by(Prescription.created_at.desc()).all()
    images = db.query(PrescriptionImage).filter(PrescriptionImage.prescription_id.in_([item.id for item in items])).all() if items else []
    sides = {(item.prescription_id, item.side) for item in images}
    return [
        {
            "id": str(item.id),
            "patientId": str(item.patient_id),
            "doctorId": str(item.doctor_id) if item.doctor_id else None,
            "createdAt": item.created_at.isoformat(),
            "ocrStatus": item.ocr_status,
            "hasFront": (item.id, "front") in sides,
            "hasBack": (item.id, "back") in sides,
        }
        for item in items
    ]


def _follow_up_payload(db: Session, item: FollowUpSchedule) -> dict:
    patient = db.get(PatientRecord, item.patient_id)
    doctor = db.get(User, item.doctor_id)
    return {
        "id": str(item.id),
        "visit_id": str(item.visit_id),
        "patient_id": str(item.patient_id),
        "patient_name": patient.full_name if patient else "",
        "doctor_id": str(item.doctor_id),
        "doctor_name": doctor.display_name if doctor else "",
        "scheduled_for": item.scheduled_for.isoformat(),
        "status": item.status,
        "note": item.note,
        "checked_in_visit_id": str(item.checked_in_visit_id) if item.checked_in_visit_id else None,
    }


def _visit_payload(db: Session, visit: Visit, include_prescriptions: bool = True) -> dict:
    patient = db.get(PatientRecord, visit.patient_id)
    doctor = db.get(User, visit.doctor_id)
    follow_up = db.query(FollowUpSchedule).filter_by(visit_id=visit.id).first()
    return {
        "id": str(visit.id),
        "clinic_id": str(visit.clinic_id),
        "patient_id": str(visit.patient_id),
        "patient_name": patient.full_name if patient else "",
        "patient_age": _age(patient) if patient else None,
        "doctor_id": str(visit.doctor_id),
        "doctor_name": doctor.display_name if doctor else "",
        "specialty": visit.specialty,
        "chief_complaint": visit.chief_complaint,
        "complaint_source": visit.complaint_source,
        "visit_date": visit.visit_date.isoformat(),
        "intake_status": visit.intake_status,
        "follow_up": _follow_up_payload(db, follow_up) if follow_up else None,
        "prescriptions": _prescription_payloads(db, visit.id) if include_prescriptions else [],
    }


def _authorized_visit(db: Session, user: User, visit_id: UUID) -> Visit:
    _require_staff(user)
    clinic_id = get_staff_clinic_id(db, user.id)
    query = db.query(Visit).filter(Visit.id == visit_id, Visit.clinic_id == clinic_id)
    if user.role == UserRole.DOCTOR:
        query = query.filter(Visit.doctor_id == user.id)
    visit = query.first()
    if not visit:
        raise HTTPException(status_code=404, detail="Visit not found")
    return visit


@router.get("/doctors")
def list_clinic_doctors(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _require_staff(user)
    clinic_id = get_staff_clinic_id(db, user.id)
    rows = (
        db.query(User, DoctorProfile.specialty)
        .join(ClinicStaffMembership, ClinicStaffMembership.user_id == User.id)
        .outerjoin(DoctorProfile, DoctorProfile.user_id == User.id)
        .filter(
            ClinicStaffMembership.clinic_id == clinic_id,
            ClinicStaffMembership.is_active.is_(True),
            User.role == UserRole.DOCTOR,
            User.is_active.is_(True),
        )
        .order_by(User.display_name)
        .all()
    )
    return [{"id": str(doctor.id), "name": doctor.display_name, "specialty": specialty} for doctor, specialty in rows]


@router.post("/visits", status_code=status.HTTP_201_CREATED)
def create_intake_visit(payload: VisitIntakeIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _require_staff(user)
    clinic_id = get_staff_clinic_id(db, user.id)
    doctor, profile_specialty = _doctor_in_clinic(db, clinic_id, payload.doctor_id)
    if payload.patient_id:
        patient = db.query(PatientRecord).filter_by(id=payload.patient_id, clinic_id=clinic_id).first()
        if not patient:
            raise HTTPException(status_code=404, detail="Patient not found")
    else:
        dob = None
        if payload.patient_age is not None:
            now = datetime.now(timezone.utc)
            dob = now.replace(year=now.year - payload.patient_age, month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        patient = PatientRecord(
            clinic_id=clinic_id,
            full_name=" ".join((payload.patient_full_name or "").strip().split()),
            phone=payload.patient_phone.strip() if payload.patient_phone else None,
            date_of_birth=dob,
        )
        db.add(patient)
        db.flush()

    link = db.query(DoctorPatientLink).filter_by(doctor_id=doctor.id, patient_id=patient.id).first()
    if link:
        link.is_active = True
    else:
        db.add(DoctorPatientLink(doctor_id=doctor.id, patient_id=patient.id))
    visit_date = _normalize_datetime(payload.visit_date) if payload.visit_date else datetime.now(timezone.utc)
    visit = Visit(
        clinic_id=clinic_id,
        doctor_id=doctor.id,
        patient_id=patient.id,
        status=VisitStatus.IN_PROGRESS,
        specialty=(payload.specialty or profile_specialty or "").strip() or None,
        chief_complaint=" ".join(payload.chief_complaint.strip().split()),
        complaint_source="patient_reported_reception" if user.role == UserRole.RECEPTIONIST else "patient_reported_doctor",
        visit_date=visit_date,
        intake_status=payload.intake_status,
    )
    db.add(visit)
    db.commit()
    db.refresh(visit)
    return _visit_payload(db, visit)


@router.get("/visits")
def list_visits(
    patient_id: UUID | None = None,
    intake_status: str | None = Query(default=None, pattern="^(waiting|checked_in|in_progress|completed|cancelled)$"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _require_staff(user)
    clinic_id = get_staff_clinic_id(db, user.id)
    query = db.query(Visit).filter(Visit.clinic_id == clinic_id)
    if user.role == UserRole.DOCTOR:
        query = query.filter(Visit.doctor_id == user.id)
    if patient_id:
        query = query.filter(Visit.patient_id == patient_id)
    if intake_status:
        query = query.filter(Visit.intake_status == intake_status)
    return [_visit_payload(db, item) for item in query.order_by(Visit.visit_date.desc()).limit(200).all()]


@router.get("/visits/{visit_id}")
def get_visit(visit_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _visit_payload(db, _authorized_visit(db, user, visit_id))


@router.patch("/visits/{visit_id}")
def update_visit(visit_id: UUID, payload: VisitIntakePatch, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    visit = _authorized_visit(db, user, visit_id)
    fields = payload.model_fields_set
    if "doctor_id" in fields and payload.doctor_id:
        doctor, profile_specialty = _doctor_in_clinic(db, visit.clinic_id, payload.doctor_id)
        visit.doctor_id = doctor.id
        if "specialty" not in fields:
            visit.specialty = profile_specialty
        link = db.query(DoctorPatientLink).filter_by(doctor_id=doctor.id, patient_id=visit.patient_id).first()
        if not link:
            db.add(DoctorPatientLink(doctor_id=doctor.id, patient_id=visit.patient_id))
    if "specialty" in fields:
        visit.specialty = payload.specialty.strip() if payload.specialty else None
    if "chief_complaint" in fields and payload.chief_complaint:
        visit.chief_complaint = " ".join(payload.chief_complaint.strip().split())
    if "visit_date" in fields and payload.visit_date:
        visit.visit_date = _normalize_datetime(payload.visit_date)
    if "intake_status" in fields and payload.intake_status:
        visit.intake_status = payload.intake_status
    db.commit(); db.refresh(visit)
    return _visit_payload(db, visit)


def _follow_up_date(visit: Visit, payload: FollowUpScheduleIn) -> datetime:
    if payload.scheduled_for:
        target = _normalize_datetime(payload.scheduled_for)
    else:
        visit_local = _stored_utc(visit.visit_date).astimezone(CAIRO)
        target_date = visit_local.date() + timedelta(days=payload.after_days or 0)
        target = datetime.combine(target_date, time(hour=9), CAIRO).astimezone(timezone.utc)
    if target <= _stored_utc(visit.visit_date):
        raise HTTPException(status_code=422, detail="Follow-up must be after the visit date")
    return target


@router.put("/visits/{visit_id}/follow-up")
def schedule_follow_up(visit_id: UUID, payload: FollowUpScheduleIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    visit = _authorized_visit(db, user, visit_id)
    target = _follow_up_date(visit, payload)
    item = db.query(FollowUpSchedule).filter_by(visit_id=visit.id).first()
    if item and item.checked_in_visit_id:
        raise HTTPException(status_code=409, detail="Checked-in follow-up cannot be rescheduled")
    if not item:
        item = FollowUpSchedule(
            clinic_id=visit.clinic_id,
            visit_id=visit.id,
            patient_id=visit.patient_id,
            doctor_id=visit.doctor_id,
            scheduled_for=target,
            created_by_user_id=user.id,
        )
        db.add(item)
    else:
        item.scheduled_for = target
        item.status = "scheduled"
        item.cancelled_at = None
    item.note = payload.note.strip() if payload.note else None
    db.commit(); db.refresh(item)
    return _follow_up_payload(db, item)


@router.get("/follow-ups")
def list_follow_ups(
    bucket: str = Query(default="all", pattern="^(all|upcoming|due|overdue)$"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _require_staff(user)
    clinic_id = get_staff_clinic_id(db, user.id)
    query = db.query(FollowUpSchedule).filter(FollowUpSchedule.clinic_id == clinic_id, FollowUpSchedule.status == "scheduled")
    if user.role == UserRole.DOCTOR:
        query = query.filter(FollowUpSchedule.doctor_id == user.id)
    today = datetime.now(CAIRO).date()
    start = datetime.combine(today, time.min, CAIRO).astimezone(timezone.utc)
    end = start + timedelta(days=1)
    if bucket == "due":
        query = query.filter(FollowUpSchedule.scheduled_for >= start, FollowUpSchedule.scheduled_for < end)
    elif bucket == "overdue":
        query = query.filter(FollowUpSchedule.scheduled_for < start)
    elif bucket == "upcoming":
        query = query.filter(FollowUpSchedule.scheduled_for >= end)
    return [_follow_up_payload(db, item) for item in query.order_by(FollowUpSchedule.scheduled_for).limit(200).all()]


@router.patch("/follow-ups/{follow_up_id}")
def update_follow_up(follow_up_id: UUID, payload: FollowUpSchedulePatch, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _require_staff(user)
    clinic_id = get_staff_clinic_id(db, user.id)
    query = db.query(FollowUpSchedule).filter_by(id=follow_up_id, clinic_id=clinic_id)
    if user.role == UserRole.DOCTOR:
        query = query.filter(FollowUpSchedule.doctor_id == user.id)
    item = query.first()
    if not item:
        raise HTTPException(status_code=404, detail="Follow-up not found")
    if item.checked_in_visit_id:
        raise HTTPException(status_code=409, detail="Checked-in follow-up cannot be changed")
    if payload.scheduled_for:
        visit = db.get(Visit, item.visit_id)
        target = _normalize_datetime(payload.scheduled_for)
        if target <= _stored_utc(visit.visit_date):
            raise HTTPException(status_code=422, detail="Follow-up must be after the visit date")
        item.scheduled_for = target
    if "note" in payload.model_fields_set:
        item.note = payload.note.strip() if payload.note else None
    if payload.status:
        item.status = payload.status
        item.cancelled_at = datetime.now(timezone.utc) if payload.status == "cancelled" else None
    db.commit(); db.refresh(item)
    return _follow_up_payload(db, item)


@router.post("/follow-ups/{follow_up_id}/check-in", status_code=status.HTTP_201_CREATED)
def check_in_follow_up(follow_up_id: UUID, payload: FollowUpCheckInIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _require_staff(user)
    clinic_id = get_staff_clinic_id(db, user.id)
    query = db.query(FollowUpSchedule).filter_by(id=follow_up_id, clinic_id=clinic_id)
    if user.role == UserRole.DOCTOR:
        query = query.filter(FollowUpSchedule.doctor_id == user.id)
    item = query.with_for_update().first()
    if not item:
        raise HTTPException(status_code=404, detail="Follow-up not found")
    if item.checked_in_visit_id:
        return _visit_payload(db, db.get(Visit, item.checked_in_visit_id))
    if item.status != "scheduled":
        raise HTTPException(status_code=409, detail="Only scheduled follow-ups can be checked in")
    previous = db.get(Visit, item.visit_id)
    visit = Visit(
        clinic_id=item.clinic_id,
        doctor_id=item.doctor_id,
        patient_id=item.patient_id,
        status=VisitStatus.IN_PROGRESS,
        specialty=previous.specialty,
        chief_complaint=(payload.chief_complaint.strip() if payload.chief_complaint else "متابعة الزيارة السابقة"),
        complaint_source="patient_reported_reception" if user.role == UserRole.RECEPTIONIST else "patient_reported_doctor",
        visit_date=datetime.now(timezone.utc),
        intake_status="waiting",
    )
    db.add(visit); db.flush()
    item.checked_in_visit_id = visit.id
    item.status = "completed"
    db.commit(); db.refresh(visit)
    return _visit_payload(db, visit)
