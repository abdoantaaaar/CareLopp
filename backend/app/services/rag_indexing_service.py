from __future__ import annotations

from datetime import datetime, timedelta, timezone
from hashlib import sha256
from uuid import UUID

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import SessionLocal
from app.models import CarePlan, PatientRecord, RagIndexingJob, User, Visit, VisitEmbedding, VisitStatus
from app.services.embedding_service import EmbeddingProvider, OpenRouterEmbeddingService
from app.services.rag_access_policy import visit_allowed_for_rag
from app.services.rag_document_service import RagDocumentError, build_approved_visit_document


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _visit_allowed(db: Session, visit: Visit, settings: Settings) -> bool:
    patient = db.get(PatientRecord, visit.patient_id)
    portal_user = db.get(User, patient.portal_user_id) if patient and patient.portal_user_id else None
    return visit_allowed_for_rag(settings, patient, visit, portal_user)


def enqueue_visit_indexing(db: Session, visit: Visit, settings: Settings | None = None) -> RagIndexingJob | None:
    config = settings or get_settings()
    if not config.rag_enabled or visit.status != VisitStatus.APPROVED or not _visit_allowed(db, visit, config):
        return None
    try:
        document = build_approved_visit_document(db, visit.id, config)
    except RagDocumentError:
        plan = db.query(CarePlan).filter_by(visit_id=visit.id).first()
        source_version = plan.version if plan else 0
        error_hash = sha256(f"{visit.id}:{source_version}:document-error".encode()).hexdigest()
        existing_error = (
            db.query(RagIndexingJob)
            .filter_by(
                visit_id=visit.id,
                embedding_model=config.openrouter_embedding_model,
                source_version=source_version,
                content_sha256=error_hash,
            )
            .first()
        )
        if existing_error:
            return existing_error
        failed_job = RagIndexingJob(
            visit_id=visit.id,
            patient_id=visit.patient_id,
            embedding_model=config.openrouter_embedding_model,
            source_version=source_version,
            content_sha256=error_hash,
            status="failed",
            error_message="RagDocumentError",
        )
        db.add(failed_job)
        return failed_job
    existing = (
        db.query(RagIndexingJob)
        .filter_by(
            visit_id=visit.id,
            embedding_model=config.openrouter_embedding_model,
            source_version=document.source_version,
            content_sha256=document.content_sha256,
        )
        .first()
    )
    if existing:
        return existing
    job = RagIndexingJob(
        visit_id=visit.id,
        patient_id=visit.patient_id,
        embedding_model=config.openrouter_embedding_model,
        source_version=document.source_version,
        content_sha256=document.content_sha256,
        status="pending",
    )
    db.add(job)
    return job


def retry_failed_jobs(db: Session, settings: Settings | None = None) -> int:
    config = settings or get_settings()
    jobs = (
        db.query(RagIndexingJob)
        .filter(RagIndexingJob.status == "failed", RagIndexingJob.attempts < config.rag_worker_max_attempts)
        .all()
    )
    now = _utcnow()
    for job in jobs:
        job.status = "pending"
        job.error_message = None
        job.available_at = now
        job.locked_at = None
    return len(jobs)


def _claim_job(settings: Settings) -> UUID | None:
    now = _utcnow()
    stale_lock = now - timedelta(minutes=10)
    with SessionLocal() as db:
        job = (
            db.query(RagIndexingJob)
            .filter(
                RagIndexingJob.attempts < settings.rag_worker_max_attempts,
                or_(
                    (RagIndexingJob.status == "pending") & (RagIndexingJob.available_at <= now),
                    (RagIndexingJob.status == "processing") & (RagIndexingJob.locked_at < stale_lock),
                ),
            )
            .order_by(RagIndexingJob.created_at)
            .with_for_update(skip_locked=True)
            .first()
        )
        if not job:
            return None
        job.status = "processing"
        job.attempts += 1
        job.locked_at = now
        job.error_message = None
        job_id = job.id
        db.commit()
        return job_id


def _mark_job(job_id: UUID, status: str, error: str | None = None) -> None:
    with SessionLocal() as db:
        job = db.get(RagIndexingJob, job_id)
        if job:
            job.status = status
            job.error_message = error[:255] if error else None
            job.locked_at = None
            db.commit()


async def process_next_job(
    embedding_provider: EmbeddingProvider | None = None,
    settings: Settings | None = None,
) -> bool:
    config = settings or get_settings()
    if not config.rag_enabled:
        return False
    job_id = _claim_job(config)
    if not job_id:
        return False

    try:
        with SessionLocal() as db:
            job = db.get(RagIndexingJob, job_id)
            visit = db.get(Visit, job.visit_id) if job else None
            if not job or not visit or not _visit_allowed(db, visit, config):
                if job:
                    job.status = "superseded"
                    job.error_message = "RAG data authorization no longer satisfied"
                    job.locked_at = None
                    db.commit()
                return True
            document = build_approved_visit_document(db, job.visit_id, config)
            if (
                document.source_version != job.source_version
                or document.content_sha256 != job.content_sha256
                or job.embedding_model != config.openrouter_embedding_model
            ):
                job.status = "superseded"
                job.error_message = "A newer approved source exists"
                job.locked_at = None
                db.commit()
                return True

        provider = embedding_provider or OpenRouterEmbeddingService(config)
        vector = await provider.generate_document_embedding(document.content)

        with SessionLocal() as db:
            job = db.get(RagIndexingJob, job_id)
            visit = db.get(Visit, document.visit_id)
            if not job or not visit or visit.status != VisitStatus.APPROVED or not _visit_allowed(db, visit, config):
                if job:
                    job.status = "superseded"
                    job.error_message = "Visit is no longer searchable"
                    job.locked_at = None
                    db.commit()
                return True
            current = build_approved_visit_document(db, visit.id, config)
            if current.source_version != job.source_version or current.content_sha256 != job.content_sha256:
                job.status = "superseded"
                job.error_message = "A newer approved source exists"
                job.locked_at = None
                db.commit()
                return True
            record = (
                db.query(VisitEmbedding)
                .filter_by(visit_id=visit.id, embedding_model=job.embedding_model)
                .first()
            )
            if record is None:
                record = VisitEmbedding(visit_id=visit.id, patient_id=visit.patient_id, embedding_model=job.embedding_model)
            record.patient_id = visit.patient_id
            record.content = current.content
            record.content_sha256 = current.content_sha256
            record.embedding = vector
            record.source_version = current.source_version
            record.is_active = True
            db.add(record)
            job.status = "ready"
            job.error_message = None
            job.locked_at = None
            db.commit()
        return True
    except Exception as exc:
        # The exception class is sufficient operational context and cannot leak clinical text.
        _mark_job(job_id, "failed", type(exc).__name__)
        return True
