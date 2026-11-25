from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models import (
    Appointment,
    CarePlan,
    ClinicalNote,
    FollowUpTask,
    MedicationInstruction,
    Visit,
    VisitStatus,
)


class RagDocumentError(RuntimeError):
    pass


@dataclass(frozen=True)
class ApprovedVisitDocument:
    visit_id: UUID
    patient_id: UUID
    source_version: int
    content: str
    content_sha256: str


def _line(label: str, value: str | None) -> str | None:
    cleaned = (value or "").strip()
    return f"{label}: {cleaned}" if cleaned else None


def build_approved_visit_document(
    db: Session,
    visit_id: UUID,
    settings: Settings | None = None,
) -> ApprovedVisitDocument:
    config = settings or get_settings()
    visit = db.get(Visit, visit_id)
    plan = db.query(CarePlan).filter_by(visit_id=visit_id).first()
    note = db.get(ClinicalNote, visit_id)
    if not visit or visit.status != VisitStatus.APPROVED or not plan or plan.status != "approved" or not note:
        raise RagDocumentError("Only an approved visit can be indexed")

    appointment = db.get(Appointment, visit.appointment_id) if visit.appointment_id else None
    visit_date = visit.approved_at or visit.completed_at or visit.created_at
    sections: list[str] = [
        f"زيارة طبية معتمدة: {visit.id}",
        f"تاريخ الزيارة: {visit_date.date().isoformat()}",
    ]
    core_lines = [
        _line("سبب الزيارة المسجل", appointment.reason if appointment else None),
        _line("الأعراض", note.symptoms),
        _line("الأدوية السابقة التي ذكرها المريض", note.previous_medications),
        _line("ملاحظات الطبيب", note.physician_notes),
        _line("تعليمات المتابعة المعتمدة", note.follow_up_instructions),
        _line("تاريخ المتابعة", note.follow_up_date.isoformat() if note.follow_up_date else None),
    ]
    sections.extend(item for item in core_lines if item)

    medications = (
        db.query(MedicationInstruction)
        .filter_by(care_plan_id=plan.id, status="approved")
        .order_by(MedicationInstruction.id)
        .all()
    )
    if not medications:
        sections.append("الأدوية التي وصفها الطبيب: لا توجد وصفة دوائية منظمة ومعتمدة مسجلة لهذه الزيارة.")
    for index, medication in enumerate(medications, start=1):
        fields = [
            medication.medication_name,
            medication.strength_text,
            medication.dosage_text,
            medication.dose_unit,
            medication.quantity_text,
            medication.frequency_text,
            medication.duration_text,
            medication.administration_instructions,
            medication.additional_instructions,
        ]
        sections.append(f"دواء وصفه الطبيب ومعتمد {index}: " + " | ".join(value.strip() for value in fields if value and value.strip()))

    tasks = (
        db.query(FollowUpTask)
        .filter_by(care_plan_id=plan.id)
        .order_by(FollowUpTask.id)
        .all()
    )
    for index, task in enumerate(tasks, start=1):
        task_fields = [task.title, task.category, task.description, task.due_at.isoformat() if task.due_at else None]
        sections.append(f"مهمة متابعة {index}: " + " | ".join(value.strip() for value in task_fields if value and value.strip()))

    plan_lines = [
        _line("فترة المتابعة", plan.follow_up_interval_text),
        _line("تعليمات خطة المتابعة", plan.follow_up_instructions),
        _line("موعد خطة المتابعة", plan.follow_up_date.isoformat() if plan.follow_up_date else None),
    ]
    sections.extend(item for item in plan_lines if item)
    content = "\n".join(sections)
    if len(content) > config.rag_max_document_chars:
        raise RagDocumentError("Approved visit document is too long for one-document indexing")
    digest = sha256(content.encode("utf-8")).hexdigest()
    return ApprovedVisitDocument(visit.id, visit.patient_id, plan.version, content, digest)
