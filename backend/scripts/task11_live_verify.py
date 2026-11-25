"""Read-only live verification for the existing Task 11 development records.

The script mints short-lived JWTs for the already-existing visit participants so
it can exercise the real protected API routes without requiring or logging their
passwords. It never prints tokens, identities, medical text, or provider keys.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.security import create_access_token
from app.db.session import SessionLocal
from app.main import app
from app.models import DoctorPatientLink, PatientRecord, RagIndexingJob, User, Visit, VisitEmbedding, VisitStatus


QUESTION = "ما الأعراض وملاحظات الطبيب وتعليمات المتابعة في الزيارة الطبية المعتمدة؟"


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _require(response, expected: int, label: str) -> dict:
    if response.status_code != expected:
        detail = response.json().get("detail", "unavailable") if response.headers.get("content-type", "").startswith("application/json") else "unavailable"
        raise RuntimeError(f"{label} failed status={response.status_code} detail={detail}")
    return response.json()


def main() -> None:
    settings = get_settings()
    if not settings.rag_enabled or not settings.rag_answer_enabled:
        raise SystemExit("RAG and RAG answers must both be enabled")
    if not settings.openrouter_api_key or not settings.groq_api_key:
        raise SystemExit("Both backend provider keys must be configured")

    with SessionLocal() as db:
        visits = db.query(Visit).filter(Visit.status == VisitStatus.APPROVED).all()
        if len(visits) != 1:
            raise SystemExit("Expected exactly one existing approved development visit")
        visit = visits[0]
        patient_record = db.get(PatientRecord, visit.patient_id)
        patient = db.get(User, patient_record.portal_user_id) if patient_record and patient_record.portal_user_id else None
        doctor = db.get(User, visit.doctor_id)
        link = (
            db.query(DoctorPatientLink)
            .filter_by(doctor_id=visit.doctor_id, patient_id=visit.patient_id, is_active=True)
            .first()
        )
        embedding = (
            db.query(VisitEmbedding)
            .filter_by(visit_id=visit.id, patient_id=visit.patient_id, is_active=True)
            .one_or_none()
        )
        job = (
            db.query(RagIndexingJob)
            .filter_by(visit_id=visit.id, patient_id=visit.patient_id)
            .order_by(RagIndexingJob.created_at.desc())
            .first()
        )
        if not patient or not doctor or not link:
            raise SystemExit("Existing approved visit participants are not actively linked")
        if not embedding or len(embedding.embedding) != settings.embedding_dimensions:
            raise SystemExit("Existing approved visit does not have a current 2048-dimensional embedding")
        if not job or job.status != "ready":
            raise SystemExit("Existing approved visit indexing job is not ready")
        visit_id = visit.id
        patient_id = patient_record.id
        patient_user_id = patient.id
        doctor_id = doctor.id
        patient_role = patient.role.value
        doctor_role = doctor.role.value

    patient_token = create_access_token(patient_user_id, patient_role)
    doctor_token = create_access_token(doctor_id, doctor_role)
    print("SHORT_LIVED_TEST_TOKENS_CREATED=True")
    print("DOCTOR_LINK_ACTIVE=True")

    with TestClient(app) as client:
        search = _require(
            client.post(
                "/api/v1/patient/assistant/search",
                headers=_bearer(patient_token),
                json={"question": QUESTION, "top_k": 3},
            ),
            200,
            "Patient semantic retrieval",
        )
        if not search["results"]:
            raise RuntimeError("Patient semantic retrieval returned no approved evidence")
        top = search["results"][0]
        print("QUERY_EMBEDDING_AND_RETRIEVAL=True")
        print(f"RETRIEVAL_SIMILARITY={float(top['similarity']):.6f}")
        print(f"RETRIEVED_VISIT_MATCH={top['visit_id'] == str(visit_id)}")

        patient_answer = _require(
            client.post(
                "/api/v1/patient/assistant/answer",
                headers=_bearer(patient_token),
                json={"question": QUESTION},
            ),
            200,
            "Patient grounded answer",
        )
        patient_sources = set(patient_answer["source_visit_ids"])
        print("PATIENT_ANSWER_API=200")
        print(f"PATIENT_ANSWER_ABSTAINED={patient_answer['abstained']}")
        print(f"PATIENT_ANSWER_MODEL_MATCH={patient_answer['model'] == settings.rag_answer_model}")
        print(f"PATIENT_SOURCE_VALID={patient_sources == {str(visit_id)}}")
        print(f"PATIENT_ANSWER_LENGTH={len(patient_answer['answer'])}")

        doctor_answer = _require(
            client.post(
                f"/api/v1/doctor/patients/{patient_id}/assistant/answer",
                headers=_bearer(doctor_token),
                json={"question": QUESTION},
            ),
            200,
            "Doctor grounded answer",
        )
        doctor_sources = set(doctor_answer["source_visit_ids"])
        print("DOCTOR_ANSWER_API=200")
        print(f"DOCTOR_ANSWER_ABSTAINED={doctor_answer['abstained']}")
        print(f"DOCTOR_SOURCE_VALID={doctor_sources == {str(visit_id)}}")

        forbidden = client.post(
            f"/api/v1/doctor/patients/{patient_id}/assistant/answer",
            headers=_bearer(patient_token),
            json={"question": QUESTION},
        )
        invalid = client.post(
            "/api/v1/patient/assistant/answer",
            headers=_bearer("invalid-token"),
            json={"question": QUESTION},
        )
        print(f"PATIENT_CANNOT_USE_DOCTOR_ROUTE={forbidden.status_code == 403}")
        print(f"INVALID_JWT_REJECTED={invalid.status_code == 401}")

    checks = (
        top["visit_id"] == str(visit_id),
        patient_answer["abstained"] is False,
        patient_answer["model"] == settings.rag_answer_model,
        patient_sources == {str(visit_id)},
        doctor_answer["abstained"] is False,
        doctor_sources == {str(visit_id)},
        forbidden.status_code == 403,
        invalid.status_code == 401,
    )
    if not all(checks):
        raise RuntimeError("One or more live Task 11 assertions failed")
    print("TASK11_PROVIDER_PIPELINE_VERIFIED=True")


if __name__ == "__main__":
    main()
