from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.db.session import SessionLocal
from app.models import DoctorPatientLink, PatientOnboardingSession, PatientRecord, PatientReportedVisitReport, User, UserRole, Visit
from app.schemas.rag import DoctorAssistantIn, RagAnswerOut
from app.services.doctor_assistant_service import DoctorAssistantService


class FakeAnswerService:
    def __init__(self):
        self.calls: list[tuple[str, str]] = []

    async def answer_patient_question(self, db, patient_id, question, audience, history):
        self.calls.append((str(patient_id), audience))
        return RagAnswerOut(
            question=question,
            answer="إجابة مبنية على السجل المصرح به.",
            source_visit_ids=[],
            sources=[],
            abstained=True,
            generated_by_model=False,
            model=None,
        )


def _doctor_id():
    with SessionLocal() as db:
        return db.query(User).filter_by(role=UserRole.DOCTOR).first().id


def _add_patient(doctor_id, name):
    with SessionLocal() as db:
        patient = PatientRecord(full_name=name, phone=f"01{uuid4().int % 10**9:09d}")
        db.add(patient)
        db.flush()
        db.add(DoctorPatientLink(doctor_id=doctor_id, patient_id=patient.id, is_active=True))
        db.commit()
        return patient.id


@pytest.mark.anyio
async def test_doctor_home_count_does_not_call_model():
    doctor_id = _doctor_id()
    fake = FakeAnswerService()
    service = DoctorAssistantService(fake)
    with SessionLocal() as db:
        result = await service.answer(db, doctor_id, DoctorAssistantIn(question="عندي كام مريض؟"))
    assert result.answer == "عندك 0 مريض مرتبط بحسابك."
    assert fake.calls == []


@pytest.mark.anyio
async def test_doctor_home_lists_all_linked_patient_names_without_patient_context():
    doctor_id = _doctor_id()
    _add_patient(doctor_id, "أحمد علي")
    _add_patient(doctor_id, "محمود حسن")
    service = DoctorAssistantService(FakeAnswerService())
    with SessionLocal() as db:
        result = await service.handle_doctor_agent_request(
            db,
            doctor_id,
            DoctorAssistantIn(question="إيه أسامي المرضى بتوعي؟"),
        )
    assert result.abstained is False
    assert "أحمد علي" in result.answer
    assert "محمود حسن" in result.answer
    assert len(result.patient_choices) == 2


@pytest.mark.anyio
async def test_doctor_home_asks_when_patient_name_is_ambiguous():
    doctor_id = _doctor_id()
    _add_patient(doctor_id, "أحمد محمد")
    _add_patient(doctor_id, "أحمد علي")
    service = DoctorAssistantService(FakeAnswerService())
    with SessionLocal() as db:
        result = await service.answer(db, doctor_id, DoctorAssistantIn(question="راجعلي أحمد"))
    assert result.abstained is True
    assert len(result.patient_choices) == 2


@pytest.mark.anyio
async def test_doctor_home_never_uses_unlinked_patient_id():
    doctor_id = _doctor_id()
    unlinked_id = uuid4()
    fake = FakeAnswerService()
    service = DoctorAssistantService(fake)
    with SessionLocal() as db:
        result = await service.answer(
            db,
            doctor_id,
            DoctorAssistantIn(question="إيه آخر زيارة؟", patient_id=unlinked_id),
        )
    assert result.abstained is True
    assert fake.calls == []


@pytest.mark.anyio
async def test_latest_patient_question_uses_authorized_visit_without_patient_context():
    doctor_id = _doctor_id()
    patient_id = _add_patient(doctor_id, "أحمد محمد")
    with SessionLocal() as db:
        visit = Visit(doctor_id=doctor_id, patient_id=patient_id, visit_date=datetime.now(timezone.utc))
        db.add(visit)
        db.commit()
    service = DoctorAssistantService(FakeAnswerService())
    with SessionLocal() as db:
        result = await service.answer(db, doctor_id, DoctorAssistantIn(question="مين آخر مريض جالي؟"))
    assert result.patient_id == patient_id
    assert "أحمد محمد" in result.answer
    assert result.sources[0].visit_id


@pytest.mark.anyio
async def test_text_and_voice_entry_points_share_the_same_doctor_agent_result():
    doctor_id = _doctor_id()
    patient_id = _add_patient(doctor_id, "أحمد علي")
    with SessionLocal() as db:
        db.add(Visit(doctor_id=doctor_id, patient_id=patient_id, visit_date=datetime.now(timezone.utc)))
        db.commit()
    service = DoctorAssistantService(FakeAnswerService())
    payload = DoctorAssistantIn(question="مين آخر مريض جالي؟")
    with SessionLocal() as db:
        text_result = await service.answer(db, doctor_id, payload)
    with SessionLocal() as db:
        voice_result = await service.handle_doctor_agent_request(db, doctor_id, payload)
    assert text_result.model_dump() == voice_result.model_dump()


@pytest.mark.anyio
async def test_selected_patient_context_prevents_global_followup_leakage():
    doctor_id = _doctor_id()
    selected_patient_id = _add_patient(doctor_id, "أحمد علي")
    _add_patient(doctor_id, "أحمد محمد")
    fake = FakeAnswerService()
    service = DoctorAssistantService(fake)
    with SessionLocal() as db:
        result = await service.answer(
            db,
            doctor_id,
            DoctorAssistantIn(question="آخر متابعة عملها إمتى؟", patient_id=selected_patient_id),
        )
    assert result.abstained is True
    assert fake.calls == [(str(selected_patient_id), "doctor")]


@pytest.mark.anyio
async def test_yesterday_symptom_search_returns_only_authorized_match():
    doctor_id = _doctor_id()
    patient_id = _add_patient(doctor_id, "محمود علي")
    yesterday = datetime.now(timezone.utc) - timedelta(days=1)
    with SessionLocal() as db:
        visit = Visit(doctor_id=doctor_id, patient_id=patient_id, visit_date=yesterday)
        db.add(visit)
        db.flush()
        session = PatientOnboardingSession(patient_id=patient_id, visit_id=visit.id, status="completed", stage="completed", opening_message="زيارة")
        db.add(session)
        db.flush()
        db.add(PatientReportedVisitReport(
            session_id=session.id,
            patient_id=patient_id,
            visit_id=visit.id,
            report_json={"symptoms": {"values": ["وجع في البطن"]}},
        ))
        db.commit()
    service = DoctorAssistantService(FakeAnswerService())
    with SessionLocal() as db:
        result = await service.answer(db, doctor_id, DoctorAssistantIn(question="كان عندي مريض امبارح بيشتكي من وجع بطن، فاكر اسمه؟"))
    assert result.patient_id == patient_id
    assert "محمود علي" in result.answer


@pytest.mark.anyio
async def test_doctor_home_patient_list_can_filter_today_by_visit_date():
    doctor_id = _doctor_id()
    today_patient_id = _add_patient(doctor_id, "مريض اليوم")
    yesterday_patient_id = _add_patient(doctor_id, "مريض امبارح")
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        db.add(Visit(doctor_id=doctor_id, patient_id=today_patient_id, visit_date=now))
        db.add(Visit(doctor_id=doctor_id, patient_id=yesterday_patient_id, visit_date=now - timedelta(days=1)))
        db.commit()
    service = DoctorAssistantService(FakeAnswerService())
    with SessionLocal() as db:
        result = await service.answer(db, doctor_id, DoctorAssistantIn(question="إيه أسامي المرضى اللي جم النهارده؟"))
    assert "مريض اليوم" in result.answer
    assert "مريض امبارح" not in result.answer
