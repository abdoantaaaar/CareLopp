from __future__ import annotations

import math
from uuid import UUID

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import cast
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models import CarePlan, PatientRecord, PatientReportEmbedding, PatientReportedVisitReport, User, Visit, VisitEmbedding, VisitStatus
from app.services.rag_access_policy import authorized_development_data_enabled, patient_allowed_for_rag
from app.services.embedding_service import EmbeddingProvider, OpenRouterEmbeddingService


class RagDisabledError(RuntimeError):
    pass


class RagPrivacyError(RuntimeError):
    pass


class RagRetrievalService:
    def __init__(self, settings: Settings | None = None, embedding_provider: EmbeddingProvider | None = None):
        self.settings = settings or get_settings()
        self.embedding_provider = embedding_provider or OpenRouterEmbeddingService(self.settings)

    async def search_patient_history(self, db: Session, patient_id: UUID, question: str, top_k: int = 3) -> list[dict]:
        self._ensure_access(db, patient_id)
        query_vector = await self.embedding_provider.generate_query_embedding(question.strip())
        base = self._base_query(db, patient_id)
        if db.bind and db.bind.dialect.name == "postgresql":
            distance = cast(VisitEmbedding.embedding, VECTOR(self.settings.embedding_dimensions)).cosine_distance(query_vector)
            rows = base.add_columns(distance.label("distance")).order_by(distance.asc()).limit(top_k).all()
            results = [
                self._result(record, 1.0 - float(distance_value), visit_date=db.get(Visit, record.visit_id).created_at)
                for record, distance_value in rows
            ]
            report_distance = cast(PatientReportEmbedding.embedding, VECTOR(self.settings.embedding_dimensions)).cosine_distance(query_vector)
            report_rows = self._report_base_query(db, patient_id).add_columns(report_distance.label("distance")).order_by(report_distance.asc()).limit(top_k).all()
            results.extend(self._report_result(record, 1.0 - float(value), db.get(PatientReportedVisitReport, record.report_id).confirmed_at) for record, value in report_rows)
            return sorted(results, key=lambda item: item["similarity"], reverse=True)[:top_k]

        candidates = [(record, False) for record in base.all()] + [
            (record, True) for record in self._report_base_query(db, patient_id).all()
        ]
        scored = [
            (record, is_report, self._cosine_similarity(query_vector, list(record.embedding)))
            for record, is_report in candidates
        ]
        scored.sort(key=lambda item: item[2], reverse=True)
        return [
            self._report_result(record, similarity, db.get(PatientReportedVisitReport, record.report_id).confirmed_at)
            if is_report else self._result(record, similarity, visit_date=db.get(Visit, record.visit_id).created_at)
            for record, is_report, similarity in scored[:top_k]
        ]

    async def latest_patient_history(self, db: Session, patient_id: UUID, top_k: int = 3) -> list[dict]:
        """Return current approved evidence by visit date for explicit chronological questions."""
        self._ensure_access(db, patient_id)
        rows = (
            self._base_query(db, patient_id)
            .order_by(Visit.created_at.desc())
            .limit(top_k)
            .all()
        )
        results = [
            self._result(record, 1.0, visit_date=db.get(Visit, record.visit_id).created_at)
            for record in rows
        ]
        report_rows = self._report_base_query(db, patient_id).order_by(
            PatientReportedVisitReport.confirmed_at.desc()
        ).limit(top_k).all()
        results.extend(
            self._report_result(record, 1.0, db.get(PatientReportedVisitReport, record.report_id).confirmed_at)
            for record in report_rows
        )
        return sorted(results, key=lambda item: item["visit_date"], reverse=True)[:top_k]

    def patient_history_cardinality(self, db: Session, patient_id: UUID) -> int:
        """Return 0, 1, or 2 where 2 means two or more searchable visits."""
        self._ensure_access(db, patient_id)
        rows = (
            self._base_query(db, patient_id)
            .with_entities(VisitEmbedding.id)
            .limit(2)
            .all()
        )
        remaining = max(0, 2 - len(rows))
        if remaining:
            rows += self._report_base_query(db, patient_id).with_entities(PatientReportEmbedding.id).limit(remaining).all()
        return len(rows)

    def _ensure_access(self, db: Session, patient_id: UUID) -> None:
        if not self.settings.rag_enabled:
            raise RagDisabledError("RAG retrieval is disabled")
        patient = db.get(PatientRecord, patient_id)
        portal_user = db.get(User, patient.portal_user_id) if patient and patient.portal_user_id else None
        if not patient_allowed_for_rag(self.settings, patient, portal_user):
            raise RagPrivacyError("RAG data authorization is not enabled for this account")

    def _base_query(self, db: Session, patient_id: UUID):
        filters = [
            VisitEmbedding.patient_id == patient_id,
            VisitEmbedding.embedding_model == self.settings.openrouter_embedding_model,
            VisitEmbedding.is_active.is_(True),
            Visit.status == VisitStatus.APPROVED,
            CarePlan.status == "approved",
            VisitEmbedding.source_version == CarePlan.version,
        ]
        if not authorized_development_data_enabled(self.settings):
            filters.append(Visit.is_synthetic.is_(True))
        return (
            db.query(VisitEmbedding)
            .join(Visit, Visit.id == VisitEmbedding.visit_id)
            .join(CarePlan, CarePlan.visit_id == Visit.id)
            .filter(*filters)
        )

    def _report_base_query(self, db: Session, patient_id: UUID):
        return db.query(PatientReportEmbedding).join(
            PatientReportedVisitReport, PatientReportedVisitReport.id == PatientReportEmbedding.report_id
        ).filter(
            PatientReportEmbedding.patient_id == patient_id,
            PatientReportEmbedding.embedding_model == self.settings.openrouter_embedding_model,
            PatientReportEmbedding.is_active.is_(True),
            PatientReportEmbedding.source_version == PatientReportedVisitReport.version,
            PatientReportedVisitReport.source == "patient_reported",
            PatientReportedVisitReport.clinical_verification == "unverified",
        )

    @staticmethod
    def _cosine_similarity(left: list[float], right: list[float]) -> float:
        if len(left) != len(right):
            return -1.0
        numerator = sum(a * b for a, b in zip(left, right, strict=True))
        left_norm = math.sqrt(sum(value * value for value in left))
        right_norm = math.sqrt(sum(value * value for value in right))
        if not left_norm or not right_norm:
            return 0.0
        return numerator / (left_norm * right_norm)

    @staticmethod
    def _result(record: VisitEmbedding, similarity: float, visit_date) -> dict:
        return {
            "visit_id": record.visit_id,
            "content": record.content,
            "similarity": max(-1.0, min(1.0, similarity)),
            "source": "approved_medical_visit",
            "clinical_verification": "approved",
            "source_version": record.source_version,
            "visit_date": visit_date,
        }

    @staticmethod
    def _report_result(record: PatientReportEmbedding, similarity: float, confirmed_at) -> dict:
        return {
            "visit_id": record.visit_id,
            "report_id": record.report_id,
            "content": record.content,
            "similarity": max(-1.0, min(1.0, similarity)),
            "source": "confirmed_patient_report",
            "clinical_verification": "unverified",
            "source_version": record.source_version,
            "visit_date": confirmed_at,
        }
