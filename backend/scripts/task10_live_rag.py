"""Run the Task 10 RAG workflow against an isolated synthetic staging database.

The command refuses to run unless the environment is explicitly marked as
``synthetic-staging``, RAG is enabled, PostgreSQL is configured, and the caller
confirms that the OpenRouter key was rotated after any prior exposure. It creates
only uniquely named ``@example.com`` accounts and removes only those exact rows
when the run finishes. Credentials, JWTs, source documents, and connection
strings are never printed.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import hmac
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import text

from app.core.config import Settings, get_settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models import DoctorProfile, RagIndexingJob, User, UserRole, Visit, VisitEmbedding
from app.api import rag as rag_api
from app.services.rag_indexing_service import process_next_job
from app.services.rag_service import RagRetrievalService


class SafetyBlock(RuntimeError):
    """Raised before any write or provider call when staging is not proven."""


SYNTHETIC_STAGING_DATABASE_MARKER = "careloop:synthetic-staging"
PRIVATE_BACKUP_ROOT = (Path(__file__).resolve().parents[1] / "backups").resolve()


@dataclass(frozen=True)
class DatabaseIsolationEvidence:
    database_marker: str | None
    patient_accounts: int
    non_synthetic_patient_accounts: int
    visits: int
    non_synthetic_visits: int


@dataclass(frozen=True)
class DatabaseCounts:
    patients: int
    visits: int
    embeddings: int
    jobs: int


class DeterministicLocalEmbeddings:
    """Test double for Neon/pgvector integration; never contacts a provider."""

    def __init__(self, dimensions: int):
        self.vector = [1.0] * dimensions
        self.document_calls = 0
        self.query_calls = 0

    async def generate_document_embedding(self, _text: str) -> list[float]:
        self.document_calls += 1
        return self.vector

    async def generate_query_embedding(self, _text: str) -> list[float]:
        self.query_calls += 1
        return self.vector


def database_fingerprint(settings: Settings) -> str:
    """Return a credential-free identity hash for the configured server/database."""

    parsed = urlsplit(settings.database_url.replace("postgresql+psycopg://", "postgresql://", 1))
    canonical = f"{(parsed.hostname or '').lower()}:{parsed.port or 5432}/{parsed.path.lstrip('/').lower()}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def database_counts() -> DatabaseCounts:
    with SessionLocal() as db:
        return DatabaseCounts(
            patients=db.query(User).filter(User.role == UserRole.PATIENT).count(),
            visits=db.query(Visit).count(),
            embeddings=db.query(VisitEmbedding).count(),
            jobs=db.query(RagIndexingJob).count(),
        )


def verify_backup_manifest(manifest_path: str, expected_fingerprint: str) -> None:
    path = Path(manifest_path).resolve()
    if PRIVATE_BACKUP_ROOT not in path.parents or path.name != "manifest.json":
        raise SafetyBlock("Backup manifest must be inside the private backend/backups directory")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError) as exc:
        raise SafetyBlock("Backup manifest is unavailable or invalid") from exc
    if manifest.get("format") != "careloop-postgresql-copy-v1" or manifest.get("verified") is not True:
        raise SafetyBlock("Backup manifest is not a verified CareLoop backup")
    if not hmac.compare_digest(str(manifest.get("database_fingerprint", "")), expected_fingerprint):
        raise SafetyBlock("Backup belongs to a different database")
    for entry in manifest.get("tables", []):
        target = (path.parent / str(entry.get("file", ""))).resolve()
        if target.parent != path.parent or not target.is_file():
            raise SafetyBlock("Backup table file is missing")
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        if not hmac.compare_digest(digest, str(entry.get("sha256", ""))):
            raise SafetyBlock("Backup file integrity verification failed")
    restore_path = (path.parent / str(manifest.get("restore_file", ""))).resolve()
    if restore_path.parent != path.parent or not restore_path.is_file():
        raise SafetyBlock("Backup restore script is missing")
    restore_digest = hashlib.sha256(restore_path.read_bytes()).hexdigest()
    if not hmac.compare_digest(restore_digest, str(manifest.get("restore_sha256", ""))):
        raise SafetyBlock("Backup restore script integrity verification failed")


def assert_safe_environment(settings: Settings, *, key_rotated: bool, staging_confirmed: bool) -> None:
    if settings.careloop_environment.strip().lower() != "synthetic-staging":
        raise SafetyBlock("CARELOOP_ENVIRONMENT must equal synthetic-staging")
    if not staging_confirmed:
        raise SafetyBlock("Explicit synthetic-staging confirmation is required")
    if not key_rotated:
        raise SafetyBlock("Explicit rotated-key confirmation is required")
    if not settings.normalized_database_url.startswith("postgresql+"):
        raise SafetyBlock("A dedicated PostgreSQL staging database is required")
    if not settings.rag_enabled:
        raise SafetyBlock("RAG_ENABLED must be true in the staging process")
    if not settings.openrouter_api_key:
        raise SafetyBlock("A rotated OpenRouter key is required")
    if settings.embedding_dimensions != 2048:
        raise SafetyBlock("EMBEDDING_DIMENSIONS must equal 2048")
    if settings.openrouter_embedding_model != "nvidia/nemotron-3.5-embed-1b:free":
        raise SafetyBlock("The reviewed Task 10 embedding model must remain configured")


def assert_authorized_development_environment(
    settings: Settings,
    *,
    key_rotated: bool,
    development_confirmed: bool,
    expected_fingerprint: str | None,
    backup_manifest: str | None,
    provider_call_enabled: bool = True,
) -> str:
    if settings.careloop_environment.strip().lower() != "development":
        raise SafetyBlock("Authorized existing-database mode requires CARELOOP_ENVIRONMENT=development")
    if not development_confirmed:
        raise SafetyBlock("Explicit authorized-development-database confirmation is required")
    if provider_call_enabled and not key_rotated:
        raise SafetyBlock("Explicit rotated-key confirmation is required")
    if not settings.normalized_database_url.startswith("postgresql+"):
        raise SafetyBlock("The authorized development database must be PostgreSQL")
    if not settings.rag_enabled:
        raise SafetyBlock("RAG_ENABLED must be true in the authorized test process")
    if provider_call_enabled and not settings.openrouter_api_key:
        raise SafetyBlock("A rotated OpenRouter key is required")
    if settings.embedding_dimensions != 2048:
        raise SafetyBlock("EMBEDDING_DIMENSIONS must equal 2048")
    if settings.openrouter_embedding_model != "nvidia/nemotron-3.5-embed-1b:free":
        raise SafetyBlock("The reviewed Task 10 embedding model must remain configured")
    actual_fingerprint = database_fingerprint(settings)
    if not expected_fingerprint or not hmac.compare_digest(actual_fingerprint, expected_fingerprint):
        raise SafetyBlock("Configured database does not match the explicitly expected fingerprint")
    if not backup_manifest:
        raise SafetyBlock("A verified pre-test backup manifest is required")
    verify_backup_manifest(backup_manifest, actual_fingerprint)
    return actual_fingerprint


def assert_database_isolation(evidence: DatabaseIsolationEvidence) -> None:
    """Require database-side proof and zero non-synthetic clinical identities."""

    if evidence.database_marker != SYNTHETIC_STAGING_DATABASE_MARKER:
        raise SafetyBlock("Database is missing the synthetic-staging database marker")
    if evidence.non_synthetic_patient_accounts:
        raise SafetyBlock("Database contains non-synthetic patient accounts")
    if evidence.non_synthetic_visits:
        raise SafetyBlock("Database contains non-synthetic visits")


def verify_database_isolation() -> DatabaseIsolationEvidence:
    """Read aggregate metadata only; never load an email or clinical document."""

    with SessionLocal() as db:
        marker = db.execute(
            text(
                "SELECT shobj_description(oid, 'pg_database') "
                "FROM pg_database WHERE datname = current_database()"
            )
        ).scalar_one_or_none()
        patient_accounts = db.query(User).filter(User.role == UserRole.PATIENT).count()
        non_synthetic_patient_accounts = (
            db.query(User)
            .filter(User.role == UserRole.PATIENT, ~User.email.ilike("%@example.com"))
            .count()
        )
        visits = db.query(Visit).count()
        non_synthetic_visits = db.query(Visit).filter(Visit.is_synthetic.is_(False)).count()
    evidence = DatabaseIsolationEvidence(
        database_marker=marker,
        patient_accounts=patient_accounts,
        non_synthetic_patient_accounts=non_synthetic_patient_accounts,
        visits=visits,
        non_synthetic_visits=non_synthetic_visits,
    )
    assert_database_isolation(evidence)
    return evidence


def require_status(response, expected: int, label: str) -> dict:
    if response.status_code != expected:
        raise RuntimeError(f"{label} failed with HTTP {response.status_code}")
    return response.json()


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def run_worker_once() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "app.cli.rag_worker", "--once"],
        cwd=os.fspath(os.path.dirname(os.path.dirname(__file__))),
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    safe_lines = [
        line
        for line in (result.stdout + "\n" + result.stderr).splitlines()
        if "Embedding request succeeded" in line or "RAG worker cycle completed" in line
    ]
    for line in safe_lines:
        print(line)
    if result.returncode != 0:
        raise RuntimeError("RAG worker CLI failed; inspect its sanitized local logs")


def create_doctor(email: str, password: str, created_user_ids: list[UUID]) -> UUID:
    with SessionLocal() as db:
        doctor = User(
            email=email,
            display_name="Task 10 Synthetic Doctor",
            password_hash=hash_password(password),
            role=UserRole.DOCTOR,
        )
        db.add(doctor)
        db.flush()
        db.add(DoctorProfile(user_id=doctor.id, specialty="Synthetic staging verification"))
        created_user_ids.append(doctor.id)
        db.commit()
        return doctor.id


def login(client: TestClient, identifier: str, password: str) -> str:
    payload = require_status(
        client.post("/api/v1/auth/login", json={"identifier": identifier, "password": password}),
        200,
        "login",
    )
    return payload["access_token"]


def activate_patient(
    client: TestClient,
    doctor_token: str,
    *,
    email: str,
    display_name: str,
    phone: str,
    password: str,
    created_user_ids: list[UUID],
) -> tuple[UUID, str]:
    invitation = require_status(
        client.post("/api/v1/doctor/patient-invitations", headers=bearer(doctor_token), json={}),
        201,
        "patient invitation",
    )
    activation = require_status(
        client.post(
            "/api/v1/auth/activate-patient",
            json={
                "invitation_code": invitation["invitation_code"],
                "email": email,
                "display_name": display_name,
                "phone": phone,
                "password": password,
            },
        ),
        201,
        "patient activation",
    )
    patient_id = UUID(activation["user"]["id"])
    created_user_ids.append(patient_id)
    return patient_id, activation["access_token"]


def create_and_approve_visit(
    client: TestClient,
    doctor_token: str,
    patient_id: UUID,
    *,
    symptoms: str,
    previous_medications: str,
    physician_notes: str,
    follow_up: str,
    task: str,
) -> UUID:
    headers = bearer(doctor_token)
    visit = require_status(
        client.post(f"/api/v1/doctor/patients/{patient_id}/visits", headers=headers, json={}),
        201,
        "visit creation",
    )
    visit_id = UUID(visit["id"])
    require_status(
        client.put(
            f"/api/v1/doctor/visits/{visit_id}/draft",
            headers=headers,
            json={
                "symptoms": symptoms,
                "previous_medications": previous_medications,
                "physician_notes": physician_notes,
                "follow_up_instructions": follow_up,
                "medications": [],
                "tasks": [task],
            },
        ),
        200,
        "draft persistence",
    )
    require_status(
        client.post(f"/api/v1/doctor/visits/{visit_id}/approve", headers=headers),
        200,
        "visit approval",
    )
    return visit_id


def cleanup(created_user_ids: list[UUID]) -> None:
    if not created_user_ids:
        return
    with SessionLocal() as db:
        # Every ID is generated by this run. FK cascades remove its invitations,
        # links, visits, jobs, and vectors without touching pre-existing rows.
        for user_id in reversed(created_user_ids):
            user = db.get(User, user_id)
            if user is not None:
                db.delete(user)
        db.commit()


def run(
    settings: Settings,
    *,
    authorized_development: bool = False,
    deterministic_local_embeddings: bool = False,
) -> None:
    before = database_counts()
    print(f"BEFORE_PATIENTS={before.patients}")
    print(f"BEFORE_VISITS={before.visits}")
    print(f"BEFORE_EMBEDDINGS={before.embeddings}")
    print(f"BEFORE_RAG_JOBS={before.jobs}")
    if authorized_development:
        print("AUTHORIZED_DEVELOPMENT_DATABASE=True")
    else:
        isolation = verify_database_isolation()
        print("DATABASE_MARKER_VERIFIED=True")
        print(f"EXISTING_SYNTHETIC_PATIENT_ACCOUNTS={isolation.patient_accounts}")
        print(f"EXISTING_SYNTHETIC_VISITS={isolation.visits}")
    suffix = uuid4().hex[:10]
    password = f"Task10-{uuid4().hex}!"
    doctor_email = f"task10.doctor.{suffix}@example.com"
    outsider_email = f"task10.outsider.{suffix}@example.com"
    created_user_ids: list[UUID] = []
    local_provider = DeterministicLocalEmbeddings(settings.embedding_dimensions) if deterministic_local_embeddings else None
    try:
        create_doctor(doctor_email, password, created_user_ids)
        create_doctor(outsider_email, password, created_user_ids)
        with TestClient(app) as client:
            doctor_token = login(client, doctor_email, password)
            outsider_token = login(client, outsider_email, password)
            ahmed_id, ahmed_token = activate_patient(
                client,
                doctor_token,
                email=f"task10.ahmed.{suffix}@example.com",
                display_name="Ahmed Synthetic",
                phone=f"010{int(suffix[:8], 16) % 100000000:08d}",
                password=password,
                created_user_ids=created_user_ids,
            )
            omar_id, omar_token = activate_patient(
                client,
                doctor_token,
                email=f"task10.omar.{suffix}@example.com",
                display_name="Omar Synthetic",
                phone=f"011{int(suffix[-8:], 16) % 100000000:08d}",
                password=password,
                created_user_ids=created_user_ids,
            )

            ahmed_visit = create_and_approve_visit(
                client,
                doctor_token,
                ahmed_id,
                symptoms="صداع ودوخة منذ ثلاثة أيام — بيانات صناعية للاختبار فقط",
                previous_medications="باراسيتامول — ذكره المريض الصناعي",
                physician_notes="التحليل المطلوب: CBC",
                follow_up="متابعة بعد خمسة أيام",
                task="إجراء تحليل CBC",
            )
            omar_visit = create_and_approve_visit(
                client,
                doctor_token,
                omar_id,
                symptoms="سعال صناعي للاختبار فقط",
                previous_medications="لا يوجد",
                physician_notes="زيارة صناعية منفصلة لاختبار العزل",
                follow_up="متابعة عند الحاجة",
                task="تسجيل درجة الحرارة",
            )

            with SessionLocal() as db:
                pending = db.query(RagIndexingJob).filter(
                    RagIndexingJob.visit_id.in_([ahmed_visit, omar_visit]),
                    RagIndexingJob.status == "pending",
                ).count()
                if pending != 2:
                    raise RuntimeError("Approval did not create both pending RAG jobs")
            print("INDEXING_PENDING=2")

            if local_provider:
                print("EMBEDDING_PROVIDER=local_deterministic_test_double")
                print("REAL_PROVIDER_CALLED=False")
                asyncio.run(process_next_job(local_provider, settings))
                asyncio.run(process_next_job(local_provider, settings))
                # A third cycle proves an empty queue does not duplicate vectors.
                if asyncio.run(process_next_job(local_provider, settings)):
                    raise RuntimeError("Unexpected duplicate indexing work was processed")
            else:
                run_worker_once()
                run_worker_once()
                # A third run proves that an empty queue does not duplicate vectors.
                run_worker_once()

            with SessionLocal() as db:
                jobs = db.query(RagIndexingJob).filter(
                    RagIndexingJob.visit_id.in_([ahmed_visit, omar_visit])
                ).all()
                embeddings = db.query(VisitEmbedding).filter(
                    VisitEmbedding.visit_id.in_([ahmed_visit, omar_visit])
                ).all()
                if len(jobs) != 2 or {job.status for job in jobs} != {"ready"}:
                    print("JOB_STATUS_COUNTS=" + ",".join(
                        f"{status}:{sum(job.status == status for job in jobs)}"
                        for status in sorted({job.status for job in jobs})
                    ))
                    safe_errors = sorted({job.error_message for job in jobs if job.error_message})
                    print("JOB_ERROR_CATEGORIES=" + (",".join(safe_errors) if safe_errors else "none"))
                    raise RuntimeError("RAG jobs did not finish ready")
                if len(embeddings) != 2:
                    raise RuntimeError("Expected one embedding per approved visit")
                dimensions = db.execute(
                    text("SELECT vector_dims(embedding) FROM visit_embeddings WHERE visit_id = :visit_id"),
                    {"visit_id": ahmed_visit},
                ).scalar_one()
                if dimensions != 2048:
                    raise RuntimeError("Stored embedding dimension is not 2048")
                ahmed_embedding = next(item for item in embeddings if item.visit_id == ahmed_visit)
                if ahmed_embedding.patient_id != ahmed_id or ahmed_embedding.source_version < 1:
                    raise RuntimeError("Stored embedding ownership/version is invalid")
                required_fragments = ("صداع", "CBC", "متابعة", "مهمة متابعة")
                if not all(fragment in ahmed_embedding.content for fragment in required_fragments):
                    raise RuntimeError("Indexed document is missing required approved synthetic fields")
                print(f"INDEXED_DOCUMENT_LENGTH={len(ahmed_embedding.content)}")
                print(f"INDEXED_DOCUMENT_SHA256={ahmed_embedding.content_sha256}")
            print("INDEXING_FINAL_STATUS=ready")
            print("VECTOR_STORED=True")
            print("VECTOR_DIMENSIONS=2048")
            print("DUPLICATE_VECTOR_COUNT=0")

            question = "الدكتور طلب مني تحليل إيه لما كنت بدوخ؟"
            if local_provider:
                app.dependency_overrides[rag_api.get_rag_service] = lambda: RagRetrievalService(settings, local_provider)
            ahmed_search = require_status(
                client.post(
                    "/api/v1/patient/assistant/search",
                    headers=bearer(ahmed_token),
                    json={"question": question, "top_k": 3},
                ),
                200,
                "Ahmed retrieval",
            )
            omar_search = require_status(
                client.post(
                    "/api/v1/patient/assistant/search",
                    headers=bearer(omar_token),
                    json={"question": question, "top_k": 3},
                ),
                200,
                "Omar retrieval",
            )
            ahmed_ids = {UUID(item["visit_id"]) for item in ahmed_search["results"]}
            omar_ids = {UUID(item["visit_id"]) for item in omar_search["results"]}
            if ahmed_visit not in ahmed_ids or omar_visit in ahmed_ids:
                raise RuntimeError("Ahmed retrieval isolation failed")
            if ahmed_visit in omar_ids:
                raise RuntimeError("Omar retrieval isolation failed")
            top_result = ahmed_search["results"][0]
            print(f"RETRIEVED_VISIT={top_result['visit_id']}")
            print(f"RETRIEVAL_SIMILARITY={float(top_result['similarity']):.6f}")
            print("PATIENT_ISOLATION=True")

            denied = client.post(
                f"/api/v1/doctor/patients/{ahmed_id}/assistant/search",
                headers=bearer(outsider_token),
                json={"question": question, "top_k": 3},
            )
            if denied.status_code != 404:
                raise RuntimeError("Unlinked doctor authorization check failed")

            invalid = client.post(
                "/api/v1/patient/assistant/search",
                headers=bearer("invalid-token"),
                json={"question": question, "top_k": 3},
            )
            now = datetime.now(timezone.utc)
            expired_token = jwt.encode(
                {
                    "sub": str(ahmed_id),
                    "role": "patient",
                    "iat": now - timedelta(minutes=2),
                    "exp": now - timedelta(minutes=1),
                    "jti": str(uuid4()),
                },
                settings.jwt_secret_key,
                algorithm=settings.jwt_algorithm,
            )
            expired = client.post(
                "/api/v1/patient/assistant/search",
                headers=bearer(expired_token),
                json={"question": question, "top_k": 3},
            )
            if invalid.status_code != 401 or expired.status_code != 401:
                raise RuntimeError("Invalid/expired token checks failed")
            print("AUTHORIZATION_CHECKS=True")
            during = database_counts()
            print(f"AFTER_INDEXING_PATIENTS={during.patients}")
            print(f"AFTER_INDEXING_VISITS={during.visits}")
            print(f"AFTER_INDEXING_EMBEDDINGS={during.embeddings}")
            print(f"AFTER_INDEXING_RAG_JOBS={during.jobs}")
            if local_provider:
                if local_provider.document_calls != 2 or local_provider.query_calls != 2:
                    raise RuntimeError("Unexpected deterministic embedding call counts")
                print("TASK10_RESULT=NEON_INTEGRATION_VERIFIED_PROVIDER_BLOCKED")
            else:
                print("TASK10_RESULT=FULLY_VERIFIED")
    finally:
        app.dependency_overrides.pop(rag_api.get_rag_service, None)
        cleanup(created_user_ids)
        print("SYNTHETIC_ROWS_CLEANED=True")
        final = database_counts()
        print(f"FINAL_PATIENTS={final.patients}")
        print(f"FINAL_VISITS={final.visits}")
        print(f"FINAL_EMBEDDINGS={final.embeddings}")
        print(f"FINAL_RAG_JOBS={final.jobs}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run guarded live Task 10 RAG verification.")
    parser.add_argument("--confirm-synthetic-staging", action="store_true")
    parser.add_argument("--confirm-authorized-development-database", action="store_true")
    parser.add_argument("--confirm-key-rotated", action="store_true")
    parser.add_argument("--expected-database-fingerprint")
    parser.add_argument("--backup-manifest")
    parser.add_argument(
        "--local-deterministic-embeddings",
        action="store_true",
        help="Verify API/job/Neon/pgvector/RBAC without contacting OpenRouter.",
    )
    args = parser.parse_args()
    settings = get_settings()
    try:
        if args.confirm_authorized_development_database:
            fingerprint = assert_authorized_development_environment(
                settings,
                key_rotated=args.confirm_key_rotated,
                development_confirmed=True,
                expected_fingerprint=args.expected_database_fingerprint,
                backup_manifest=args.backup_manifest,
                provider_call_enabled=not args.local_deterministic_embeddings,
            )
            print(f"DATABASE_FINGERPRINT_VERIFIED={fingerprint}")
            run(
                settings,
                authorized_development=True,
                deterministic_local_embeddings=args.local_deterministic_embeddings,
            )
        else:
            assert_safe_environment(
                settings,
                key_rotated=args.confirm_key_rotated,
                staging_confirmed=args.confirm_synthetic_staging,
            )
            run(settings)
    except SafetyBlock as exc:
        print(f"TASK10_RESULT=BLOCKED")
        print(f"BLOCKER={exc}")
        raise SystemExit(2) from None
    except Exception as exc:
        print("TASK10_RESULT=FAILED")
        print(f"ERROR_CATEGORY={type(exc).__name__}")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
