"""Run the destructive-free (except for temporary synthetic rows) Neon workflow check.

The script uses the real backend ``.env`` and asks for the existing doctor's
password without echoing it. All synthetic users and rows are removed in the
finally block, including uploaded files.

Run from ``backend`` with:
    .\\.venv\\Scripts\\python.exe scripts/neon_e2e.py
"""

from __future__ import annotations

import getpass
import secrets
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from app.db.session import SessionLocal
from app.main import app
from app.models import (
    Appointment,
    CarePlan,
    ClinicalNote,
    DoctorPatientLink,
    Document,
    FollowUpTask,
    MedicationInstruction,
    Notification,
    PatientInvitation,
    PatientProfile,
    PatientRecord,
    User,
    Visit,
)
from app.core.config import get_settings


DOCTOR_EMAIL = "ahmed@careloop.demo"


def check(response, expected: int | tuple[int, ...], label: str):
    expected_codes = (expected,) if isinstance(expected, int) else expected
    if response.status_code not in expected_codes:
        detail = response.json().get("detail", "") if response.content else ""
        raise AssertionError(f"{label}: HTTP {response.status_code} ({detail})")
    print(f"PASS {label}")
    return response


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def cleanup(patient_ids: list[UUID], invitation_ids: list[UUID], visit_ids: list[UUID], task_ids: list[UUID], appointment_ids: list[UUID], emails: list[str]) -> None:
    db = SessionLocal()
    try:
        entity_ids = patient_ids + visit_ids + task_ids
        if entity_ids:
            db.query(Notification).filter(Notification.related_entity_id.in_(entity_ids)).delete(synchronize_session=False)
        docs = db.query(Document).filter(Document.owner_patient_id.in_(patient_ids)).all() if patient_ids else []
        upload_dir = get_settings().ensure_upload_dir()
        for document in docs:
            target = upload_dir / document.storage_key
            if target.is_file():
                target.unlink()
        if patient_ids:
            db.query(Document).filter(Document.owner_patient_id.in_(patient_ids)).delete(synchronize_session=False)
            db.query(FollowUpTask).filter(FollowUpTask.patient_id.in_(patient_ids)).delete(synchronize_session=False)
            plan_ids = [item.id for item in db.query(CarePlan.id).filter(CarePlan.patient_id.in_(patient_ids)).all()]
            if plan_ids:
                db.query(MedicationInstruction).filter(MedicationInstruction.care_plan_id.in_(plan_ids)).delete(synchronize_session=False)
                db.query(CarePlan).filter(CarePlan.id.in_(plan_ids)).delete(synchronize_session=False)
            db.query(DoctorPatientLink).filter(DoctorPatientLink.patient_id.in_(patient_ids)).delete(synchronize_session=False)
            db.query(PatientProfile).filter(PatientProfile.user_id.in_(patient_ids)).delete(synchronize_session=False)
        if visit_ids:
            db.query(ClinicalNote).filter(ClinicalNote.visit_id.in_(visit_ids)).delete(synchronize_session=False)
            db.query(Visit).filter(Visit.id.in_(visit_ids)).delete(synchronize_session=False)
        if appointment_ids:
            db.query(Appointment).filter(Appointment.id.in_(appointment_ids)).delete(synchronize_session=False)
        if invitation_ids:
            db.query(PatientInvitation).filter(PatientInvitation.id.in_(invitation_ids)).delete(synchronize_session=False)
        if patient_ids:
            db.query(PatientRecord).filter(PatientRecord.id.in_(patient_ids)).delete(synchronize_session=False)
        if emails:
            db.query(User).filter(User.email.in_(emails)).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def main() -> None:
    password = getpass.getpass(f"Password for {DOCTOR_EMAIL} (input hidden): ")
    suffix = secrets.token_hex(4)
    patient_ids: list[UUID] = []
    invitation_ids: list[UUID] = []
    visit_ids: list[UUID] = []
    task_ids: list[UUID] = []
    appointment_ids: list[UUID] = []
    emails: list[str] = []

    try:
        with TestClient(app) as client:
            login = check(client.post("/api/v1/auth/login", json={"identifier": DOCTOR_EMAIL, "password": password}), 200, "doctor login")
            doctor_token = login.json()["access_token"]
            me = check(client.get("/api/v1/auth/me", headers=bearer(doctor_token)), 200, "auth/me")
            assert me.json()["role"] == "doctor"
            check(client.get("/api/v1/doctor/dashboard", headers=bearer(doctor_token)), 200, "doctor dashboard")

            # ``EmailStr`` rejects reserved test-only TLDs; example.com is a
            # standards-reserved domain and still cannot identify a real user.
            first_email = f"synthetic.{suffix}@example.com"
            first_invite = check(client.post("/api/v1/doctor/patient-invitations", headers=bearer(doctor_token), json={"intended_email": first_email}), 201, "patient invitation")
            invitation_ids.append(UUID(first_invite.json()["id"]))
            invitation_code = first_invite.json()["invitation_code"]
            patient_password = f"Synthetic-{suffix}-Pass9!"
            activated = check(client.post("/api/v1/auth/activate-patient", json={
                "invitation_code": invitation_code,
                "email": first_email,
                "display_name": "Synthetic Patient One",
                "phone": f"010{suffix}1234",
                "password": patient_password,
            }), 201, "patient activation")
            patient_token = activated.json()["access_token"]
            patient_id = UUID(activated.json()["user"]["id"])
            patient_ids.append(patient_id)
            emails.append(first_email)
            assert activated.json()["user"]["role"] == "patient"
            patient_login = check(client.post("/api/v1/auth/login", json={"email": first_email, "password": patient_password}), 200, "patient login")
            patient_token = patient_login.json()["access_token"]
            check(client.get("/api/v1/patient/dashboard", headers=bearer(patient_token)), 200, "patient dashboard")
            check(client.get("/api/v1/doctor/patients", headers=bearer(doctor_token)), 200, "linked patient list")

            start = (datetime.now(timezone.utc) + timedelta(days=2)).replace(second=0, microsecond=0)
            appointment = check(client.post("/api/v1/doctor/appointments", headers=bearer(doctor_token), json={"patient_id": str(patient_id), "starts_at": start.isoformat(), "reason": "Synthetic review"}), 201, "appointment create")
            appointment_id = UUID(appointment.json()["id"])
            appointment_ids.append(appointment_id)
            check(client.patch(f"/api/v1/doctor/appointments/{appointment_id}", headers=bearer(doctor_token), json={"reason": "Synthetic review updated"}), 200, "appointment edit")
            appointments = check(client.get("/api/v1/doctor/appointments", headers=bearer(doctor_token)), 200, "appointment retrieval").json()
            assert any(item["id"] == str(appointment_id) and item["type"] == "Synthetic review updated" for item in appointments)
            patient_appointments = check(client.get("/api/v1/sync/state", headers=bearer(patient_token)), 200, "patient appointment synchronization").json()["appointments"]
            assert any(item["id"] == str(appointment_id) for item in patient_appointments)

            visit = check(client.post(f"/api/v1/doctor/patients/{patient_id}/visits", headers=bearer(doctor_token), json={"appointment_id": str(appointment_id), "recording_consent": False}), 201, "visit create")
            visit_id = UUID(visit.json()["id"])
            visit_ids.append(visit_id)
            follow_up = (datetime.now(timezone.utc) + timedelta(days=14)).replace(second=0, microsecond=0)
            check(client.put(f"/api/v1/doctor/visits/{visit_id}/draft", headers=bearer(doctor_token), json={
                "symptoms": "Synthetic symptom entry",
                "previous_medications": "Synthetic previous medication",
                "physician_notes": "Synthetic manual clinical note",
                "follow_up_instructions": "Synthetic follow-up instruction",
                "follow_up_date": follow_up.isoformat(),
                "medications": [{"medication_name": "Synthetic medication", "dosage_text": "1 tablet", "frequency_text": "Once daily", "additional_instructions": "After food"}],
                "tasks": ["Synthetic follow-up task"],
            }), 200, "manual visit draft")
            # Drafts and their tasks must never be visible through the patient API.
            assert check(client.get("/api/v1/patient/visits", headers=bearer(patient_token)), 200, "draft visit hidden").json() == []
            assert check(client.get("/api/v1/patient/tasks", headers=bearer(patient_token)), 200, "draft task hidden").json() == []
            check(client.post(f"/api/v1/doctor/visits/{visit_id}/approve", headers=bearer(doctor_token)), 200, "care plan approval")
            patient_visits = check(client.get("/api/v1/patient/care-plans", headers=bearer(patient_token)), 200, "approved plan visible").json()
            assert len(patient_visits) == 1 and patient_visits[0]["summary"]["doctorNotes"] == "Synthetic manual clinical note"
            patient_tasks = check(client.get("/api/v1/patient/tasks", headers=bearer(patient_token)), 200, "approved task visible").json()
            assert len(patient_tasks) == 1
            task_id = UUID(patient_tasks[0]["id"])
            task_ids.append(task_id)
            check(client.patch(f"/api/v1/patient/tasks/{task_id}", headers=bearer(patient_token), json={"status": "completed"}), 200, "patient task completion")
            doctor_state = check(client.get("/api/v1/sync/state", headers=bearer(doctor_token)), 200, "doctor sees patient update").json()
            assert any(item["kind"] == "task" and item["read"] is False for item in doctor_state["notifications"])

            upload = check(client.post("/api/v1/patient/documents", headers=bearer(patient_token), data={"title": "Synthetic lab document"}, files={"file": ("synthetic.png", b"\x89PNG\r\n\x1a\n", "image/png")}), 201, "patient document upload")
            document_id = UUID(upload.json()["id"])
            doctor_documents = check(client.get("/api/v1/doctor/documents", headers=bearer(doctor_token)), 200, "doctor document retrieval").json()
            assert any(item["id"] == str(document_id) for item in doctor_documents)
            check(client.get(f"/api/v1/doctor/documents/{document_id}/download", headers=bearer(doctor_token)), 200, "doctor document download")

            check(client.get("/api/v1/doctor/dashboard", headers=bearer(patient_token)), 403, "patient blocked from doctor role")
            check(client.get(f"/api/v1/doctor/patients/{uuid4()}", headers=bearer(doctor_token)), 404, "unlinked patient blocked")
            check(client.get(f"/api/v1/patient/documents/{uuid4()}/download", headers=bearer(patient_token)), 404, "foreign document blocked")

            db = SessionLocal()
            try:
                assert db.get(User, patient_id) is not None
                assert db.get(PatientRecord, patient_id) is not None
                assert db.get(Visit, visit_id) is not None
                assert db.get(Appointment, appointment_id) is not None
                print("PASS Neon persistence verification")
            finally:
                db.close()
            print("NEON_E2E_PASS")
    finally:
        cleanup(patient_ids, invitation_ids, visit_ids, task_ids, appointment_ids, emails)


if __name__ == "__main__":
    main()
