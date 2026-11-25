from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models import (
    Clinic,
    ClinicStaffMembership,
    PatientActivationToken,
    PatientRecord,
    Prescription,
    PrescriptionImage,
    User,
    UserRole,
)

client = TestClient(app)
JPEG = b"\xff\xd8\xff\xe0" + b"careloop-prescription" * 20
PNG = b"\x89PNG\r\n\x1a\n" + b"careloop-prescription" * 20


def _provision_receptionist() -> tuple[User, User]:
    with SessionLocal() as db:
        clinic = db.query(Clinic).one()
        doctor = db.query(User).filter_by(role=UserRole.DOCTOR).one()
        receptionist = User(
            email="reception@example.com",
            display_name="Reception Test",
            password_hash=hash_password("Reception123!"),
            role=UserRole.RECEPTIONIST,
        )
        db.add(receptionist)
        db.flush()
        db.add(ClinicStaffMembership(clinic_id=clinic.id, user_id=receptionist.id))
        db.commit()
        db.refresh(receptionist)
        db.refresh(doctor)
        return receptionist, doctor


def _login(email: str, password: str) -> str:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def _save(token: str, doctor_id, **data):
    fields = {"patient_name": "مريض روشتة تجريبي", "patient_age": "34", "doctor_id": str(doctor_id), **data}
    return client.post(
        "/api/v1/reception/prescriptions",
        headers={"Authorization": f"Bearer {token}"},
        data=fields,
        files={"front_image": ("front.jpg", JPEG, "image/jpeg")},
    )


def test_receptionist_saves_front_only_without_ocr_and_gets_qr(tmp_path):
    get_settings().upload_dir = str(tmp_path)
    _, doctor = _provision_receptionist()
    token = _login("reception@example.com", "Reception123!")
    response = _save(token, doctor.id)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["prescription"]["ocrStatus"] == "not_started"
    assert body["prescription"]["hasFront"] is True
    assert body["prescription"]["hasBack"] is False
    assert body["activation"]["token"] not in body["patient"]["full_name"]
    with SessionLocal() as db:
        assert db.query(PatientRecord).count() == 1
        assert db.query(Prescription).count() == 1
        assert db.query(PrescriptionImage).count() == 1
        activation = db.query(PatientActivationToken).one()
        assert activation.token_hash != body["activation"]["token"]


def test_front_back_and_existing_patient_do_not_duplicate_record(tmp_path):
    get_settings().upload_dir = str(tmp_path)
    _, doctor = _provision_receptionist()
    token = _login("reception@example.com", "Reception123!")
    first = _save(token, doctor.id)
    patient_id = first.json()["patient"]["id"]
    second = client.post(
        "/api/v1/reception/prescriptions",
        headers={"Authorization": f"Bearer {token}"},
        data={"patient_id": patient_id, "doctor_id": str(doctor.id)},
        files={"front_image": ("front.jpg", JPEG, "image/jpeg"), "back_image": ("back.png", PNG, "image/png")},
    )
    assert second.status_code == 201, second.text
    assert second.json()["prescription"]["hasBack"] is True
    with SessionLocal() as db:
        assert db.query(PatientRecord).count() == 1
        assert db.query(Prescription).count() == 2
        assert db.query(PrescriptionImage).count() == 3


def test_qr_activation_links_existing_record_and_regular_login_keeps_prescriptions(tmp_path):
    get_settings().upload_dir = str(tmp_path)
    _, doctor = _provision_receptionist()
    reception_token = _login("reception@example.com", "Reception123!")
    saved = _save(reception_token, doctor.id).json()
    raw = saved["activation"]["token"]
    preview = client.post("/api/v1/auth/activation/validate", json={"token": raw})
    assert preview.status_code == 200
    assert preview.json()["patient_name"] == "مريض روشتة تجريبي"
    activated = client.post("/api/v1/auth/activate-qr", json={"token": raw, "email": "rx-patient@example.com", "password": "Patient123!"})
    assert activated.status_code == 201, activated.text
    patient_token = activated.json()["access_token"]
    state = client.get("/api/v1/sync/state", headers={"Authorization": f"Bearer {patient_token}"})
    assert state.status_code == 200
    assert len(state.json()["prescriptions"]) == 1
    relogin = _login("rx-patient@example.com", "Patient123!")
    assert client.get("/api/v1/patient/prescriptions", headers={"Authorization": f"Bearer {relogin}"}).json()[0]["id"] == saved["prescription"]["id"]
    assert client.post("/api/v1/auth/activate-qr", json={"token": raw, "email": "again@example.com", "password": "Patient123!"}).status_code == 400


def test_qr_invalid_expired_revoked_and_activated_record_are_rejected(tmp_path):
    get_settings().upload_dir = str(tmp_path)
    _, doctor = _provision_receptionist()
    reception_token = _login("reception@example.com", "Reception123!")
    saved = _save(reception_token, doctor.id).json()
    patient_id = saved["patient"]["id"]
    assert client.post("/api/v1/auth/activation/validate", json={"token": "x" * 43}).status_code == 400
    with SessionLocal() as db:
        token = db.query(PatientActivationToken).one()
        token.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    assert client.post("/api/v1/auth/activation/validate", json={"token": saved["activation"]["token"]}).status_code == 400
    reissued = client.post(f"/api/v1/reception/patients/{patient_id}/activation", headers={"Authorization": f"Bearer {reception_token}"})
    assert reissued.status_code == 200
    raw = reissued.json()["token"]
    revoked = client.post(f"/api/v1/reception/patients/{patient_id}/activation/revoke", headers={"Authorization": f"Bearer {reception_token}"})
    assert revoked.status_code == 204
    assert client.post("/api/v1/auth/activation/validate", json={"token": raw}).status_code == 400


def test_prescription_image_authorization_for_patient_and_doctor(tmp_path):
    get_settings().upload_dir = str(tmp_path)
    _, doctor = _provision_receptionist()
    reception_token = _login("reception@example.com", "Reception123!")
    saved = _save(reception_token, doctor.id).json()
    prescription_id = saved["prescription"]["id"]
    patient = client.post("/api/v1/auth/activate-qr", json={"token": saved["activation"]["token"], "email": "owner@example.com", "password": "Patient123!"}).json()
    owner_headers = {"Authorization": f"Bearer {patient['access_token']}"}
    assert client.get(f"/api/v1/prescriptions/{prescription_id}/images/front", headers=owner_headers).status_code == 200
    doctor_token = _login("doctor@example.com", "Doctor123!")
    assert client.get(f"/api/v1/prescriptions/{prescription_id}/images/front", headers={"Authorization": f"Bearer {doctor_token}"}).status_code == 200
    with SessionLocal() as db:
        stranger = User(email="stranger@example.com", display_name="Stranger", password_hash=hash_password("Doctor123!"), role=UserRole.DOCTOR)
        db.add(stranger); db.commit()
    stranger_token = _login("stranger@example.com", "Doctor123!")
    assert client.get(f"/api/v1/prescriptions/{prescription_id}/images/front", headers={"Authorization": f"Bearer {stranger_token}"}).status_code == 404


def test_receptionist_is_limited_to_own_clinic_search(tmp_path):
    get_settings().upload_dir = str(tmp_path)
    receptionist, doctor = _provision_receptionist()
    token = _login("reception@example.com", "Reception123!")
    own = _save(token, doctor.id).json()["patient"]["id"]
    with SessionLocal() as db:
        other_clinic = Clinic(name="Other Clinic")
        db.add(other_clinic); db.flush()
        other = PatientRecord(clinic_id=other_clinic.id, full_name="مريض عيادة أخرى")
        db.add(other); db.commit()
    results = client.get("/api/v1/reception/patients", headers={"Authorization": f"Bearer {token}"}).json()
    assert [item["id"] for item in results] == [own]


def test_concurrent_qr_redemption_creates_only_one_account(tmp_path):
    get_settings().upload_dir = str(tmp_path)
    _, doctor = _provision_receptionist()
    reception_token = _login("reception@example.com", "Reception123!")
    raw = _save(reception_token, doctor.id).json()["activation"]["token"]

    def redeem(index: int) -> int:
        with TestClient(app) as parallel_client:
            return parallel_client.post(
                "/api/v1/auth/activate-qr",
                json={"token": raw, "email": f"parallel-{index}@example.com", "password": "Patient123!"},
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(redeem, [1, 2]))
    assert statuses[0] == 201
    assert statuses[1] in {400, 409}
    with SessionLocal() as db:
        record = db.query(PatientRecord).one()
        assert record.portal_user_id is not None
        assert db.query(User).filter(User.role == UserRole.PATIENT).count() == 1


def test_activation_validation_is_rate_limited():
    from app.api.auth import _activation_attempts

    _activation_attempts.clear()
    statuses = [client.post("/api/v1/auth/activation/validate", json={"token": "z" * 43}).status_code for _ in range(21)]
    assert statuses[-1] == 429
    _activation_attempts.clear()
