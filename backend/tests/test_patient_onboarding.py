from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.security import create_access_token, hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models import (
    CarePlan,
    ClinicalNote,
    DoctorProfile,
    PatientRecord,
    RagIndexingJob,
    User,
    UserRole,
    Visit,
    VisitStatus,
)
from app.services.rag_indexing_service import enqueue_visit_indexing
from tests.test_api import login


@pytest.fixture
def client():
    with TestClient(app) as value:
        yield value


def _approve_manual_visit(client: TestClient, headers: dict[str, str], patient_id: str) -> str:
    created = client.post(
        f"/api/v1/doctor/patients/{patient_id}/visits",
        headers=headers,
        json={"recording_consent": False},
    )
    assert created.status_code == 201, created.text
    visit_id = created.json()["id"]
    draft = client.put(
        f"/api/v1/doctor/visits/{visit_id}/draft",
        headers=headers,
        json={
            "symptoms": "معلومة اختبار صناعية",
            "physician_notes": "ملاحظات كتبها الطبيب",
            "follow_up_instructions": "متابعة يدوية",
            "medications": [],
            "tasks": ["مهمة متابعة صناعية"],
        },
    )
    assert draft.status_code == 200, draft.text
    approved = client.post(f"/api/v1/doctor/visits/{visit_id}/approve", headers=headers)
    assert approved.status_code == 200, approved.text
    return visit_id


def test_doctor_can_create_and_reuse_unactivated_patient_then_activate_later(client: TestClient):
    doctor_token = login(client, "doctor@example.com", "Doctor123!")
    headers = {"Authorization": f"Bearer {doctor_token}"}
    with SessionLocal() as db:
        users_before = db.query(User).count()

    created = client.post(
        "/api/v1/doctor/patients",
        headers=headers,
        json={"full_name": "مريض عيادة تجريبي", "phone": "01098765432"},
    )
    assert created.status_code == 201, created.text
    patient_id = created.json()["id"]
    assert created.json()["portal_user_id"] is None

    with SessionLocal() as db:
        record = db.get(PatientRecord, UUID(patient_id))
        assert record is not None and record.portal_user_id is None
        assert db.query(User).count() == users_before

    doctor_state = client.get("/api/v1/sync/state", headers=headers).json()
    patient_state = next(item for item in doctor_state["patients"] if item["id"] == patient_id)
    assert patient_state["accountStatus"] == "not_activated"

    first_visit = _approve_manual_visit(client, headers, patient_id)
    second_visit = _approve_manual_visit(client, headers, patient_id)
    assert first_visit != second_visit

    duplicate = client.post(
        "/api/v1/doctor/patients",
        headers=headers,
        json={"full_name": "اسم مختلف", "phone": "01098765432"},
    )
    assert duplicate.status_code == 409

    invitation = client.post(
        "/api/v1/doctor/patient-invitations",
        headers=headers,
        json={"patient_id": patient_id, "intended_email": "delayed.activation@example.com"},
    )
    assert invitation.status_code == 201, invitation.text
    code = invitation.json()["invitation_code"]

    wrong_identity = client.post(
        "/api/v1/auth/activate-patient",
        json={
            "invitation_code": code,
            "email": "wrong.person@example.com",
            "display_name": "Wrong Person",
            "phone": "01098765432",
            "password": "Patient123!",
        },
    )
    assert wrong_identity.status_code == 400

    activation = client.post(
        "/api/v1/auth/activate-patient",
        json={
            "invitation_code": code,
            "email": "delayed.activation@example.com",
            "display_name": "اسم لن ينشئ ملفًا جديدًا",
            "phone": "01098765432",
            "password": "Patient123!",
        },
    )
    assert activation.status_code == 201, activation.text
    patient_token = activation.json()["access_token"]

    with SessionLocal() as db:
        records = db.query(PatientRecord).filter_by(phone="01098765432").all()
        assert len(records) == 1
        assert records[0].id == UUID(patient_id)
        assert records[0].portal_user_id == UUID(activation.json()["user"]["id"])
        assert db.query(Visit).filter_by(patient_id=UUID(patient_id)).count() == 2

    activated_state = client.get(
        "/api/v1/sync/state",
        headers={"Authorization": f"Bearer {patient_token}"},
    ).json()
    assert activated_state["active_patient_id"] == patient_id
    assert len(activated_state["visits"]) == 2
    assert all(item["approved"] for item in activated_state["visits"])
    assert client.post(
        "/api/v1/auth/activate-patient",
        json={
            "invitation_code": code,
            "email": "reuse@example.com",
            "display_name": "Reuse",
            "phone": "01011112222",
            "password": "Patient123!",
        },
    ).status_code == 400


def test_unlinked_doctor_cannot_access_account_independent_patient(client: TestClient):
    doctor_token = login(client, "doctor@example.com", "Doctor123!")
    created = client.post(
        "/api/v1/doctor/patients",
        headers={"Authorization": f"Bearer {doctor_token}"},
        json={"full_name": "مريض خاص بطبيب", "phone": None},
    )
    patient_id = created.json()["id"]

    with SessionLocal() as db:
        other = User(
            email="unlinked-doctor@example.com",
            display_name="Unlinked Doctor",
            password_hash=hash_password("Doctor123!"),
            role=UserRole.DOCTOR,
        )
        db.add(other)
        db.flush()
        db.add(DoctorProfile(user_id=other.id, specialty="Testing"))
        db.commit()
        token = create_access_token(other.id, other.role.value)

    denied = client.post(
        f"/api/v1/doctor/patients/{patient_id}/visits",
        headers={"Authorization": f"Bearer {token}"},
        json={"recording_consent": False},
    )
    assert denied.status_code == 404


def test_unactivated_approved_visit_can_enqueue_rag_job_in_authorized_development():
    config = Settings(
        careloop_environment="development",
        rag_enabled=True,
        rag_allow_authorized_development_data=True,
        openrouter_api_key="test-only-key",
    )
    with SessionLocal() as db:
        doctor = db.query(User).filter_by(email="doctor@example.com").one()
        patient = PatientRecord(full_name="Unactivated RAG Patient", created_by_doctor_id=doctor.id)
        db.add(patient)
        db.flush()
        visit = Visit(doctor_id=doctor.id, patient_id=patient.id, status=VisitStatus.APPROVED)
        db.add(visit)
        db.flush()
        db.add(ClinicalNote(visit_id=visit.id, symptoms="synthetic approved symptom"))
        db.add(CarePlan(visit_id=visit.id, patient_id=patient.id, doctor_id=doctor.id, status="approved", version=1))
        db.flush()
        job = enqueue_visit_indexing(db, visit, config)
        db.commit()
        assert job is not None
        assert db.query(RagIndexingJob).filter_by(visit_id=visit.id).one().patient_id == patient.id
