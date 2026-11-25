from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi.testclient import TestClient

from app.core.security import hash_password
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.main import app
from app.models import Clinic, ClinicStaffMembership, FollowUpSchedule, PatientRecord, User, UserRole, Visit


client = TestClient(app)
JPEG = b"\xff\xd8\xff\xe0" + b"step1-prescription" * 20


def _login(email: str, password: str) -> str:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _provision_reception() -> tuple[str, str]:
    with SessionLocal() as db:
        clinic = db.query(Clinic).one()
        doctor = db.query(User).filter_by(role=UserRole.DOCTOR).one()
        receptionist = User(
            email="step1-reception@example.com",
            display_name="Reception",
            password_hash=hash_password("Reception123!"),
            role=UserRole.RECEPTIONIST,
        )
        db.add(receptionist); db.flush()
        db.add(ClinicStaffMembership(clinic_id=clinic.id, user_id=receptionist.id))
        db.commit()
        return str(doctor.id), str(receptionist.id)


def _new_visit(token: str, doctor_id: str, **overrides):
    payload = {
        "patient_full_name": "مريض تجريبي للزيارات",
        "patient_phone": "01000000111",
        "patient_age": 20,
        "doctor_id": doctor_id,
        "specialty": "باطنة",
        "chief_complaint": "ألم بالبطن",
        "intake_status": "waiting",
        **overrides,
    }
    return client.post("/api/v1/workflow/visits", json=payload, headers=_headers(token))


def test_reception_creates_patient_reported_visit_and_reuses_record_for_second_visit():
    doctor_id, _ = _provision_reception()
    token = _login("step1-reception@example.com", "Reception123!")
    first = _new_visit(token, doctor_id)
    assert first.status_code == 201, first.text
    first_body = first.json()
    assert first_body["chief_complaint"] == "ألم بالبطن"
    assert first_body["complaint_source"] == "patient_reported_reception"
    second = _new_visit(
        token,
        doctor_id,
        patient_full_name=None,
        patient_phone=None,
        patient_age=None,
        patient_id=first_body["patient_id"],
        chief_complaint="صداع",
    )
    assert second.status_code == 201, second.text
    assert second.json()["patient_id"] == first_body["patient_id"]
    with SessionLocal() as db:
        assert db.query(PatientRecord).count() == 1
        assert db.query(Visit).count() == 2


def test_doctor_patient_visit_list_is_assignment_scoped():
    doctor_id, _ = _provision_reception()
    reception_token = _login("step1-reception@example.com", "Reception123!")
    created = _new_visit(reception_token, doctor_id).json()
    doctor_token = _login("doctor@example.com", "Doctor123!")
    result = client.get("/api/v1/workflow/visits", headers=_headers(doctor_token))
    assert result.status_code == 200
    assert [item["id"] for item in result.json()] == [created["id"]]
    assert result.json()[0]["patient_age"] == 20

    with SessionLocal() as db:
        other_clinic = Clinic(name="Other")
        db.add(other_clinic); db.flush()
        other_doctor = User(email="other-step1@example.com", display_name="Other", password_hash=hash_password("Doctor123!"), role=UserRole.DOCTOR)
        db.add(other_doctor); db.flush()
        db.add(ClinicStaffMembership(clinic_id=other_clinic.id, user_id=other_doctor.id)); db.commit()
    other_token = _login("other-step1@example.com", "Doctor123!")
    assert client.get(f"/api/v1/workflow/visits/{created['id']}", headers=_headers(other_token)).status_code == 404


def test_follow_up_after_five_days_is_upserted_not_duplicated():
    doctor_id, _ = _provision_reception()
    token = _login("step1-reception@example.com", "Reception123!")
    visit = _new_visit(token, doctor_id).json()
    first = client.put(f"/api/v1/workflow/visits/{visit['id']}/follow-up", json={"after_days": 5, "note": "مراجعة"}, headers=_headers(token))
    assert first.status_code == 200, first.text
    second = client.put(f"/api/v1/workflow/visits/{visit['id']}/follow-up", json={"after_days": 5, "note": "مراجعة مؤكدة"}, headers=_headers(token))
    assert second.status_code == 200
    assert second.json()["id"] == first.json()["id"]
    upcoming = client.get("/api/v1/workflow/follow-ups?bucket=upcoming", headers=_headers(token))
    assert [item["id"] for item in upcoming.json()] == [first.json()["id"]]
    with SessionLocal() as db:
        assert db.query(FollowUpSchedule).count() == 1


def test_due_overdue_and_returning_patient_check_in_are_separate_and_idempotent():
    doctor_id, _ = _provision_reception()
    token = _login("step1-reception@example.com", "Reception123!")
    now = datetime.now(timezone.utc)
    old_visit = _new_visit(token, doctor_id, visit_date=(now - timedelta(days=10)).isoformat()).json()
    overdue_date = now - timedelta(days=5)
    overdue = client.put(
        f"/api/v1/workflow/visits/{old_visit['id']}/follow-up",
        json={"scheduled_for": overdue_date.isoformat()},
        headers=_headers(token),
    )
    assert overdue.status_code == 200, overdue.text

    yesterday_visit = _new_visit(
        token,
        doctor_id,
        patient_full_name=None,
        patient_phone=None,
        patient_age=None,
        patient_id=old_visit["patient_id"],
        visit_date=(now - timedelta(days=1)).isoformat(),
        chief_complaint="متابعة أولى",
    ).json()
    due_local = datetime.now().astimezone().replace(hour=12, minute=0, second=0, microsecond=0)
    due = client.put(
        f"/api/v1/workflow/visits/{yesterday_visit['id']}/follow-up",
        json={"scheduled_for": due_local.isoformat()},
        headers=_headers(token),
    )
    assert due.status_code == 200, due.text
    assert len(client.get("/api/v1/workflow/follow-ups?bucket=overdue", headers=_headers(token)).json()) == 1
    assert len(client.get("/api/v1/workflow/follow-ups?bucket=due", headers=_headers(token)).json()) == 1

    before = client.get("/api/v1/workflow/visits?intake_status=waiting", headers=_headers(token)).json()
    assert len(before) == 2
    check_in = client.post(f"/api/v1/workflow/follow-ups/{due.json()['id']}/check-in", json={}, headers=_headers(token))
    assert check_in.status_code == 201, check_in.text
    again = client.post(f"/api/v1/workflow/follow-ups/{due.json()['id']}/check-in", json={}, headers=_headers(token))
    assert again.status_code == 201
    assert again.json()["id"] == check_in.json()["id"]
    with SessionLocal() as db:
        assert db.query(Visit).count() == 3


def test_patient_role_cannot_access_staff_workflow():
    doctor_id, _ = _provision_reception()
    token = _login("step1-reception@example.com", "Reception123!")
    visit = _new_visit(token, doctor_id).json()
    with SessionLocal() as db:
        patient = db.get(PatientRecord, UUID(visit["patient_id"]))
        account = User(email="step1-patient@example.com", display_name="Patient", password_hash=hash_password("Patient123!"), role=UserRole.PATIENT)
        db.add(account); db.flush(); patient.portal_user_id = account.id; db.commit()
    patient_token = _login("step1-patient@example.com", "Patient123!")
    assert client.get("/api/v1/workflow/visits", headers=_headers(patient_token)).status_code == 403
    assert client.patch(f"/api/v1/workflow/visits/{visit['id']}", json={"intake_status": "completed"}, headers=_headers(patient_token)).status_code == 403


def test_prescription_upload_is_associated_with_the_selected_visit_and_qr_is_preserved(tmp_path):
    get_settings().upload_dir = str(tmp_path)
    doctor_id, _ = _provision_reception()
    token = _login("step1-reception@example.com", "Reception123!")
    visit = _new_visit(token, doctor_id).json()
    response = client.post(
        "/api/v1/reception/prescriptions",
        headers=_headers(token),
        data={"patient_id": visit["patient_id"], "doctor_id": doctor_id, "visit_id": visit["id"]},
        files={"front_image": ("front.jpg", JPEG, "image/jpeg")},
    )
    assert response.status_code == 201, response.text
    assert response.json()["prescription"]["visitId"] == visit["id"]
    assert response.json()["prescription"]["hasFront"] is True
    assert response.json()["activation"]["token"]
    details = client.get(f"/api/v1/workflow/visits/{visit['id']}", headers=_headers(token)).json()
    assert details["prescriptions"][0]["id"] == response.json()["prescription"]["id"]
