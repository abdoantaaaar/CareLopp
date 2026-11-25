"""Live Neon verification of doctor-first onboarding using temporary synthetic rows.

No provider call is made and no clinical text, identity, token, or secret is
printed. Every row created by this script is removed in the finally block.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import secrets
import sys
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from app.core.security import create_access_token
from app.db.session import SessionLocal
from app.main import app
from app.models import (
    CarePlan,
    ClinicalNote,
    DoctorPatientLink,
    FollowUpTask,
    MedicalSummary,
    MedicationInstruction,
    Notification,
    PatientInvitation,
    PatientProfile,
    PatientRecord,
    RagIndexingJob,
    User,
    UserRole,
    Visit,
    VisitEmbedding,
)


def require(response, expected: int, label: str) -> dict:
    if response.status_code != expected:
        detail = response.json().get("detail", "unavailable") if response.headers.get("content-type", "").startswith("application/json") else "unavailable"
        raise RuntimeError(f"{label} failed status={response.status_code} detail={detail}")
    return response.json()


def cleanup(patient_id: UUID | None, patient_user_id: UUID | None) -> None:
    if patient_id is None:
        return
    with SessionLocal() as db:
        visits = db.query(Visit).filter_by(patient_id=patient_id).all()
        visit_ids = [item.id for item in visits]
        plan_ids = [item.id for item in db.query(CarePlan).filter(CarePlan.visit_id.in_(visit_ids)).all()] if visit_ids else []
        task_ids = [item.id for item in db.query(FollowUpTask).filter(FollowUpTask.care_plan_id.in_(plan_ids)).all()] if plan_ids else []
        related_ids = visit_ids + task_ids
        if related_ids:
            db.query(Notification).filter(Notification.related_entity_id.in_(related_ids)).delete(synchronize_session=False)
        if patient_user_id:
            db.query(Notification).filter_by(recipient_user_id=patient_user_id).delete(synchronize_session=False)
        if visit_ids:
            db.query(VisitEmbedding).filter(VisitEmbedding.visit_id.in_(visit_ids)).delete(synchronize_session=False)
            db.query(RagIndexingJob).filter(RagIndexingJob.visit_id.in_(visit_ids)).delete(synchronize_session=False)
            db.query(MedicalSummary).filter(MedicalSummary.visit_id.in_(visit_ids)).delete(synchronize_session=False)
        if plan_ids:
            db.query(MedicationInstruction).filter(MedicationInstruction.care_plan_id.in_(plan_ids)).delete(synchronize_session=False)
            db.query(FollowUpTask).filter(FollowUpTask.care_plan_id.in_(plan_ids)).delete(synchronize_session=False)
            db.query(CarePlan).filter(CarePlan.id.in_(plan_ids)).delete(synchronize_session=False)
        if visit_ids:
            db.query(ClinicalNote).filter(ClinicalNote.visit_id.in_(visit_ids)).delete(synchronize_session=False)
            db.query(Visit).filter(Visit.id.in_(visit_ids)).delete(synchronize_session=False)
        db.query(PatientInvitation).filter_by(patient_id=patient_id).delete(synchronize_session=False)
        db.query(DoctorPatientLink).filter_by(patient_id=patient_id).delete(synchronize_session=False)
        if patient_user_id:
            db.query(PatientProfile).filter_by(user_id=patient_user_id).delete(synchronize_session=False)
        db.query(PatientRecord).filter_by(id=patient_id).delete(synchronize_session=False)
        if patient_user_id:
            db.query(User).filter_by(id=patient_user_id).delete(synchronize_session=False)
        db.commit()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--confirm", action="store_true")
    args = parser.parse_args()
    if not args.confirm:
        raise SystemExit("Pass --confirm to run the temporary live workflow")

    patient_id: UUID | None = None
    patient_user_id: UUID | None = None
    try:
        with SessionLocal() as db:
            doctor = db.query(User).filter(User.role == UserRole.DOCTOR, User.is_active.is_(True)).first()
            if not doctor:
                raise RuntimeError("No active doctor account exists")
            doctor_token = create_access_token(doctor.id, doctor.role.value)

        suffix = secrets.token_hex(4)
        email = f"onboarding.{suffix}@example.com"
        phone = f"019{int(suffix, 16) % 10_000_000:07d}"
        headers = {"Authorization": f"Bearer {doctor_token}"}
        with TestClient(app) as client:
            created = require(
                client.post(
                    "/api/v1/doctor/patients",
                    headers=headers,
                    json={"full_name": "Synthetic Onboarding Verification", "phone": phone},
                ),
                201,
                "create account-independent patient",
            )
            patient_id = UUID(created["id"])
            if created["portal_user_id"] is not None:
                raise RuntimeError("New medical record unexpectedly has a portal account")

            visit = require(
                client.post(
                    f"/api/v1/doctor/patients/{patient_id}/visits",
                    headers=headers,
                    json={"recording_consent": False},
                ),
                201,
                "start manual session",
            )
            visit_id = UUID(visit["id"])
            require(
                client.put(
                    f"/api/v1/doctor/visits/{visit_id}/draft",
                    headers=headers,
                    json={
                        "symptoms": "Synthetic onboarding verification",
                        "physician_notes": "Synthetic doctor-authored note",
                        "follow_up_instructions": "Synthetic follow-up",
                        "medications": [],
                        "tasks": [],
                    },
                ),
                200,
                "save doctor-authored draft",
            )
            require(client.post(f"/api/v1/doctor/visits/{visit_id}/approve", headers=headers), 200, "approve unactivated visit")

            with SessionLocal() as db:
                stored_visit = db.get(Visit, visit_id)
                if stored_visit.recording_consent is not False or stored_visit.recording_consent_at is None:
                    raise RuntimeError("Recording consent decision was not persisted")
                if db.query(RagIndexingJob).filter_by(visit_id=visit_id).count() != 1:
                    raise RuntimeError("Approval did not create exactly one RAG indexing job")

            invitation = require(
                client.post(
                    "/api/v1/doctor/patient-invitations",
                    headers=headers,
                    json={"patient_id": str(patient_id), "intended_email": email},
                ),
                201,
                "create delayed invitation",
            )
            activated = require(
                client.post(
                    "/api/v1/auth/activate-patient",
                    json={
                        "invitation_code": invitation["invitation_code"],
                        "email": email,
                        "display_name": "Ignored Activation Name",
                        "phone": phone,
                        "password": "Patient123!",
                    },
                ),
                201,
                "activate existing medical record",
            )
            patient_user_id = UUID(activated["user"]["id"])
            patient_state = require(
                client.get(
                    "/api/v1/sync/state",
                    headers={"Authorization": f"Bearer {activated['access_token']}"},
                ),
                200,
                "load historical approved visit after activation",
            )
            if patient_state["active_patient_id"] != str(patient_id) or len(patient_state["visits"]) != 1:
                raise RuntimeError("Activated account did not resolve the existing approved visit")

        print("LIVE_PATIENT_ONBOARDING_VERIFIED=True")
        print("ACCOUNT_REQUIRED_BEFORE_SESSION=False")
        print("DELAYED_ACTIVATION_REUSED_RECORD=True")
        print("RAG_JOB_CREATED_FOR_UNACTIVATED_VISIT=True")
        print("CLINICAL_CONTENT_PRINTED=False")
    finally:
        cleanup(patient_id, patient_user_id)
        print("TEMPORARY_ROWS_CLEANED=True")


if __name__ == "__main__":
    main()
