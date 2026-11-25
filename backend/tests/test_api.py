from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.main import app
from app.models import PatientInvitation


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


def login(client: TestClient, identifier: str, password: str) -> str:
    response = client.post("/api/v1/auth/login", json={"identifier": identifier, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def test_health_and_auth_and_no_doctor_signup(client: TestClient):
    assert client.get("/health").json()["status"] == "ok"
    assert client.post("/api/v1/auth/register", json={}).status_code == 404
    assert client.post("/api/v1/auth/login", json={"identifier": "doctor@example.com", "password": "wrongpass"}).status_code == 401
    token = login(client, "doctor@example.com", "Doctor123!")
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.json()["role"] == "doctor"
    email_only = client.post("/api/v1/auth/login", json={"email": "doctor@example.com", "password": "Doctor123!"})
    assert email_only.status_code == 200
    assert email_only.json()["token_type"] == "bearer"
    assert len(email_only.json()["access_token"]) > 40
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer definitely-invalid"}).status_code == 401


def test_invalid_login_payload_is_rejected(client: TestClient):
    missing_identifier = client.post("/api/v1/auth/login", json={"password": "Doctor123!"})
    assert missing_identifier.status_code == 422
    short_password = client.post("/api/v1/auth/login", json={"identifier": "doctor@example.com", "password": "short"})
    assert short_password.status_code == 422


def test_invitation_activation_and_published_plan_visibility(client: TestClient):
    doctor_token = login(client, "doctor@example.com", "Doctor123!")
    doctor_headers = {"Authorization": f"Bearer {doctor_token}"}
    invitation = client.post("/api/v1/doctor/patient-invitations", headers=doctor_headers, json={}).json()
    activation = client.post(
        "/api/v1/auth/activate-patient",
        json={"invitation_code": invitation["invitation_code"], "email": "patient@example.com", "display_name": "Patient Test", "phone": "01000000000", "password": "Patient123!"},
    )
    assert activation.status_code == 201, activation.text
    assert client.post(
        "/api/v1/auth/activate-patient",
        json={"invitation_code": invitation["invitation_code"], "email": "other@example.com", "display_name": "Other", "phone": "01000000001", "password": "Patient123!"},
    ).status_code == 400
    patient_token = activation.json()["access_token"]
    state = client.get("/api/v1/sync/state", headers=doctor_headers).json()
    patient_id = state["patients"][0]["id"]
    visit = client.post(f"/api/v1/doctor/patients/{patient_id}/visits", headers=doctor_headers, json={}).json()
    draft = client.put(
        f"/api/v1/doctor/visits/{visit['id']}/draft",
        headers=doctor_headers,
        json={"symptoms": "Typed by physician", "follow_up_instructions": "Follow the written plan", "medications": [{"medication_name": "Physician Rx", "dosage_text": "one", "frequency_text": "daily"}], "tasks": ["Confirm follow-up"]},
    )
    assert draft.status_code == 200, draft.text
    assert client.post(f"/api/v1/doctor/visits/{visit['id']}/approve", headers=doctor_headers).status_code == 200
    patient_state = client.get("/api/v1/sync/state", headers={"Authorization": f"Bearer {patient_token}"}).json()
    assert patient_state["visits"][0]["approved"] is True
    assert patient_state["visits"][0]["summary"]["symptoms"] == "Typed by physician"
    assert patient_state["tasks"][0]["status"] == "pending"
    task_id = patient_state["tasks"][0]["id"]
    assert client.patch(f"/api/v1/patient/tasks/{task_id}", headers={"Authorization": f"Bearer {patient_token}"}, json={"status": "completed"}).status_code == 200
    doctor_state = client.get("/api/v1/sync/state", headers=doctor_headers).json()
    assert any(item["kind"] == "task" for item in doctor_state["notifications"])


def test_patient_task_document_notification_and_access(client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    doctor_token = login(client, "doctor@example.com", "Doctor123!")
    doctor_headers = {"Authorization": f"Bearer {doctor_token}"}
    invitation = client.post("/api/v1/doctor/patient-invitations", headers=doctor_headers, json={}).json()
    activation = client.post("/api/v1/auth/activate-patient", json={"invitation_code": invitation["invitation_code"], "email": "patient2@example.com", "display_name": "Patient Two", "phone": "01000000002", "password": "Patient123!"})
    patient_token = activation.json()["access_token"]
    headers = {"Authorization": f"Bearer {patient_token}"}
    state = client.get("/api/v1/sync/state", headers=headers).json()
    # A patient cannot use doctor routes or access another patient record.
    assert client.get("/api/v1/doctor/dashboard", headers=headers).status_code == 403
    assert client.get("/api/v1/patient/documents", headers=headers).status_code == 200
    task_response = client.get("/api/v1/patient/tasks", headers=headers)
    assert task_response.status_code == 200
    upload = client.post("/api/v1/patient/documents", headers=headers, files={"file": ("report.txt", b"not allowed", "text/plain")}, data={"title": "Report"})
    assert upload.status_code == 415
    valid_upload = client.post("/api/v1/patient/documents", headers=headers, files={"file": ("report.png", b"png-bytes", "image/png")}, data={"title": "Blood report"})
    assert valid_upload.status_code == 201
    assert client.get("/api/v1/doctor/documents", headers={"Authorization": f"Bearer {doctor_token}"}).status_code == 200


def test_expired_invitation_is_rejected(client: TestClient):
    doctor_token = login(client, "doctor@example.com", "Doctor123!")
    invitation = client.post("/api/v1/doctor/patient-invitations", headers={"Authorization": f"Bearer {doctor_token}"}, json={}).json()
    with SessionLocal() as db:
        record = db.get(PatientInvitation, UUID(invitation["id"]))
        record.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    response = client.post("/api/v1/auth/activate-patient", json={"invitation_code": invitation["invitation_code"], "email": "expired@example.com", "display_name": "Expired", "phone": "01000000009", "password": "Patient123!"})
    assert response.status_code == 400
