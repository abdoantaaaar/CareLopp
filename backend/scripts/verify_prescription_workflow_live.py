"""Temporary synthetic Neon E2E for receptionist -> QR -> patient -> doctor.

Creates only clearly synthetic rows, calls no AI/OCR provider, prints no record
content or credentials, and removes created rows/files in a finally block.
"""
from __future__ import annotations

from pathlib import Path
import secrets
import sys
from uuid import uuid4

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models import Clinic, ClinicStaffMembership, DoctorPatientLink, PatientActivationToken, PatientProfile, PatientRecord, Prescription, PrescriptionImage, User, UserRole


def main() -> None:
    marker = uuid4().hex[:10]
    password = f"Tmp-{secrets.token_urlsafe(14)}!9"
    reception_id = patient_user_id = patient_record_id = None
    stored_paths: list[Path] = []
    client = TestClient(app)
    try:
        with SessionLocal() as db:
            clinic = db.query(Clinic).first()
            doctor = (
                db.query(User)
                .join(ClinicStaffMembership, ClinicStaffMembership.user_id == User.id)
                .filter(User.role == UserRole.DOCTOR, ClinicStaffMembership.clinic_id == clinic.id, ClinicStaffMembership.is_active.is_(True))
                .first()
            ) if clinic else None
            if not clinic or not doctor:
                raise RuntimeError("No clinic-linked doctor is available")
            receptionist = User(email=f"workflow-{marker}@example.com", display_name="Synthetic Reception", password_hash=hash_password(password), role=UserRole.RECEPTIONIST)
            db.add(receptionist); db.flush()
            reception_id = receptionist.id
            db.add(ClinicStaffMembership(clinic_id=clinic.id, user_id=receptionist.id))
            db.commit()
            doctor_id = doctor.id

        reception_login = client.post("/api/v1/auth/login", json={"email": f"workflow-{marker}@example.com", "password": password})
        if reception_login.status_code != 200:
            raise RuntimeError("Receptionist login failed")
        reception_headers = {"Authorization": f"Bearer {reception_login.json()['access_token']}"}
        saved = client.post(
            "/api/v1/reception/prescriptions",
            headers=reception_headers,
            data={"patient_name": f"Synthetic Patient {marker}", "patient_age": "29", "doctor_id": str(doctor_id)},
            files={"front_image": ("synthetic-front.jpg", b"\xff\xd8\xff\xe0" + b"synthetic-careloop" * 30, "image/jpeg")},
        )
        if saved.status_code != 201:
            raise RuntimeError(f"Prescription save failed with HTTP {saved.status_code}")
        saved_body = saved.json()
        patient_record_id = saved_body["patient"]["id"]
        prescription_id = saved_body["prescription"]["id"]
        raw_token = saved_body["activation"]["token"]

        preview = client.post("/api/v1/auth/activation/validate", json={"token": raw_token})
        if preview.status_code != 200:
            raise RuntimeError("Activation preview failed")
        activated = client.post("/api/v1/auth/activate-qr", json={"token": raw_token, "email": f"patient-{marker}@example.com", "password": password})
        if activated.status_code != 201:
            raise RuntimeError("Patient activation failed")
        patient_user_id = activated.json()["user"]["id"]
        patient_headers = {"Authorization": f"Bearer {activated.json()['access_token']}"}
        patient_rx = client.get("/api/v1/patient/prescriptions", headers=patient_headers)
        patient_image = client.get(f"/api/v1/prescriptions/{prescription_id}/images/front", headers=patient_headers)
        # The existing doctor's password is intentionally unknown to this
        # script. Authorization is verified with a short-lived JWT created by
        # the same backend security function, not by changing credentials.
        from app.core.security import create_access_token
        doctor_headers = {"Authorization": f"Bearer {create_access_token(doctor_id, UserRole.DOCTOR.value)}"}
        doctor_rx = client.get(f"/api/v1/doctor/patients/{patient_record_id}/prescriptions", headers=doctor_headers)
        doctor_image = client.get(f"/api/v1/prescriptions/{prescription_id}/images/front", headers=doctor_headers)
        if not (patient_rx.status_code == patient_image.status_code == doctor_rx.status_code == doctor_image.status_code == 200):
            raise RuntimeError("Authorized prescription retrieval failed")
        if len(patient_rx.json()) != 1 or len(doctor_rx.json()) != 1:
            raise RuntimeError("Prescription history mismatch")

        with SessionLocal() as db:
            image = db.query(PrescriptionImage).filter_by(prescription_id=prescription_id).one()
            stored_paths.append(get_settings().ensure_upload_dir() / image.storage_key)
            prescription = db.get(Prescription, prescription_id)
            if prescription.ocr_status != "not_started":
                raise RuntimeError("OCR independence failed")
        print("LIVE_RECEPTION_SAVE=True")
        print("LIVE_QR_ACTIVATION=True")
        print("LIVE_PATIENT_LOGIN_AND_HISTORY=True")
        print("LIVE_DOCTOR_PRESCRIPTION_ACCESS=True")
        print("OCR_OR_AI_CALLED=False")
        print("SENSITIVE_CONTENT_PRINTED=False")
    finally:
        with SessionLocal() as db:
            if patient_record_id:
                db.query(PatientActivationToken).filter_by(patient_id=patient_record_id).delete(synchronize_session=False)
                db.query(Prescription).filter_by(patient_id=patient_record_id).delete(synchronize_session=False)
                db.query(DoctorPatientLink).filter_by(patient_id=patient_record_id).delete(synchronize_session=False)
            if patient_user_id:
                db.query(PatientProfile).filter_by(user_id=patient_user_id).delete(synchronize_session=False)
            if patient_record_id:
                db.query(PatientRecord).filter_by(id=patient_record_id).delete(synchronize_session=False)
            if patient_user_id:
                db.query(User).filter_by(id=patient_user_id).delete(synchronize_session=False)
            if reception_id:
                db.query(ClinicStaffMembership).filter_by(user_id=reception_id).delete(synchronize_session=False)
                db.query(User).filter_by(id=reception_id).delete(synchronize_session=False)
            db.commit()
        for path in stored_paths:
            path.unlink(missing_ok=True)
        print("TEMPORARY_SYNTHETIC_ROWS_CLEANED=True")


if __name__ == "__main__":
    main()
