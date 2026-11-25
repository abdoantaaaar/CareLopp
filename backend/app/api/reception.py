from datetime import datetime, timezone
import json
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import String, cast, or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_staff_clinic_id, require_receptionist
from app.db.session import get_db
from app.models import (
    ClinicStaffMembership,
    DoctorPatientLink,
    PatientActivationToken,
    PatientRecord,
    Prescription,
    PrescriptionImage,
    User,
    UserRole,
    Visit,
)
from app.schemas.api import ActivationQrOut, ReceptionPatientCreateIn, ReceptionPatientPatch
from app.services.activation_tokens import activation_url, issue_activation_token
from app.services.prescription_storage import persist_prepared_image, prepare_prescription_image, remove_persisted_images

router = APIRouter(prefix="/api/v1/reception", tags=["reception"])


def _age(record: PatientRecord) -> int | None:
    if not record.date_of_birth:
        return None
    today = datetime.now(timezone.utc).date()
    dob = record.date_of_birth.date()
    return max(0, today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day)))


def _patient_payload(db: Session, record: PatientRecord) -> dict:
    return {
        "id": str(record.id),
        "full_name": record.full_name,
        "phone": record.phone,
        "age": _age(record),
        "file_id": str(record.id).split("-")[0].upper(),
        "account_status": "active" if record.portal_user_id else "not_activated",
        "prescription_count": db.query(Prescription).filter_by(patient_id=record.id).count(),
    }


def _clinic_doctors(db: Session, clinic_id: UUID):
    return (
        db.query(User)
        .join(ClinicStaffMembership, ClinicStaffMembership.user_id == User.id)
        .filter(
            ClinicStaffMembership.clinic_id == clinic_id,
            ClinicStaffMembership.is_active.is_(True),
            User.role == UserRole.DOCTOR,
            User.is_active.is_(True),
        )
    )


@router.get("/home")
def reception_home(user: User = Depends(require_receptionist), db: Session = Depends(get_db)):
    clinic_id = get_staff_clinic_id(db, user.id)
    recent = db.query(Prescription).filter_by(clinic_id=clinic_id).order_by(Prescription.created_at.desc()).limit(5).all()
    patients = {item.id: item for item in db.query(PatientRecord).filter(PatientRecord.id.in_([item.patient_id for item in recent])).all()} if recent else {}
    return {
        "recent_prescriptions": [
            {"id": str(item.id), "patient_id": str(item.patient_id), "patient_name": patients[item.patient_id].full_name, "created_at": item.created_at.isoformat()}
            for item in recent
        ]
    }


@router.get("/doctors")
def list_doctors(user: User = Depends(require_receptionist), db: Session = Depends(get_db)):
    clinic_id = get_staff_clinic_id(db, user.id)
    return [{"id": str(item.id), "name": item.display_name} for item in _clinic_doctors(db, clinic_id).order_by(User.display_name).all()]


@router.get("/patients")
def search_patients(
    q: str = Query(default="", max_length=160),
    user: User = Depends(require_receptionist),
    db: Session = Depends(get_db),
):
    clinic_id = get_staff_clinic_id(db, user.id)
    query = db.query(PatientRecord).filter(PatientRecord.clinic_id == clinic_id)
    normalized = q.strip()
    if normalized:
        like = f"%{normalized}%"
        query = query.filter(or_(PatientRecord.full_name.ilike(like), PatientRecord.phone.ilike(like), cast(PatientRecord.id, String).ilike(like)))
    return [_patient_payload(db, item) for item in query.order_by(PatientRecord.full_name).limit(50).all()]


@router.post("/patients", status_code=status.HTTP_201_CREATED)
def create_patient(payload: ReceptionPatientCreateIn, user: User = Depends(require_receptionist), db: Session = Depends(get_db)):
    clinic_id = get_staff_clinic_id(db, user.id)
    date_of_birth = None
    if payload.age is not None:
        now = datetime.now(timezone.utc)
        date_of_birth = now.replace(year=now.year - payload.age, month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    record = PatientRecord(clinic_id=clinic_id, full_name=payload.full_name.strip(), phone=payload.phone.strip() if payload.phone else None, date_of_birth=date_of_birth)
    db.add(record)
    db.flush()
    if payload.doctor_id:
        doctor = _clinic_doctors(db, clinic_id).filter(User.id == payload.doctor_id).first()
        if not doctor:
            raise HTTPException(status_code=400, detail="Selected doctor is not available in this clinic")
        db.add(DoctorPatientLink(doctor_id=doctor.id, patient_id=record.id))
    db.commit()
    db.refresh(record)
    return _patient_payload(db, record)


@router.get("/patients/{patient_id}")
def patient_file(patient_id: UUID, user: User = Depends(require_receptionist), db: Session = Depends(get_db)):
    clinic_id = get_staff_clinic_id(db, user.id)
    patient = db.query(PatientRecord).filter_by(id=patient_id, clinic_id=clinic_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    return {**_patient_payload(db, patient), "prescriptions": _prescriptions(db, patient.id)}


@router.patch("/patients/{patient_id}")
def update_patient(patient_id: UUID, payload: ReceptionPatientPatch, user: User = Depends(require_receptionist), db: Session = Depends(get_db)):
    clinic_id = get_staff_clinic_id(db, user.id)
    patient = db.query(PatientRecord).filter_by(id=patient_id, clinic_id=clinic_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    fields = payload.model_fields_set
    if "full_name" in fields and payload.full_name:
        patient.full_name = " ".join(payload.full_name.strip().split())
    if "phone" in fields:
        patient.phone = payload.phone.strip() if payload.phone else None
    if "age" in fields:
        if payload.age is None:
            patient.date_of_birth = None
        else:
            now = datetime.now(timezone.utc)
            patient.date_of_birth = now.replace(year=now.year - payload.age, month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    db.commit(); db.refresh(patient)
    return _patient_payload(db, patient)


def _prescriptions(db: Session, patient_id: UUID) -> list[dict]:
    items = db.query(Prescription).filter_by(patient_id=patient_id).order_by(Prescription.created_at.desc()).all()
    doctor_ids = [item.doctor_id for item in items if item.doctor_id]
    doctors = {item.id: item.display_name for item in db.query(User).filter(User.id.in_(doctor_ids)).all()} if doctor_ids else {}
    images = db.query(PrescriptionImage).filter(PrescriptionImage.prescription_id.in_([item.id for item in items])).all() if items else []
    sides = {(item.prescription_id, item.side) for item in images}
    return [
        {
            "id": str(item.id),
            "patientId": str(item.patient_id),
            "doctorId": str(item.doctor_id) if item.doctor_id else None,
            "doctorName": doctors.get(item.doctor_id),
            "visitId": str(item.visit_id) if item.visit_id else None,
            "createdAt": item.created_at.isoformat(),
            "ocrStatus": item.ocr_status,
            "hasFront": (item.id, "front") in sides,
            "hasBack": (item.id, "back") in sides,
        }
        for item in items
    ]


@router.post("/prescriptions", status_code=status.HTTP_201_CREATED)
def save_prescription(
    front_image: UploadFile = File(...),
    back_image: UploadFile | None = File(default=None),
    patient_id: str | None = Form(default=None),
    patient_name: str | None = Form(default=None),
    patient_phone: str | None = Form(default=None),
    patient_age: int | None = Form(default=None),
    doctor_id: str | None = Form(default=None),
    visit_id: str | None = Form(default=None),
    front_crop_metadata: str = Form(default="{}"),
    back_crop_metadata: str = Form(default="{}"),
    user: User = Depends(require_receptionist),
    db: Session = Depends(get_db),
):
    clinic_id = get_staff_clinic_id(db, user.id)
    front = prepare_prescription_image(front_image, "front")
    back = prepare_prescription_image(back_image, "back") if back_image else None
    persisted = []
    try:
        patient = None
        if patient_id:
            try:
                parsed_patient_id = UUID(patient_id)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail="Invalid patient identifier") from exc
            patient = db.query(PatientRecord).filter_by(id=parsed_patient_id, clinic_id=clinic_id).first()
            if not patient:
                raise HTTPException(status_code=404, detail="Patient not found")
        else:
            if not patient_name or len(patient_name.strip()) < 2:
                raise HTTPException(status_code=422, detail="Patient name is required")
            dob = None
            if patient_age is not None:
                if patient_age < 0 or patient_age > 130:
                    raise HTTPException(status_code=422, detail="Patient age is invalid")
                now = datetime.now(timezone.utc)
                dob = now.replace(year=now.year - patient_age, month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
            patient = PatientRecord(clinic_id=clinic_id, full_name=patient_name.strip(), phone=patient_phone.strip() if patient_phone else None, date_of_birth=dob)
            db.add(patient)
            db.flush()

        doctor = None
        if doctor_id:
            try:
                parsed_doctor_id = UUID(doctor_id)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail="Invalid doctor identifier") from exc
            doctor = _clinic_doctors(db, clinic_id).filter(User.id == parsed_doctor_id).first()
            if not doctor:
                raise HTTPException(status_code=400, detail="Selected doctor is not available in this clinic")
        else:
            doctor = _clinic_doctors(db, clinic_id).order_by(User.created_at).first()

        visit = None
        if visit_id:
            try:
                parsed_visit_id = UUID(visit_id)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail="Invalid visit identifier") from exc
            visit = db.query(Visit).filter_by(id=parsed_visit_id, clinic_id=clinic_id, patient_id=patient.id).first()
            if not visit:
                raise HTTPException(status_code=404, detail="Visit not found")
            if doctor and visit.doctor_id != doctor.id:
                raise HTTPException(status_code=400, detail="Prescription doctor must match the visit doctor")
            doctor = db.get(User, visit.doctor_id)

        if doctor and not db.query(DoctorPatientLink).filter_by(doctor_id=doctor.id, patient_id=patient.id).first():
            db.add(DoctorPatientLink(doctor_id=doctor.id, patient_id=patient.id))

        prescription = Prescription(
            clinic_id=clinic_id,
            patient_id=patient.id,
            visit_id=visit.id if visit else None,
            doctor_id=doctor.id if doctor else None,
            created_by_receptionist_id=user.id,
            ocr_status="not_started",
        )
        db.add(prescription)
        db.flush()
        for side, prepared, raw_metadata in (("front", front, front_crop_metadata), ("back", back, back_crop_metadata)):
            if not prepared:
                continue
            try:
                metadata = json.loads(raw_metadata or "{}")
            except json.JSONDecodeError as exc:
                raise HTTPException(status_code=422, detail=f"Invalid {side} crop metadata") from exc
            if not isinstance(metadata, dict):
                raise HTTPException(status_code=422, detail=f"Invalid {side} crop metadata")
            persisted.append(persist_prepared_image(prepared))
            db.add(PrescriptionImage(
                prescription_id=prescription.id,
                side=side,
                storage_key=prepared.storage_key,
                original_filename=prepared.filename,
                mime_type=prepared.mime_type,
                size_bytes=len(prepared.data),
                crop_metadata=metadata,
            ))

        activation = None
        if not patient.portal_user_id:
            token_record, raw_token = issue_activation_token(db, patient_id=patient.id, clinic_id=clinic_id, issued_by_user_id=user.id)
            activation = {"token": raw_token, "activation_url": activation_url(raw_token), "expires_at": token_record.expires_at.isoformat()}
        db.commit()
        return {"prescription": _prescriptions(db, patient.id)[0], "patient": _patient_payload(db, patient), "activation": activation}
    except HTTPException:
        db.rollback()
        remove_persisted_images(persisted)
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        remove_persisted_images(persisted)
        raise HTTPException(status_code=500, detail="Prescription could not be saved") from exc
    except Exception as exc:
        db.rollback()
        remove_persisted_images(persisted)
        raise HTTPException(status_code=500, detail="Prescription images could not be stored") from exc


@router.post("/patients/{patient_id}/activation", response_model=ActivationQrOut)
def reissue_activation(patient_id: UUID, user: User = Depends(require_receptionist), db: Session = Depends(get_db)):
    clinic_id = get_staff_clinic_id(db, user.id)
    patient = db.query(PatientRecord).with_for_update().filter_by(id=patient_id, clinic_id=clinic_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    if patient.portal_user_id:
        raise HTTPException(status_code=409, detail="Patient account is already activated")
    record, raw = issue_activation_token(db, patient_id=patient.id, clinic_id=clinic_id, issued_by_user_id=user.id)
    db.commit()
    return ActivationQrOut(token=raw, activation_url=activation_url(raw), expires_at=record.expires_at)


@router.post("/patients/{patient_id}/activation/revoke", status_code=status.HTTP_204_NO_CONTENT)
def revoke_activation(patient_id: UUID, user: User = Depends(require_receptionist), db: Session = Depends(get_db)):
    clinic_id = get_staff_clinic_id(db, user.id)
    now = datetime.now(timezone.utc)
    updated = db.query(PatientActivationToken).filter(
        PatientActivationToken.patient_id == patient_id,
        PatientActivationToken.clinic_id == clinic_id,
        PatientActivationToken.consumed_at.is_(None),
        PatientActivationToken.revoked_at.is_(None),
    ).update({PatientActivationToken.revoked_at: now}, synchronize_session=False)
    if not updated:
        raise HTTPException(status_code=404, detail="Active activation token not found")
    db.commit()
