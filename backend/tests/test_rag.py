from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.api import rag as rag_api
from app.core.config import Settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models import (
    Appointment,
    AppointmentStatus,
    CarePlan,
    ClinicalNote,
    DoctorPatientLink,
    PatientRecord,
    RagIndexingJob,
    User,
    UserRole,
    Visit,
    VisitEmbedding,
    VisitStatus,
)
from app.services import rag_indexing_service
from app.services.rag_document_service import build_approved_visit_document
from app.services.rag_indexing_service import enqueue_visit_indexing, process_next_job, retry_failed_jobs
from app.services.rag_service import RagPrivacyError, RagRetrievalService


class FakeEmbeddings:
    def __init__(self, document=None, query=None, error: Exception | None = None):
        self.document = document or [1.0] * 2048
        self.query = query or [1.0] * 2048
        self.error = error
        self.document_calls = 0
        self.query_calls = 0

    async def generate_document_embedding(self, _text: str):
        self.document_calls += 1
        if self.error:
            raise self.error
        return self.document

    async def generate_query_embedding(self, _text: str):
        self.query_calls += 1
        if self.error:
            raise self.error
        return self.query


def rag_settings() -> Settings:
    return Settings(
        rag_enabled=True,
        openrouter_api_key="test-only-key",
        openrouter_embedding_model="nvidia/nemotron-3.5-embed-1b:free",
        embedding_dimensions=2048,
    )


@pytest.fixture
def client():
    with TestClient(app) as value:
        yield value
    app.dependency_overrides.clear()


def login(client: TestClient, email: str, password: str) -> str:
    response = client.post("/api/v1/auth/login", json={"identifier": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def activate_patient(client: TestClient, doctor_headers: dict, email: str, phone: str) -> str:
    invitation = client.post("/api/v1/doctor/patient-invitations", headers=doctor_headers, json={}).json()
    activation = client.post(
        "/api/v1/auth/activate-patient",
        json={
            "invitation_code": invitation["invitation_code"],
            "email": email,
            "display_name": "Synthetic Patient",
            "phone": phone,
            "password": "Patient123!",
        },
    )
    assert activation.status_code == 201, activation.text
    return activation.json()["access_token"]


def approve_synthetic_visit(client: TestClient, doctor_headers: dict, patient_id: str) -> str:
    visit_id = client.post(f"/api/v1/doctor/patients/{patient_id}/visits", headers=doctor_headers, json={}).json()["id"]
    draft = client.put(
        f"/api/v1/doctor/visits/{visit_id}/draft",
        headers=doctor_headers,
        json={
            "symptoms": "صداع صناعي للاختبار فقط",
            "physician_notes": "قياس ضغط الدم",
            "follow_up_instructions": "مراجعة بعد ثلاثة أيام",
            "medications": [],
            "tasks": ["تحليل صورة دم كاملة"],
        },
    )
    assert draft.status_code == 200, draft.text
    with SessionLocal() as db:
        assert db.query(RagIndexingJob).count() == 0
    approval = client.post(f"/api/v1/doctor/visits/{visit_id}/approve", headers=doctor_headers)
    assert approval.status_code == 200, approval.text
    return visit_id


def test_approved_document_labels_date_reason_and_prescription_provenance(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    config = rag_settings()
    monkeypatch.setattr(rag_indexing_service, "get_settings", lambda: config)
    doctor_headers = {"Authorization": f"Bearer {login(client, 'doctor@example.com', 'Doctor123!')}"}
    activate_patient(client, doctor_headers, "document-patient@example.com", "01010101010")
    state = client.get("/api/v1/sync/state", headers=doctor_headers).json()
    patient_id = state["patients"][0]["id"]
    visit_id = approve_synthetic_visit(client, doctor_headers, patient_id)

    with SessionLocal() as db:
        visit = db.get(Visit, UUID(visit_id))
        appointment = Appointment(
            doctor_id=visit.doctor_id,
            patient_id=visit.patient_id,
            starts_at=datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc),
            status=AppointmentStatus.COMPLETED,
            reason="مراجعة الدوخة",
        )
        db.add(appointment)
        db.flush()
        visit.appointment_id = appointment.id
        db.get(ClinicalNote, visit.id).previous_medications = "دواء ذكر المريض أنه تناوله"
        db.flush()

        document = build_approved_visit_document(db, visit.id, config)

    assert "تاريخ الزيارة:" in document.content
    assert "سبب الزيارة المسجل: مراجعة الدوخة" in document.content
    assert "الأدوية السابقة التي ذكرها المريض: دواء ذكر المريض أنه تناوله" in document.content
    assert "لا توجد وصفة دوائية منظمة ومعتمدة مسجلة لهذه الزيارة" in document.content


@pytest.mark.anyio
async def test_approval_job_indexing_and_patient_retrieval(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    config = rag_settings()
    monkeypatch.setattr(rag_indexing_service, "get_settings", lambda: config)
    doctor_token = login(client, "doctor@example.com", "Doctor123!")
    doctor_headers = {"Authorization": f"Bearer {doctor_token}"}
    patient_token = activate_patient(client, doctor_headers, "rag-patient@example.com", "01011111111")
    doctor_state = client.get("/api/v1/sync/state", headers=doctor_headers).json()
    patient_id = doctor_state["patients"][0]["id"]
    visit_id = approve_synthetic_visit(client, doctor_headers, patient_id)

    with SessionLocal() as db:
        jobs = db.query(RagIndexingJob).all()
        assert len(jobs) == 1
        assert jobs[0].status == "pending"
        assert jobs[0].patient_id == db.get(Visit, jobs[0].visit_id).patient_id

    provider = FakeEmbeddings()
    assert await process_next_job(provider, config) is True
    with SessionLocal() as db:
        stored = db.query(VisitEmbedding).one()
        assert str(stored.visit_id) == visit_id
        assert len(stored.embedding) == 2048
        assert db.query(RagIndexingJob).one().status == "ready"

    app.dependency_overrides[rag_api.get_rag_service] = lambda: RagRetrievalService(config, provider)
    response = client.post(
        "/api/v1/patient/assistant/search",
        headers={"Authorization": f"Bearer {patient_token}"},
        json={"question": "ما التحاليل المطلوبة؟", "top_k": 3},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["retrieval_only"] is True
    assert len(payload["results"]) == 1
    assert payload["results"][0]["visit_id"] == visit_id
    assert "تحليل صورة دم كاملة" in payload["results"][0]["content"]
    assert provider.query_calls == 1

    repeated = client.post(f"/api/v1/doctor/visits/{visit_id}/approve", headers=doctor_headers)
    assert repeated.status_code == 409
    with SessionLocal() as db:
        assert db.query(RagIndexingJob).count() == 1


@pytest.mark.anyio
async def test_provider_failure_is_recoverable_and_does_not_undo_approval(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    config = rag_settings()
    monkeypatch.setattr(rag_indexing_service, "get_settings", lambda: config)
    doctor_headers = {"Authorization": f"Bearer {login(client, 'doctor@example.com', 'Doctor123!')}"}
    activate_patient(client, doctor_headers, "failure@example.com", "01022222222")
    patient_id = client.get("/api/v1/sync/state", headers=doctor_headers).json()["patients"][0]["id"]
    visit_id = approve_synthetic_visit(client, doctor_headers, patient_id)

    assert await process_next_job(FakeEmbeddings(error=RuntimeError("provider unavailable")), config) is True
    with SessionLocal() as db:
        assert db.get(Visit, UUID(visit_id)).status == VisitStatus.APPROVED
        assert db.query(RagIndexingJob).one().status == "failed"
        assert db.query(VisitEmbedding).count() == 0
        assert retry_failed_jobs(db, config) == 1
        db.commit()
        assert db.query(RagIndexingJob).one().status == "pending"


@pytest.mark.anyio
async def test_patient_isolation_model_filter_top_k_and_stale_version(client: TestClient):
    config = rag_settings()
    with SessionLocal() as db:
        patient = User(email="isolation@example.com", display_name="Synthetic One", password_hash=hash_password("Patient123!"), role=UserRole.PATIENT)
        other = User(email="other-rag@example.com", display_name="Synthetic Two", password_hash=hash_password("Patient123!"), role=UserRole.PATIENT)
        db.add_all([patient, other])
        db.flush()
        db.add_all([
            PatientRecord(id=patient.id, full_name=patient.display_name, portal_user_id=patient.id),
            PatientRecord(id=other.id, full_name=other.display_name, portal_user_id=other.id),
        ])
        db.flush()
        records = []
        for owner, vector, version, model in (
            (patient, [1.0] * 2048, 1, config.openrouter_embedding_model),
            (patient, [-1.0] * 2048, 1, config.openrouter_embedding_model),
            (other, [1.0] * 2048, 1, config.openrouter_embedding_model),
            (patient, [1.0] * 2048, 1, "other-model"),
        ):
            visit = Visit(doctor_id=uuid4(), patient_id=owner.id, is_synthetic=True, status=VisitStatus.APPROVED)
            db.add(visit)
            db.flush()
            db.add(CarePlan(visit_id=visit.id, patient_id=owner.id, doctor_id=visit.doctor_id, status="approved", version=version))
            db.add(ClinicalNote(visit_id=visit.id, symptoms="synthetic"))
            record = VisitEmbedding(
                visit_id=visit.id,
                patient_id=owner.id,
                content=f"record-{len(records)}",
                content_sha256=str(len(records)).zfill(64),
                embedding_model=model,
                embedding=vector,
                source_version=version,
            )
            db.add(record)
            records.append(record)
        db.commit()
        patient_id = patient.id

    provider = FakeEmbeddings(query=[1.0] * 2048)
    with SessionLocal() as db:
        results = await RagRetrievalService(config, provider).search_patient_history(db, patient_id, "question", top_k=1)
        assert len(results) == 1
        assert results[0]["content"] == "record-0"
        plan = db.query(CarePlan).filter_by(visit_id=records[0].visit_id).one()
        plan.version = 2
        db.commit()
        results_after_version_change = await RagRetrievalService(config, provider).search_patient_history(db, patient_id, "question", top_k=10)
        assert all(item["content"] != "record-0" for item in results_after_version_change)


@pytest.mark.anyio
async def test_authorized_development_mode_includes_existing_non_synthetic_record():
    config = Settings(
        careloop_environment="development",
        rag_enabled=True,
        rag_allow_authorized_development_data=True,
        openrouter_api_key="test-only-key",
        openrouter_embedding_model="nvidia/nemotron-3.5-embed-1b:free",
        embedding_dimensions=2048,
    )
    with SessionLocal() as db:
        doctor = db.query(User).filter_by(email="doctor@example.com").one()
        patient = User(
            email="authorized.dev@careloop-health.com",
            display_name="Authorized Development Patient",
            password_hash=hash_password("Patient123!"),
            role=UserRole.PATIENT,
        )
        db.add(patient)
        db.flush()
        db.add(PatientRecord(id=patient.id, full_name=patient.display_name, portal_user_id=patient.id))
        db.flush()
        visit = Visit(
            doctor_id=doctor.id,
            patient_id=patient.id,
            is_synthetic=False,
            status=VisitStatus.APPROVED,
        )
        db.add(visit)
        db.flush()
        db.add(CarePlan(
            visit_id=visit.id,
            patient_id=patient.id,
            doctor_id=doctor.id,
            status="approved",
            version=1,
        ))
        db.add(VisitEmbedding(
            visit_id=visit.id,
            patient_id=patient.id,
            content="authorized-development-record",
            content_sha256="a" * 64,
            embedding_model=config.openrouter_embedding_model,
            embedding=[1.0] * 2048,
            source_version=1,
        ))
        db.commit()
        patient_id = patient.id

    with SessionLocal() as db:
        results = await RagRetrievalService(config, FakeEmbeddings(query=[1.0] * 2048)).search_patient_history(
            db, patient_id, "question", top_k=3
        )
    assert len(results) == 1
    assert results[0]["content"] == "authorized-development-record"

    production_config = config.model_copy(update={"careloop_environment": "production"})
    with SessionLocal() as db, pytest.raises(RagPrivacyError, match="authorization"):
        await RagRetrievalService(production_config, FakeEmbeddings()).search_patient_history(
            db, patient_id, "question", top_k=3
        )


@pytest.mark.anyio
async def test_older_job_cannot_overwrite_newer_approved_version(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    config = rag_settings()
    monkeypatch.setattr(rag_indexing_service, "get_settings", lambda: config)
    doctor_headers = {"Authorization": f"Bearer {login(client, 'doctor@example.com', 'Doctor123!')}"}
    activate_patient(client, doctor_headers, "versioned@example.com", "01044444444")
    patient_id = client.get("/api/v1/sync/state", headers=doctor_headers).json()["patients"][0]["id"]
    visit_id = approve_synthetic_visit(client, doctor_headers, patient_id)

    with SessionLocal() as db:
        visit = db.get(Visit, UUID(visit_id))
        plan = db.query(CarePlan).filter_by(visit_id=visit.id).one()
        note = db.get(ClinicalNote, visit.id)
        first_document = build_approved_visit_document(db, visit.id, config)
        assert first_document == build_approved_visit_document(db, visit.id, config)
        plan.version += 1
        note.physician_notes = "نسخة صناعية معتمدة أحدث"
        db.flush()
        enqueue_visit_indexing(db, visit, config)
        db.commit()

    provider = FakeEmbeddings()
    assert await process_next_job(provider, config) is True
    assert provider.document_calls == 0
    assert await process_next_job(provider, config) is True
    assert provider.document_calls == 1
    with SessionLocal() as db:
        jobs = db.query(RagIndexingJob).order_by(RagIndexingJob.source_version).all()
        assert [job.status for job in jobs] == ["superseded", "ready"]
        embedding = db.query(VisitEmbedding).one()
        assert embedding.source_version == 2
        assert "نسخة صناعية معتمدة أحدث" in embedding.content
        db.get(Visit, UUID(visit_id)).status = VisitStatus.DRAFT
        db.commit()
        results = await RagRetrievalService(config, provider).search_patient_history(
            db, UUID(patient_id), "question", top_k=3
        )
        assert results == []


def test_rag_disabled_real_patient_and_doctor_link_permissions(client: TestClient):
    patient_token = activate_patient(
        client,
        {"Authorization": f"Bearer {login(client, 'doctor@example.com', 'Doctor123!')}"},
        "real.patient@careloop-health.com",
        "01033333333",
    )
    response = client.post(
        "/api/v1/patient/assistant/search",
        headers={"Authorization": f"Bearer {patient_token}"},
        json={"question": "سؤالي الطبي", "top_k": 3},
    )
    assert response.status_code == 503

    config = rag_settings()
    provider = FakeEmbeddings()
    app.dependency_overrides[rag_api.get_rag_service] = lambda: RagRetrievalService(config, provider)
    restricted = client.post(
        "/api/v1/patient/assistant/search",
        headers={"Authorization": f"Bearer {patient_token}"},
        json={"question": "سؤالي الطبي", "top_k": 3},
    )
    assert restricted.status_code == 403
    assert provider.query_calls == 0

    with SessionLocal() as db:
        second_doctor = User(email="doctor2@example.com", display_name="Doctor Two", password_hash=hash_password("Doctor123!"), role=UserRole.DOCTOR)
        db.add(second_doctor)
        db.commit()
        patient = db.query(User).filter_by(email="real.patient@careloop-health.com").one()
        patient_id = patient.id
    second_token = login(client, "doctor2@example.com", "Doctor123!")
    denied = client.post(
        f"/api/v1/doctor/patients/{patient_id}/assistant/search",
        headers={"Authorization": f"Bearer {second_token}"},
        json={"question": "سؤال", "top_k": 3},
    )
    assert denied.status_code == 404
