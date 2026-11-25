from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import PatientReportedVisitReport, Visit


class PatientReportDocumentError(RuntimeError):
    pass


@dataclass(frozen=True)
class PatientReportDocument:
    report_id: UUID
    patient_id: UUID
    visit_id: UUID
    report_type: str
    source_version: int
    content: str
    content_sha256: str


def _utc_timestamp(value: datetime) -> str:
    # These are stored timestamps, already normalized to UTC by the application.
    # SQLite drops tzinfo on reload; do not reinterpret its values as local time.
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def build_patient_report_document(db: Session, report_id: UUID) -> PatientReportDocument:
    report = db.get(PatientReportedVisitReport, report_id)
    if not report:
        raise PatientReportDocumentError("Confirmed patient report not found")
    visit = db.get(Visit, report.visit_id)
    if not visit:
        raise PatientReportDocumentError("Visit not found")
    story = report.report_json or {}
    payload = {
        "record_type": "confirmed_patient_report",
        "report_id": str(report.id),
        "visit_id": str(report.visit_id),
        "report_type": report.report_type,
        "report_date": _utc_timestamp(report.confirmed_at),
        "visit_date": _utc_timestamp(visit.visit_date),
        "source": "patient_reported",
        "clinical_verification": "unverified",
        "patient_confirmation": "confirmed",
        "story": story,
    }
    content = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return PatientReportDocument(
        report_id=report.id,
        patient_id=report.patient_id,
        visit_id=report.visit_id,
        report_type=report.report_type,
        source_version=report.version,
        content=content,
        content_sha256=sha256(content.encode("utf-8")).hexdigest(),
    )
