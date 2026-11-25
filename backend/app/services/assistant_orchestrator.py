from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import Document, PatientFollowUpOpportunity, PatientReportedVisitReport, Visit


AssistantRole = Literal["patient", "doctor"]
AssistantTool = Literal[
    "list_doctor_patients",
    "get_doctor_visits",
    "search_patient_reports",
    "get_patient_reports",
    "get_patient_followups",
    "compare_patient_progress",
    "get_patient_documents",
    "reports",
    "latest_report",
    "followup_status",
    "document_metadata",
    "semantic_history",
]

# Legacy deterministic retrieval selector used by the patient answer service
# and the explicit fallback path.  The doctor homepage/voice agent now uses
# `doctor_agent_service.py`, which sends native Groq tool definitions and
# executes model-selected calls through a separate strict registry.
DOCTOR_TOOL_REGISTRY: dict[str, dict[str, object]] = {
    "list_doctor_patients": {"read_only": True, "authorization": "doctor_links", "purpose": "linked patients"},
    "get_doctor_visits": {"read_only": True, "authorization": "doctor_id_and_links", "purpose": "actual visit dates"},
    "search_patient_reports": {"read_only": True, "authorization": "doctor_links", "purpose": "date/symptom report search"},
    "get_patient_reports": {"read_only": True, "authorization": "doctor_links", "purpose": "confirmed patient reports"},
    "get_patient_followups": {"read_only": True, "authorization": "doctor_links", "purpose": "confirmed follow-up reports"},
    "compare_patient_progress": {"read_only": True, "authorization": "doctor_links", "purpose": "chronological report comparison"},
    "get_patient_documents": {"read_only": True, "authorization": "doctor_links", "purpose": "protected document metadata"},
}

ROLE_TOOL_ALLOWLIST: dict[AssistantRole, frozenset[AssistantTool]] = {
    "patient": frozenset({"get_patient_reports", "latest_report", "get_patient_followups", "followup_status", "get_patient_documents", "document_metadata", "compare_patient_progress", "semantic_history"}),
    "doctor": frozenset({"list_doctor_patients", "get_doctor_visits", "search_patient_reports", "get_patient_reports", "get_patient_followups", "compare_patient_progress", "get_patient_documents", "reports", "latest_report", "followup_status", "document_metadata", "semantic_history"}),
}


@dataclass(frozen=True)
class ToolEvidence:
    tool: AssistantTool
    records: list[dict]


class MedicalAssistantOrchestrator:
    """Bounded legacy read-only router; doctor native tool calling is separate."""

    def select_tools(self, question: str, role: AssistantRole) -> list[AssistantTool]:
        normalized = question.casefold()
        tools: list[AssistantTool] = []
        if role == "doctor" and any(term in normalized for term in ("مين المرضى", "اسماء المرضى", "أسامي المرضى", "كام مريض")):
            tools.append("list_doctor_patients")
        if role == "doctor" and any(term in normalized for term in ("آخر مريض", "آخر زيارة", "اخر زيارة", "امبارح", "أمس", "الأسبوع اللي فات")):
            tools.append("get_doctor_visits")
        if role == "doctor" and any(term in normalized for term in ("امبارح", "أمس", "مبارح")) and any(term in normalized for term in ("بيشتكي", "وجع", "ألم", "أعراض", "دوخة", "صداع", "بطن", "كحة", "سعال")):
            tools.append("search_patient_reports")
        if any(term in normalized for term in ("آخر", "اخر", "latest", "إمتى", "امتى")):
            tools.append("latest_report")
        if any(term in normalized for term in ("متابعة", "follow-up", "followup")):
            tools.append("get_patient_followups")
        if any(term in normalized for term in ("اتحسن", "تحسن", "اتغير", "اتغيرت", "تغير", "مقارنة", "من أول", "من الاول")):
            tools.append("compare_patient_progress")
        if any(term in normalized for term in ("ميعاد", "موعد")):
            tools.append("followup_status")
        if any(term in normalized for term in ("روشتة", "مستند", "document", "prescription")):
            tools.append("get_patient_documents")
        # Patient-reported stories are often phrased conversationally by a
        # doctor ("كان بيعاني من إيه؟", "حصله إيه؟", "سبب الزيارة؟").
        # Route those questions to the deterministic reports tool even when
        # no embedding row has been created yet.  Otherwise a valid report is
        # incorrectly treated as having no evidence and the model receives an
        # empty context.
        if any(term in normalized for term in (
            "تغير", "اتحسن", "ساء", "أعراض", "اعراض", "قلت", "تقارير",
            "بيعاني", "يعاني", "كان عنده", "عنده ايه", "عنده إيه",
            "حصله", "حصل له", "سبب الزيارة", "الشكوى", "مشكلته",
            "المشكلة", "بيشتكي", "اشتكى",
        )):
            tools.append("get_patient_reports")
        tools.append("semantic_history")
        allowed = ROLE_TOOL_ALLOWLIST[role]
        return list(dict.fromkeys(tool for tool in tools if tool in allowed))

    def execute_structured_tools(
        self, db: Session, *, patient_id: UUID, question: str, role: AssistantRole
    ) -> list[dict]:
        if db is None:
            return []
        selected = self.select_tools(question, role)
        evidence: list[dict] = []
        if "latest_report" in selected:
            report = db.query(PatientReportedVisitReport).filter_by(patient_id=patient_id).order_by(
                PatientReportedVisitReport.confirmed_at.desc()
            ).first()
            if report:
                evidence.append(self._report_evidence(report, "latest_report"))
        if "reports" in selected or "get_patient_reports" in selected or "search_patient_reports" in selected or "compare_patient_progress" in selected:
            reports = db.query(PatientReportedVisitReport).filter_by(patient_id=patient_id).order_by(
                PatientReportedVisitReport.confirmed_at.desc()
            ).limit(12).all()
            evidence.extend(self._report_evidence(report, "get_patient_reports") for report in reports)
        if "get_patient_followups" in selected:
            reports = db.query(PatientReportedVisitReport).filter_by(
                patient_id=patient_id,
                report_type="followup",
                source="patient_reported",
            ).order_by(PatientReportedVisitReport.confirmed_at.desc()).limit(8).all()
            evidence.extend(self._report_evidence(report, "get_patient_followups") for report in reports)
        if "followup_status" in selected:
            items = db.query(PatientFollowUpOpportunity).filter_by(patient_id=patient_id).order_by(
                PatientFollowUpOpportunity.due_at.desc()
            ).limit(8).all()
            for item in items:
                evidence.append({
                    "tool": "followup_status",
                    "record_id": str(item.id),
                    "visit_id": str(item.visit_id),
                    "source": "careloop_followup_status",
                    "clinical_verification": "not_applicable",
                    "content": json.dumps({
                        "interval_days": item.interval_days,
                        "due_at": item.due_at.isoformat(),
                        "status": item.status,
                        "postponed_until": item.postponed_until.isoformat() if item.postponed_until else None,
                    }, ensure_ascii=False),
                })
        if "document_metadata" in selected or "get_patient_documents" in selected:
            docs = db.query(Document).filter_by(owner_patient_id=patient_id).order_by(Document.uploaded_at.desc()).limit(12).all()
            for item in docs:
                evidence.append({
                    "tool": "document_metadata",
                    "record_id": str(item.id),
                    "visit_id": str(item.visit_id) if item.visit_id else None,
                    "source": "private_document_metadata",
                    "clinical_verification": "not_extracted",
                    "content": json.dumps({
                        "filename": item.filename,
                        "mime_type": item.mime_type,
                        "uploaded_at": item.uploaded_at.isoformat(),
                        "notice": "Document contents were not OCR-extracted or interpreted",
                    }, ensure_ascii=False),
                })
        return evidence

    @staticmethod
    def _report_evidence(report: PatientReportedVisitReport, tool: str) -> dict:
        visit = report.visit_id
        return {
            "tool": tool,
            "record_id": str(report.id),
            "report_id": str(report.id),
            "visit_id": str(visit),
            "date": report.confirmed_at.isoformat(),
            "source": "confirmed_patient_report",
            "clinical_verification": "unverified",
            "content": json.dumps(report.report_json, ensure_ascii=False, sort_keys=True),
        }
