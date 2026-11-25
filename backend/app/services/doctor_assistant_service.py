from __future__ import annotations

import re
import json
import logging
from datetime import datetime, time, timedelta, timezone
from dataclasses import dataclass
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import (
    DoctorPatientLink,
    Document,
    PatientRecord,
    PatientReportedVisitReport,
    Prescription,
    PrescriptionImage,
    Visit,
)
from app.schemas.rag import (
    DoctorAssistantIn,
    DoctorPatientChoice,
    RagAnswerOut,
    RagSearchResult,
)
from app.services.rag_answer_service import RagAnswerService


logger = logging.getLogger(__name__)


def _normalize(value: str) -> str:
    """Normalize names/questions for matching only; never changes stored data."""
    return re.sub(r"\s+", " ", value.casefold().strip())


@dataclass(frozen=True)
class ResolvedDoctorPatient:
    patient: PatientRecord | None
    choices: list[DoctorPatientChoice]


class DoctorAssistantService:
    """Homepage assistant boundary for doctor-scoped, read-only questions.

    Patient scope is resolved from the doctor's active links. The model never
    chooses a patient and this service never accepts arbitrary SQL or paths.
    """

    def __init__(self, answer_service: RagAnswerService | None = None):
        self.answer_service = answer_service or RagAnswerService()
        self.timezone = ZoneInfo("Africa/Cairo")

    def linked_patients(self, db: Session, doctor_id: UUID) -> list[PatientRecord]:
        ids = [
            row.patient_id
            for row in db.query(DoctorPatientLink)
            .filter_by(doctor_id=doctor_id, is_active=True)
            .all()
        ]
        if not ids:
            return []
        return db.query(PatientRecord).filter(PatientRecord.id.in_(ids)).order_by(PatientRecord.full_name.asc()).all()

    def resolve_patient(
        self,
        db: Session,
        doctor_id: UUID,
        question: str,
        requested_patient_id: UUID | None,
    ) -> ResolvedDoctorPatient:
        patients = self.linked_patients(db, doctor_id)
        if requested_patient_id is not None:
            patient = next((item for item in patients if item.id == requested_patient_id), None)
            return ResolvedDoctorPatient(patient=patient, choices=[] if patient else self._choices(patients))

        normalized = _normalize(question)
        exact = [item for item in patients if _normalize(item.full_name) in normalized]
        if not exact:
            exact = [
                item for item in patients
                if any(len(part) > 2 and part in normalized for part in _normalize(item.full_name).split())
            ]
        unique = {item.id: item for item in exact}
        matches = list(unique.values())
        if len(matches) == 1:
            return ResolvedDoctorPatient(patient=matches[0], choices=[])
        if len(matches) > 1:
            return ResolvedDoctorPatient(patient=None, choices=self._choices(matches))
        # A single linked patient is safe as the default context. With several
        # patients, the doctor must explicitly choose instead of guessing.
        if len(patients) == 1:
            return ResolvedDoctorPatient(patient=patients[0], choices=[])
        return ResolvedDoctorPatient(patient=None, choices=[])

    async def answer(self, db: Session, doctor_id: UUID, payload: DoctorAssistantIn) -> RagAnswerOut:
        """Backward-compatible entry point for existing text callers."""
        return await self.handle_doctor_agent_request(db, doctor_id, payload)

    async def handle_doctor_agent_request(self, db: Session, doctor_id: UUID, payload: DoctorAssistantIn) -> RagAnswerOut:
        """Run the one doctor-agent path shared by text and voice turns."""
        patients = self.linked_patients(db, doctor_id)
        if self._is_count_question(payload.question):
            return RagAnswerOut(
                question=payload.question,
                answer=f"عندك {len(patients)} مريض مرتبط بحسابك.",
                source_visit_ids=[], sources=[], abstained=False,
                generated_by_model=False, model=None,
            )

        global_result = self._answer_global_question(db, doctor_id, payload.question, payload.patient_id)
        if global_result is not None:
            logger.info(
                "doctor_agent modality=text role=doctor tools=global response_status=%s source_type=%s",
                "abstained" if global_result.abstained else "ok",
                "visit" if global_result.sources else "none",
            )
            return global_result

        resolution = self.resolve_patient(db, doctor_id, payload.question, payload.patient_id)
        if resolution.patient is None:
            if resolution.choices:
                names = "، ".join(choice.name for choice in resolution.choices)
                return RagAnswerOut(
                    question=payload.question,
                    answer=f"عندي أكتر من مريض مطابق: {names}. قول اسم المريض المقصود عشان أراجع سجله بأمان.",
                    source_visit_ids=[], sources=[], abstained=True,
                    generated_by_model=False, model=None,
                    patient_choices=resolution.choices,
                )
            if len(patients) > 1:
                choices = self._choices(patients)
                names = "، ".join(choice.name for choice in choices)
                return RagAnswerOut(
                    question=payload.question,
                    answer=f"عندي {len(choices)} مرضى مرتبطين: {names}. قول اسم المريض اللي تقصده عشان أراجع سجله بأمان.",
                    source_visit_ids=[], sources=[], abstained=True,
                    generated_by_model=False, model=None,
                    patient_choices=choices,
                )
            return RagAnswerOut(
                question=payload.question,
                answer=("مش قادر أحدد المريض من السؤال. اكتب اسمه أو اختاره من القائمة، "
                        "ومش هافترض سجل مريض تاني."),
                source_visit_ids=[], sources=[], abstained=True,
                generated_by_model=False, model=None,
            )

        attachments = self._attachments_for_question(db, resolution.patient.id, payload.question)
        if attachments and self._is_document_question(payload.question):
            return RagAnswerOut(
                question=payload.question,
                answer="لقيت الملف الطبي المصرح به للمريض، وظهر لك مرفق تقدر تفتحه أو تنزله.",
                source_visit_ids=[],
                sources=[],
                abstained=False,
                generated_by_model=False,
                model=None,
                patient_id=resolution.patient.id,
                attachments=attachments,
            )

        answer = await self.answer_service.answer_patient_question(
            db,
            resolution.patient.id,
            payload.question,
            audience="doctor",
            history=payload.history,
        )
        answer.patient_id = resolution.patient.id
        answer.attachments = attachments
        logger.info(
            "doctor_agent modality=text role=doctor tools=patient_scoped response_status=%s source_type=%s",
            "abstained" if answer.abstained else "ok",
            ",".join(sorted({source.source for source in answer.sources})) or "none",
        )
        if answer.attachments:
            answer.answer = f"{answer.answer.rstrip()} لقيت الملف الطبي مرفق، تقدر تفتحه من هنا."
        return answer

    def _answer_global_question(
        self,
        db: Session,
        doctor_id: UUID,
        question: str,
        requested_patient_id: UUID | None = None,
    ) -> RagAnswerOut | None:
        """Handle doctor-wide questions without requiring a selected patient."""
        normalized = _normalize(question)
        patients = self.linked_patients(db, doctor_id)
        visits = self._authorized_visits(db, doctor_id)
        date_range = self._relative_date_range(normalized)
        # Once a patient has been selected (or their name is explicitly in the
        # question), relative questions must stay inside that context.  This
        # prevents a follow-up such as "طب آخر متابعة عملها إمتى؟" from
        # accidentally returning another patient's latest report.
        patient_scoped = requested_patient_id is not None or self._question_mentions_patient(normalized, patients)
        if self._is_latest_patient_question(normalized) and not patient_scoped:
            scoped_visits = visits
            if date_range:
                start, end, label = date_range
                scoped_visits = [(visit, patient) for visit, patient in visits if start <= self._as_cairo(visit.visit_date) < end]
                if not scoped_visits:
                    return self._empty_global(question, f"مفيش زيارات مسجلة {label}.")
            if not scoped_visits:
                return self._empty_global(question, "مفيش زيارات مسجلة لمرضى مرتبطين بحسابك.")
            visit, patient = scoped_visits[0]
            return self._visit_answer(
                question,
                visit,
                patient,
                "آخر مريض جالك هو {name} يوم {date}.",
            )

        if self._is_patient_list_question(normalized):
            if date_range:
                selected = visits
            else:
                latest_by_patient = {patient.id: visit for visit, patient in visits}
                selected = [(latest_by_patient.get(patient.id), patient) for patient in patients]
            if date_range:
                start, end, label = date_range
                selected = [(visit, patient) for visit, patient in visits if start <= self._as_cairo(visit.visit_date) < end]
            unique: dict[UUID, tuple[Visit | None, PatientRecord]] = {}
            for visit, patient in selected:
                unique.setdefault(patient.id, (visit, patient))
            if not unique:
                label = date_range[2] if date_range else "الفترة دي"
                return self._empty_global(question, f"مش لاقي مرضى مرتبطين بحسابك في {label}.")
            choices = self._choices([patient for _, patient in unique.values()])
            label = date_range[2] if date_range else "المسجلين عندك"
            names = "، ".join(patient.full_name for _, patient in unique.values())
            sources = [self._visit_source(visit, None) for visit, _ in list(unique.values())[:10] if visit is not None]
            return RagAnswerOut(
                question=question,
                answer=f"المرضى {label}: {names}.",
                source_visit_ids=[source.visit_id for source in sources],
                sources=sources,
                abstained=False,
                generated_by_model=False,
                model=None,
                patient_id=choices[0].patient_id if len(choices) == 1 else None,
                patient_choices=choices,
            )
        if date_range and self._is_visit_count_question(normalized):
            start, end, label = date_range
            selected = [(visit, patient) for visit, patient in visits if start <= self._as_cairo(visit.visit_date) < end]
            unique_patients = {patient.id for _, patient in selected}
            sources = [self._visit_source(visit, None) for visit, _ in selected[:10]]
            return RagAnswerOut(
                question=question,
                answer=f"عندك {len(unique_patients)} مريض حضر {label}، بإجمالي {len(selected)} زيارة.",
                source_visit_ids=[item.visit_id for item in sources],
                sources=sources,
                abstained=False,
                generated_by_model=False,
                model=None,
            )

        if date_range and self._mentions_symptom_search(normalized) and not patient_scoped:
            start, end, label = date_range
            matches = self._symptom_matches(db, visits, start, end, normalized)
            if len(matches) == 1:
                visit, patient, report = matches[0]
                return self._visit_answer(
                    question,
                    visit,
                    patient,
                    "المريض المطابق للسؤال هو {name}، وكانت زيارته يوم {date}.",
                    report=report,
                )
            if len(matches) > 1:
                choices = self._choices([patient for _, patient, _ in matches])
                return RagAnswerOut(
                    question=question,
                    answer="لقيت أكتر من مريض مطابق للوصف. اختار المريض المقصود عشان ما أخمنش.",
                    source_visit_ids=[], sources=[], abstained=True,
                    generated_by_model=False, model=None, patient_choices=choices,
                )
            return self._empty_global(question, f"مش لاقي زيارة موثقة {label} فيها الوصف ده.")

        if self._is_latest_followup_question(normalized) and not patient_scoped:
            followup = self._latest_completed_followup(db, doctor_id)
            if followup is None:
                return self._empty_global(question, "مفيش تقرير متابعة مؤكد لمرضى مرتبطين بحسابك.")
            report, patient, visit = followup
            return self._visit_answer(
                question,
                visit,
                patient,
                "آخر متابعة كانت للمريض {name} يوم {date}.",
                report=report,
            )
        return None

    def _authorized_visits(self, db: Session, doctor_id: UUID) -> list[tuple[Visit, PatientRecord]]:
        rows = (
            db.query(Visit, PatientRecord)
            .join(PatientRecord, PatientRecord.id == Visit.patient_id)
            .join(DoctorPatientLink, DoctorPatientLink.patient_id == Visit.patient_id)
            .filter(Visit.doctor_id == doctor_id, DoctorPatientLink.doctor_id == doctor_id, DoctorPatientLink.is_active.is_(True))
            .order_by(Visit.visit_date.desc(), Visit.created_at.desc())
            .all()
        )
        return list(rows)

    def _latest_completed_followup(self, db: Session, doctor_id: UUID):
        """Return the latest confirmed patient follow-up, never a schedule."""
        return (
            db.query(PatientReportedVisitReport, PatientRecord, Visit)
            .join(PatientRecord, PatientRecord.id == PatientReportedVisitReport.patient_id)
            .join(Visit, Visit.id == PatientReportedVisitReport.visit_id)
            .join(DoctorPatientLink, DoctorPatientLink.patient_id == PatientReportedVisitReport.patient_id)
            .filter(
                PatientReportedVisitReport.report_type == "followup",
                PatientReportedVisitReport.source == "patient_reported",
                PatientReportedVisitReport.clinical_verification == "unverified",
                Visit.doctor_id == doctor_id,
                DoctorPatientLink.doctor_id == doctor_id,
                DoctorPatientLink.is_active.is_(True),
            )
            .order_by(PatientReportedVisitReport.confirmed_at.desc())
            .first()
        )

    def _symptom_matches(self, db, visits, start: datetime, end: datetime, question: str):
        # Expand common Egyptian-Arabic variants before matching the
        # confirmed report JSON.  A question such as "وجع بطن" must match a
        # stored phrase such as "وجع في البطن"; requiring the exact phrase
        # was the reason the homepage returned an empty result.
        terms = [term for term in ("وجع بطن", "ألم بطن", "البطن", "بطن", "صداع", "دوخة", "كحة", "سعال") if term in question]
        if not terms:
            terms = [term for term in question.split() if len(term) >= 4]
        matches = []
        for visit, patient in visits:
            visit_local = self._as_cairo(visit.visit_date)
            if not (start <= visit_local < end):
                continue
            reports = (
                db.query(PatientReportedVisitReport)
                .filter_by(patient_id=patient.id, visit_id=visit.id)
                .order_by(PatientReportedVisitReport.confirmed_at.desc())
                .all()
            )
            for report in reports:
                content = _normalize(json.dumps(report.report_json, ensure_ascii=False))
                if any(_normalize(term) in content for term in terms):
                    matches.append((visit, patient, report))
                    break
        return matches

    def _visit_answer(self, question, visit, patient, template, report=None):
        source = self._visit_source(visit, report)
        date = self._as_cairo(visit.visit_date).strftime("%Y-%m-%d")
        return RagAnswerOut(
            question=question,
            answer=template.format(name=patient.full_name, date=date),
            source_visit_ids=[source.visit_id],
            sources=[source],
            abstained=False,
            generated_by_model=False,
            model=None,
            patient_id=patient.id,
        )

    def _visit_source(self, visit: Visit, report: PatientReportedVisitReport | None) -> RagSearchResult:
        if report is not None:
            return RagSearchResult(
                visit_id=visit.id,
                report_id=report.id,
                content=json.dumps(report.report_json, ensure_ascii=False, sort_keys=True),
                similarity=1.0,
                source="confirmed_patient_report",
                clinical_verification="unverified",
                source_version=1,
                visit_date=visit.visit_date,
            )
        return RagSearchResult(
            visit_id=visit.id,
            report_id=None,
            content="بيانات الزيارة وتاريخها فقط؛ لا يوجد تقرير مريض مؤكد مرتبط بها.",
            similarity=1.0,
            source="approved_medical_visit",
            clinical_verification="approved",
            source_version=1,
            visit_date=visit.visit_date,
        )

    @staticmethod
    def _empty_global(question: str, answer: str) -> RagAnswerOut:
        return RagAnswerOut(question=question, answer=answer, source_visit_ids=[], sources=[], abstained=True, generated_by_model=False, model=None)

    @staticmethod
    def _is_latest_patient_question(question: str) -> bool:
        return bool(re.search(r"مين.*(آخر|اخر).*(مريض|مرضى)|آخر.*(مريض|زيارة)|مين.*جالي", question))

    @staticmethod
    def _is_latest_followup_question(question: str) -> bool:
        return bool(re.search(r"آخر.*(مريض|زيارة).*(متابعة)|مين.*(آخر|اخر).*متابعة|آخر.*متابعة", question))

    @staticmethod
    def _question_mentions_patient(question: str, patients: list[PatientRecord]) -> bool:
        normalized = _normalize(question)
        return any(
            _normalize(patient.full_name) in normalized
            or any(len(part) > 2 and part in normalized for part in _normalize(patient.full_name).split())
            for patient in patients
        )

    @staticmethod
    def _is_visit_count_question(question: str) -> bool:
        return bool(re.search(r"(كام|كم|عدد).*(مريض|مرضى|زيارة|زيارات)", question))

    @staticmethod
    def _is_patient_list_question(question: str) -> bool:
        return bool(
            re.search(r"(اسم|أسامي|اسامي|أسماء|اسماء).*(مريض|مرضى)", question)
            or re.search(r"(مين|المرضى).*(عندي|بتوعي|بتوعى|مرتبط)", question)
        )

    @staticmethod
    def _mentions_symptom_search(question: str) -> bool:
        return any(term in question for term in ("بيشتكي", "وجع", "ألم", "أعراض", "دوخة", "صداع", "بطن", "كحة", "سعال"))

    def _relative_date_range(self, question: str):
        now = datetime.now(timezone.utc).astimezone(self.timezone)
        today = now.date()
        if any(term in question for term in ("النهارده", "اليوم", "today")):
            return (*self._day_bounds(today), "النهارده")
        if any(term in question for term in ("امبارح", "أمس", "مبارح", "yesterday")):
            start_date = today - timedelta(days=1)
            return (*self._day_bounds(start_date), "امبارح")
        if "الأسبوع اللي فات" in question or "الاسبوع اللي فات" in question or "last week" in question:
            start_date = today - timedelta(days=today.weekday() + 7)
            return (*self._week_bounds(start_date), "الأسبوع اللي فات")
        dates = []
        for match in re.findall(r"\b\d{4}-\d{1,2}-\d{1,2}\b", question):
            try:
                dates.append(datetime.strptime(match, "%Y-%m-%d").date())
            except ValueError:
                continue
        if dates:
            start_date = min(dates)
            end_date = max(dates)
            start = datetime.combine(start_date, time.min, self.timezone)
            end = datetime.combine(end_date + timedelta(days=1), time.min, self.timezone)
            label = start_date.isoformat() if start_date == end_date else f"من {start_date.isoformat()} لحد {end_date.isoformat()}"
            return start, end, label
        return None

    def _day_bounds(self, day):
        start = datetime.combine(day, time.min, self.timezone)
        return start, start + timedelta(days=1)

    def _week_bounds(self, day):
        start = datetime.combine(day, time.min, self.timezone)
        return start, start + timedelta(days=7)

    @staticmethod
    def _as_cairo(value: datetime) -> datetime:
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(ZoneInfo("Africa/Cairo"))

    @staticmethod
    def _choices(patients: list[PatientRecord]) -> list[DoctorPatientChoice]:
        return [DoctorPatientChoice(patient_id=item.id, name=item.full_name, phone=item.phone) for item in patients]

    @staticmethod
    def _is_count_question(question: str) -> bool:
        normalized = _normalize(question)
        return bool(
            re.search(r"(كم|عدد).*(مريض|مرضى|المرضى)", normalized)
            or re.search(r"(عندي|عندى).*(كام|كم).*(مريض|مرضى)", normalized)
            or "how many patients" in normalized
        )

    @staticmethod
    def _attachments_for_question(db: Session, patient_id: UUID, question: str) -> list[Any]:
        normalized = _normalize(question)
        if not any(term in normalized for term in ("روشت", "بروش", "وصفة", "مستند", "ملف", "prescription", "document")):
            return []
        attachments = [
            {
                "document_id": item.id,
                "patient_id": patient_id,
                "filename": item.filename,
                "mime_type": item.mime_type,
                "uploaded_at": item.uploaded_at,
            }
            for item in db.query(Document)
            .filter_by(owner_patient_id=patient_id)
            .order_by(Document.uploaded_at.desc())
            .limit(10)
            .all()
        ]
        prescriptions = db.query(Prescription).filter_by(patient_id=patient_id).order_by(Prescription.created_at.desc()).limit(10).all()
        if prescriptions:
            images = (
                db.query(PrescriptionImage)
                .filter(PrescriptionImage.prescription_id.in_([item.id for item in prescriptions]))
                .order_by(PrescriptionImage.created_at.desc())
                .all()
            )
            prescription_dates = {item.id: item.created_at for item in prescriptions}
            attachments.extend(
                {
                    "document_id": image.id,
                    "patient_id": patient_id,
                    "filename": image.original_filename,
                    "mime_type": image.mime_type,
                    "uploaded_at": image.created_at or prescription_dates.get(image.prescription_id),
                    "prescription_id": image.prescription_id,
                    "side": image.side,
                }
                for image in images
            )
        return attachments

    @staticmethod
    def _is_document_question(question: str) -> bool:
        normalized = _normalize(question)
        return any(term in normalized for term in ("روشت", "بروش", "وصفة", "مستند", "ملف", "prescription", "document"))

