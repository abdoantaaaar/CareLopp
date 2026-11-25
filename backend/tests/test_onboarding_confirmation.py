from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.security import create_access_token, hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models import (
    Clinic,
    ClinicalNote,
    PatientOnboardingSession,
    PatientRecord,
    PatientReportedVisitReport,
    User,
    UserRole,
    Visit,
)
from app.schemas.patient_story import PatientReportedFact, PatientStory


@pytest.fixture
def client():
    with TestClient(app) as value:
        yield value


def reported(value: str) -> PatientReportedFact:
    return PatientReportedFact(status="reported", values=[value], mentioned=True, evidence=[value])


def create_ready_session(*, suffix: str = "owner"):
    with SessionLocal() as db:
        doctor = db.query(User).filter_by(email="doctor@example.com").one()
        clinic = db.query(Clinic).one()
        user = User(
            email=f"confirm-{suffix}@example.com",
            display_name="محمد أحمد" if suffix == "owner" else "علي حسن",
            password_hash=hash_password("Patient123!"),
            role=UserRole.PATIENT,
        )
        db.add(user)
        db.flush()
        patient = PatientRecord(
            clinic_id=clinic.id,
            full_name=user.display_name,
            phone="01081111111" if suffix == "owner" else "01082222222",
            portal_user_id=user.id,
            created_by_doctor_id=doctor.id,
        )
        db.add(patient)
        db.flush()
        visit = Visit(
            clinic_id=clinic.id,
            doctor_id=doctor.id,
            patient_id=patient.id,
            specialty="باطنة",
            chief_complaint="ألم في البطن",
            visit_date=datetime.now(timezone.utc),
        )
        db.add(visit)
        db.flush()
        story = PatientStory(symptom_duration=reported("3 أيام"))
        session = PatientOnboardingSession(
            patient_id=patient.id,
            visit_id=visit.id,
            status="ready_for_review",
            stage="review",
            draft_story=story.model_dump(mode="json"),
            asked_topics=[],
            corrections=[],
            uncertainty={},
            opening_message="إزيك يا محمد؟",
        )
        db.add(session)
        db.commit()
        return {
            "patient_id": patient.id,
            "visit_id": visit.id,
            "session_id": session.id,
            "story": story.model_dump(mode="json"),
            "headers": {"Authorization": f"Bearer {create_access_token(user.id, user.role.value)}"},
        }


def confirmation_payload(client: TestClient, identity: dict, story: dict | None = None):
    session = client.get(
        f"/api/v1/patient/onboarding/session?session_id={identity['session_id']}",
        headers=identity["headers"],
    )
    assert session.status_code == 200, session.text
    return {
        "session_id": str(identity["session_id"]),
        "final_story": story or identity["story"],
        "expected_updated_at": session.json()["updated_at"],
    }


def test_patient_confirms_report_and_completion_is_idempotent(client: TestClient):
    identity = create_ready_session()
    payload = confirmation_payload(client, identity)

    first = client.post("/api/v1/patient/onboarding/confirm", headers=identity["headers"], json=payload)
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "completed"
    assert first.json()["already_completed"] is False
    assert first.json()["source"] == "patient_reported"
    assert first.json()["clinical_verification"] == "unverified"

    second = client.post("/api/v1/patient/onboarding/confirm", headers=identity["headers"], json=payload)
    assert second.status_code == 200, second.text
    assert second.json()["report_id"] == first.json()["report_id"]
    assert second.json()["already_completed"] is True

    status = client.get("/api/v1/patient/onboarding/status", headers=identity["headers"])
    assert status.json()["status"] == "completed"
    with SessionLocal() as db:
        assert db.query(PatientReportedVisitReport).count() == 1


def test_review_edits_create_audit_without_changing_clinician_note(client: TestClient):
    identity = create_ready_session()
    with SessionLocal() as db:
        db.add(
            ClinicalNote(
                visit_id=identity["visit_id"],
                symptoms="ألم كما سجله الطبيب",
                previous_medications="",
                physician_notes="ملاحظة طبيب معتمدة",
                follow_up_instructions="متابعة الطبيب الأصلية",
            )
        )
        db.commit()

    edited = PatientStory(symptom_duration=reported("5 أيام تقريبًا")).model_dump(mode="json")
    response = client.post(
        "/api/v1/patient/onboarding/confirm",
        headers=identity["headers"],
        json=confirmation_payload(client, identity, edited),
    )
    assert response.status_code == 200, response.text
    report = client.get(
        f"/api/v1/patient/onboarding/report?session_id={identity['session_id']}",
        headers=identity["headers"],
    )
    assert report.status_code == 200
    assert report.json()["patient_reported_story"]["symptom_duration"]["values"] == ["5 أيام تقريبًا"]
    assert report.json()["correction_audit"][0]["field"] == "symptom_duration"
    with SessionLocal() as db:
        note = db.get(ClinicalNote, identity["visit_id"])
        assert note.follow_up_instructions == "متابعة الطبيب الأصلية"
        assert note.physician_notes == "ملاحظة طبيب معتمدة"


def test_confirmation_enforces_ownership_and_report_isolation(client: TestClient):
    owner = create_ready_session(suffix="owner")
    other = create_ready_session(suffix="other")
    payload = confirmation_payload(client, owner)
    denied = client.post("/api/v1/patient/onboarding/confirm", headers=other["headers"], json=payload)
    assert denied.status_code == 404

    confirmed = client.post("/api/v1/patient/onboarding/confirm", headers=owner["headers"], json=payload)
    assert confirmed.status_code == 200
    hidden = client.get(
        f"/api/v1/patient/onboarding/report?session_id={owner['session_id']}",
        headers=other["headers"],
    )
    assert hidden.status_code == 404


def test_confirmation_rejects_incomplete_stale_and_changed_duplicates(client: TestClient):
    incomplete = create_ready_session(suffix="owner")
    with SessionLocal() as db:
        session = db.get(PatientOnboardingSession, incomplete["session_id"])
        session.status = "in_progress"
        session.stage = "storytelling"
        db.commit()
    not_ready = client.post(
        "/api/v1/patient/onboarding/confirm",
        headers=incomplete["headers"],
        json=confirmation_payload(client, incomplete),
    )
    assert not_ready.status_code == 409

    identity = create_ready_session(suffix="other")
    payload = confirmation_payload(client, identity)
    payload["expected_updated_at"] = "2000-01-01T00:00:00Z"
    stale = client.post("/api/v1/patient/onboarding/confirm", headers=identity["headers"], json=payload)
    assert stale.status_code == 409

    correct = confirmation_payload(client, identity)
    assert client.post("/api/v1/patient/onboarding/confirm", headers=identity["headers"], json=correct).status_code == 200
    changed_story = PatientStory(symptom_duration=reported("10 أيام")).model_dump(mode="json")
    correct["final_story"] = changed_story
    changed = client.post("/api/v1/patient/onboarding/confirm", headers=identity["headers"], json=correct)
    assert changed.status_code == 409
