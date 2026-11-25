from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import SessionLocal
from app.models import PatientRecord, PatientReportEmbedding, PatientReportIndexingJob, PatientReportedVisitReport, User
from app.services.embedding_service import EmbeddingProvider, OpenRouterEmbeddingService
from app.services.patient_report_document_service import build_patient_report_document
from app.services.rag_access_policy import patient_allowed_for_rag


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _allowed(db: Session, patient_id: UUID, config: Settings) -> bool:
    patient = db.get(PatientRecord, patient_id)
    user = db.get(User, patient.portal_user_id) if patient and patient.portal_user_id else None
    return patient_allowed_for_rag(config, patient, user)


def enqueue_patient_report_indexing(
    db: Session, report: PatientReportedVisitReport, settings: Settings | None = None
) -> PatientReportIndexingJob | None:
    config = settings or get_settings()
    if not config.rag_enabled or not _allowed(db, report.patient_id, config):
        return None
    document = build_patient_report_document(db, report.id)
    existing = db.query(PatientReportIndexingJob).filter_by(
        report_id=report.id,
        embedding_model=config.openrouter_embedding_model,
        source_version=document.source_version,
        content_sha256=document.content_sha256,
    ).first()
    if existing:
        return existing
    job = PatientReportIndexingJob(
        report_id=report.id,
        visit_id=report.visit_id,
        patient_id=report.patient_id,
        embedding_model=config.openrouter_embedding_model,
        source_version=document.source_version,
        content_sha256=document.content_sha256,
    )
    db.add(job)
    return job


def _claim(config: Settings) -> UUID | None:
    now = _now()
    with SessionLocal() as db:
        job = db.query(PatientReportIndexingJob).filter(
            PatientReportIndexingJob.attempts < config.rag_worker_max_attempts,
            or_(
                (PatientReportIndexingJob.status == "pending") & (PatientReportIndexingJob.available_at <= now),
                (PatientReportIndexingJob.status == "processing") & (PatientReportIndexingJob.locked_at < now - timedelta(minutes=10)),
            ),
        ).order_by(PatientReportIndexingJob.created_at).with_for_update(skip_locked=True).first()
        if not job:
            return None
        job.status = "processing"
        job.attempts += 1
        job.locked_at = now
        job.error_message = None
        job_id = job.id
        db.commit()
        return job_id


async def process_next_patient_report_job(
    embedding_provider: EmbeddingProvider | None = None, settings: Settings | None = None
) -> bool:
    config = settings or get_settings()
    if not config.rag_enabled:
        return False
    job_id = _claim(config)
    if not job_id:
        return False
    try:
        with SessionLocal() as db:
            job = db.get(PatientReportIndexingJob, job_id)
            report = db.get(PatientReportedVisitReport, job.report_id) if job else None
            if not job or not report or not _allowed(db, report.patient_id, config):
                if job:
                    job.status = "superseded"
                    job.error_message = "RAG data authorization no longer satisfied"
                    job.locked_at = None
                    db.commit()
                return True
            document = build_patient_report_document(db, report.id)
            if document.source_version != job.source_version or document.content_sha256 != job.content_sha256:
                job.status = "superseded"
                job.error_message = "A newer confirmed report exists"
                job.locked_at = None
                db.commit()
                return True
        provider = embedding_provider or OpenRouterEmbeddingService(config)
        vector = await provider.generate_document_embedding(document.content)
        with SessionLocal() as db:
            job = db.get(PatientReportIndexingJob, job_id)
            report = db.get(PatientReportedVisitReport, document.report_id)
            if not job or not report:
                return True
            current = build_patient_report_document(db, report.id)
            if current.source_version != job.source_version or current.content_sha256 != job.content_sha256:
                job.status = "superseded"
                job.locked_at = None
                db.commit()
                return True
            record = db.query(PatientReportEmbedding).filter_by(
                report_id=report.id, embedding_model=job.embedding_model
            ).first() or PatientReportEmbedding(
                report_id=report.id, visit_id=report.visit_id, patient_id=report.patient_id, embedding_model=job.embedding_model
            )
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
        with SessionLocal() as db:
            job = db.get(PatientReportIndexingJob, job_id)
            if job:
                job.status = "failed"
                job.error_message = type(exc).__name__
                job.locked_at = None
                db.commit()
        return True
