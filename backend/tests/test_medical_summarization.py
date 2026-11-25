import asyncio
import json
import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session as SQLAlchemySession
from uuid import UUID
from fastapi.testclient import TestClient

from app.api.doctor import get_medical_summarization_service, get_speech_to_text_service
from app.core.config import Settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models import CarePlan, DoctorPatientLink, DoctorProfile, FollowUpTask, MedicationInstruction, TaskStatus, User, UserRole, Visit, VisitStatus
from app.schemas.api import MedicalSummaryPayload
from app.services.medical_summarization import (
    MedicalSummarizationService,
    SummarizationInvalidOutputError,
    SummarizationProviderError,
    SummarizationRateLimitError,
    SummarizationTimeoutError,
    SummarizationTruncatedError,
)
from app.services.medical_prompts import SYSTEM_PROMPT, user_prompt
from app.services.speech_to_text import SpeechToTextService
from tests.test_speech import FakeGroq, WAV, _doctor_and_visit
from tests.test_api import login


def _enabled_settings():
    return Settings(medical_summarization_enabled=True)


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


class FakeOpenRouterClient:
    def __init__(self, content, finish_reason="stop", status_code=200):
        self.content = content
        self.finish_reason = finish_reason
        self.status_code = status_code
        self.calls = []

    async def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return httpx.Response(
            self.status_code,
            json={"choices": [{"finish_reason": self.finish_reason, "message": {"content": self.content}}]},
            request=httpx.Request("POST", url),
        )

    async def aclose(self):
        return None


SUMMARY_JSON = """{
  "symptoms_positive": ["دوخة", "صداع"],
  "symptoms_negative": ["سخونية", "ألم في الصدر"],
  "symptoms_duration": "3 أيام",
  "medical_history": [],
  "patient_medications": [{"name": "باراسيتامول", "dose": "500 مجم", "quantity": "قرص واحد", "frequency": null, "time_taken": "امبارح", "source_text": "أخدت قرص باراسيتامول"}],
  "doctor_prescribed_medications": [],
  "requested_tests": ["صورة دم كاملة CBC", "ضغط الدم"],
  "doctor_instructions": ["متبدأش أي علاج جديد من نفسك"],
  "follow_up": "بعد 3 أيام ومعاك نتيجة التحليل",
  "uncertain_information": [],
  "summary_ar": "المريض ذكر دوخة وصداع لمدة 3 أيام."
}"""


def test_openrouter_service_sends_structured_arabic_request():
    client = FakeOpenRouterClient(SUMMARY_JSON)
    settings = Settings(openrouter_api_key="test-key", openrouter_model="nvidia/nemotron-3.5-lightning:free")
    service = MedicalSummarizationService(settings=settings, client=client)
    result = __import__("asyncio").run(service.summarize("المريض: لدي دوخة وصداع"))
    assert result.summary_ar.startswith("المريض")
    assert result.symptoms_positive == ["دوخة", "صداع"]
    _url, request = client.calls[0]
    assert request["json"]["model"] == "nvidia/nemotron-3.5-lightning:free"
    assert request["json"]["temperature"] == 0.2
    assert request["json"]["max_tokens"] == 3000
    assert request["json"]["reasoning"] == {"enabled": False}
    assert "المريض: لدي دوخة وصداع" in request["json"]["messages"][1]["content"]
    assert "تعب عند الوقوف فجأة" in SYSTEM_PROMPT
    assert "قياس ضغط الدم" in SYSTEM_PROMPT
    assert "uncertainty_details" in user_prompt("نص اصطناعي")
    assert result.patient_medications[0].provenance == "patient_reported"


def test_complete_extraction_fields_survive_validation_and_normalization():
    complete = json.loads(SUMMARY_JSON)
    complete["symptoms_positive"] = ["دوخة", "صداع", "تعب عند الوقوف فجأة"]
    complete["symptoms_negative"] = ["لا ألم في الصدر", "لا يوجد ألم بالصدر", "لا توجد سخونية"]
    complete["summary_ar"] = "دوخة وصداع وتعب عند الوقوف منذ 3 أيام، مع متابعة بعد 3 أيام."
    complete["doctor_prescribed_medications"] = [{"name": "دواء مقترح", "confirmed_by_doctor": True}]
    complete["medical_tasks"] = [{"title": "صورة دم كاملة", "description": None, "category": "laboratory_test", "due_date": None, "source_text": None, "confirmed_by_doctor": True}]
    complete["follow_up_plan"] = {"interval_text": "بعد 3 أيام", "instructions": "إحضار النتيجة", "follow_up_date": None, "confirmed_by_doctor": True}
    transcript = (
        "أنا بقالي تلات أيام حاسس بدوخة وصداع وبحس بتعب لما أقف فجأة. "
        "أنا خدت قرص باراسيتامول 500 مجم امبارح من نفسي. "
        "هنقيس ضغط الدم وعايزك تعمل تحليل صورة دم كاملة. ارجع بعد تلات أيام ومعاك نتيجة التحليل."
    )
    result = asyncio.run(
        MedicalSummarizationService(Settings(openrouter_api_key="test-key"), FakeOpenRouterClient(json.dumps(complete, ensure_ascii=False))).summarize(transcript)
    )
    assert result.symptoms_positive == ["دوخة", "صداع", "تعب عند الوقوف فجأة"]
    assert result.symptoms_negative == ["لا ألم في الصدر", "لا توجد سخونية"]
    assert result.symptoms_duration == "3 أيام"
    reported = result.patient_medications[0]
    assert reported.name == "باراسيتامول"
    assert reported.dose == "500 مجم"
    assert reported.quantity == "قرص واحد"
    assert reported.frequency is None
    assert reported.time_taken == "امبارح"
    assert reported.source_text == "أخدت قرص باراسيتامول"
    assert reported.provenance == "patient_reported"
    assert reported.confirmed_by_doctor is False
    assert result.requested_tests == ["صورة دم كاملة CBC", "ضغط الدم"]
    assert result.follow_up == "بعد 3 أيام ومعاك نتيجة التحليل"
    assert result.doctor_prescribed_medications[0].confirmed_by_doctor is False
    assert result.medical_tasks[0].confirmed_by_doctor is False
    assert result.follow_up_plan and result.follow_up_plan.confirmed_by_doctor is False


def test_transcription_ambiguity_is_not_silently_corrected():
    ambiguous = json.loads(SUMMARY_JSON)
    ambiguous["doctor_instructions"] = ["متبدأش أي علاج جديد من نفسك"]
    ambiguous["uncertain_information"] = []
    transcript = "الدكتور قال متبدأش أي علاقة جديدة من نفسك."
    result = asyncio.run(
        MedicalSummarizationService(Settings(openrouter_api_key="test-key"), FakeOpenRouterClient(json.dumps(ambiguous, ensure_ascii=False))).summarize(transcript)
    )
    assert result.doctor_instructions == []
    assert any(item.category == "transcription" for item in result.uncertainty_details)
    assert any("علاقة جديدة من نفسك" in item.source_text for item in result.uncertainty_details)


def test_missing_structured_values_are_flagged_from_transcript_without_invention():
    inconsistent = json.loads(SUMMARY_JSON)
    inconsistent["symptoms_duration"] = None
    inconsistent["follow_up"] = None
    inconsistent["patient_medications"][0]["dose"] = None
    inconsistent["patient_medications"][0]["quantity"] = None
    inconsistent["patient_medications"][0]["source_text"] = "خدت قرص باراسيتامول 500 مجم امبارح"
    transcript = "بقالي تلات أيام تعبان. خدت قرص باراسيتامول 500 مجم امبارح. ارجع بعد تلات أيام."
    result = asyncio.run(
        MedicalSummarizationService(Settings(openrouter_api_key="test-key"), FakeOpenRouterClient(json.dumps(inconsistent, ensure_ascii=False))).summarize(transcript)
    )
    assert result.symptoms_duration is None
    assert result.follow_up is None
    assert result.patient_medications[0].dose is None
    assert {item.category for item in result.uncertainty_details} >= {"duration", "follow_up", "medication"}


def test_older_draft_without_new_optional_fields_remains_valid():
    old = MedicalSummaryPayload.model_validate(json.loads(SUMMARY_JSON))
    assert old.uncertainty_details == []
    assert old.patient_medications[0].provenance is None


def test_openrouter_invalid_and_truncated_output_is_rejected():
    settings = Settings(openrouter_api_key="test-key")
    invalid = MedicalSummarizationService(settings=settings, client=FakeOpenRouterClient("not json"))
    with pytest.raises(SummarizationInvalidOutputError):
        __import__("asyncio").run(invalid.summarize("نص اصطناعي"))
    truncated = MedicalSummarizationService(settings=settings, client=FakeOpenRouterClient(SUMMARY_JSON, finish_reason="length"))
    with pytest.raises(SummarizationTruncatedError):
        __import__("asyncio").run(truncated.summarize("نص اصطناعي"))


def test_summary_schema_rejects_missing_fields_and_invalid_types():
    valid = json.loads(SUMMARY_JSON)
    with pytest.raises(ValidationError):
        MedicalSummaryPayload.model_validate({"summary_ar": "ملخص"})
    valid["symptoms_positive"] = "دوخة"
    with pytest.raises(ValidationError):
        MedicalSummaryPayload.model_validate(valid)
    valid = json.loads(SUMMARY_JSON)
    valid["patient_medications"][0]["dose"] = 500
    with pytest.raises(ValidationError):
        MedicalSummaryPayload.model_validate(valid)


def test_openrouter_failure_modes_are_safe_and_retry_is_bounded():
    settings = Settings(openrouter_api_key="test-key")
    for content in ("", "{}", '{"symptoms_positive": 1}', f"extra text {SUMMARY_JSON}"):
        with pytest.raises(SummarizationInvalidOutputError):
            asyncio.run(MedicalSummarizationService(settings, FakeOpenRouterClient(content)).summarize("نص اصطناعي"))
    missing_model = FakeOpenRouterClient(SUMMARY_JSON, status_code=404)
    with pytest.raises(SummarizationProviderError):
        asyncio.run(MedicalSummarizationService(settings, missing_model).summarize("نص اصطناعي"))
    assert len(missing_model.calls) == 1
    rate_limited = FakeOpenRouterClient(SUMMARY_JSON, status_code=429)
    with pytest.raises(SummarizationRateLimitError):
        asyncio.run(MedicalSummarizationService(settings, rate_limited).summarize("نص اصطناعي"))
    assert len(rate_limited.calls) == 2
    unavailable = FakeOpenRouterClient(SUMMARY_JSON, status_code=503)
    with pytest.raises(SummarizationProviderError):
        asyncio.run(MedicalSummarizationService(settings, unavailable).summarize("نص اصطناعي"))
    assert len(unavailable.calls) == 2
    invalid_key = FakeOpenRouterClient(SUMMARY_JSON, status_code=401)
    with pytest.raises(SummarizationProviderError):
        asyncio.run(MedicalSummarizationService(settings, invalid_key).summarize("نص اصطناعي"))
    assert len(invalid_key.calls) == 1

    class TimeoutClient:
        calls = 0

        async def post(self, *_args, **_kwargs):
            self.calls += 1
            raise httpx.ReadTimeout("timeout")

    timeout = TimeoutClient()
    with pytest.raises(SummarizationTimeoutError):
        asyncio.run(MedicalSummarizationService(settings, timeout).summarize("نص اصطناعي"))
    assert timeout.calls == 2


def test_transcription_creates_ai_draft_edit_and_approval(client, monkeypatch):
    doctor_token, patient_token, visit_id = _doctor_and_visit(client)
    headers = {"Authorization": f"Bearer {doctor_token}"}
    fake_speech = SpeechToTextService(settings=Settings(groq_api_key="test-key"), client=type("G", (), {"audio": type("A", (), {"transcriptions": type("T", (), {"create": lambda self, **_: {"text": "محادثة عربية اصطناعية"}})()})()})())
    fake_summary = type("Summary", (), {"summarize": lambda self, _text: __import__("asyncio").sleep(0, result=MedicalSummaryPayload.model_validate(__import__("json").loads(SUMMARY_JSON)))})()
    monkeypatch.setattr("app.api.doctor.get_settings", _enabled_settings)
    app.dependency_overrides[get_speech_to_text_service] = lambda: fake_speech
    app.dependency_overrides[get_medical_summarization_service] = lambda: fake_summary
    try:
        response = client.post(f"/api/v1/doctor/visits/{visit_id}/transcribe", headers=headers, files={"file": ("recording.wav", WAV, "audio/wav")})
        assert response.status_code == 200, response.text
        assert response.json()["summary_status"] == "ready"
        assert response.json()["summary"]["symptoms_positive"] == ["دوخة", "صداع"]
        draft = client.get(f"/api/v1/doctor/visits/{visit_id}/summary", headers=headers)
        assert draft.status_code == 200 and draft.json()["status"] == "draft"
        assert client.get("/api/v1/sync/state", headers={"Authorization": f"Bearer {patient_token}"}).json()["visits"] == []
        assert client.get(f"/api/v1/doctor/visits/{visit_id}/summary", headers={"Authorization": f"Bearer {patient_token}"}).status_code == 403
        assert client.get(f"/api/v1/doctor/visits/{visit_id}/summary").status_code == 401
        with SessionLocal() as db:
            other = User(email="summary-other-doctor@example.com", display_name="Other Doctor", password_hash=hash_password("Doctor123!"), role=UserRole.DOCTOR)
            db.add(other)
            db.flush()
            db.add(DoctorProfile(user_id=other.id, specialty="Testing"))
            db.commit()
        other_headers = {"Authorization": f"Bearer {login(client, 'summary-other-doctor@example.com', 'Doctor123!')}"}
        assert client.get(f"/api/v1/doctor/visits/{visit_id}/summary", headers=other_headers).status_code == 404
        assert client.put(f"/api/v1/doctor/visits/{visit_id}/summary", headers=other_headers, json={"summary": draft.json()["summary"], "expected_updated_at": draft.json()["updated_at"]}).status_code == 404
        assert client.post(f"/api/v1/doctor/visits/{visit_id}/approve", headers=other_headers).status_code == 404
        edited = draft.json()["summary"]
        edited["summary_ar"] = "مراجعة الطبيب للمسودة"
        saved = client.put(f"/api/v1/doctor/visits/{visit_id}/summary", headers=headers, json={"summary": edited, "expected_updated_at": draft.json()["updated_at"]})
        assert saved.status_code == 200
        assert saved.json()["summary"]["summary_ar"] == "مراجعة الطبيب للمسودة"
        stale = client.put(f"/api/v1/doctor/visits/{visit_id}/summary", headers=headers, json={"summary": edited, "expected_updated_at": draft.json()["updated_at"]})
        assert stale.status_code == 409
        assert client.post(f"/api/v1/doctor/visits/{visit_id}/approve", headers=headers, json={"expected_updated_at": draft.json()["updated_at"]}).status_code == 409
        assert client.post(f"/api/v1/doctor/visits/{visit_id}/transcribe", headers=headers, files={"file": ("recording.wav", WAV, "audio/wav")}).json()["summary"]["summary_ar"] == "مراجعة الطبيب للمسودة"
        assert client.post(f"/api/v1/doctor/visits/{visit_id}/approve", headers=headers, json={"expected_updated_at": saved.json()["updated_at"]}).status_code == 200
        assert client.post(f"/api/v1/doctor/visits/{visit_id}/approve", headers=headers).status_code == 409
        patient_state = client.get("/api/v1/sync/state", headers={"Authorization": f"Bearer {patient_token}"}).json()
        assert patient_state["visits"][0]["approved"] is True
        assert patient_state["visits"][0]["summary"]["doctorNotes"] == "مراجعة الطبيب للمسودة"
        approved = client.get(f"/api/v1/doctor/visits/{visit_id}/summary", headers=headers).json()
        assert approved["status"] == "approved" and approved["approved_at"]
    finally:
        app.dependency_overrides.pop(get_speech_to_text_service, None)
        app.dependency_overrides.pop(get_medical_summarization_service, None)


def test_uncertainty_requires_doctor_acknowledgement_and_approved_mapping_is_complete(client, monkeypatch):
    doctor_token, patient_token, visit_id = _doctor_and_visit(client)
    headers = {"Authorization": f"Bearer {doctor_token}"}
    payload = json.loads(SUMMARY_JSON)
    warning = "قد يحتوي النص الخام على لفظ طبي غير واضح."
    payload["uncertain_information"] = [warning]
    payload["uncertainty_details"] = [{
        "category": "transcription",
        "message": warning,
        "source_text": "متبدأش أي علاقة جديدة من نفسك",
    }]

    class SummaryWithWarning:
        async def summarize(self, _text):
            return MedicalSummaryPayload.model_validate(payload)

    app.dependency_overrides[get_speech_to_text_service] = lambda: SpeechToTextService(Settings(groq_api_key="test-key"), FakeGroq())
    app.dependency_overrides[get_medical_summarization_service] = lambda: SummaryWithWarning()
    monkeypatch.setattr("app.api.doctor.get_settings", _enabled_settings)
    try:
        response = client.post(f"/api/v1/doctor/visits/{visit_id}/transcribe", headers=headers, files={"file": ("recording.wav", WAV, "audio/wav")})
        assert response.status_code == 200
        updated_at = response.json()["summary_updated_at"]
        assert client.post(
            f"/api/v1/doctor/visits/{visit_id}/approve",
            headers=headers,
            json={"expected_updated_at": updated_at},
        ).status_code == 409
        assert client.get("/api/v1/sync/state", headers={"Authorization": f"Bearer {patient_token}"}).json()["visits"] == []

        approved = client.post(
            f"/api/v1/doctor/visits/{visit_id}/approve",
            headers=headers,
            json={"expected_updated_at": updated_at, "acknowledge_uncertainty": True},
        )
        assert approved.status_code == 200
        patient_visit = client.get("/api/v1/sync/state", headers={"Authorization": f"Bearer {patient_token}"}).json()["visits"][0]
        assert "الجرعة: 500 مجم" in patient_visit["summary"]["previousMedications"]
        assert "الكمية: قرص واحد" in patient_visit["summary"]["previousMedications"]
        assert "فحص أو قياس مطلوب: ضغط الدم" in patient_visit["summary"]["doctorInstructions"]
        assert "المتابعة: بعد 3 أيام" in patient_visit["summary"]["doctorInstructions"]
    finally:
        app.dependency_overrides.pop(get_speech_to_text_service, None)
        app.dependency_overrides.pop(get_medical_summarization_service, None)


def test_structured_prescription_task_follow_up_end_to_end(client, monkeypatch):
    doctor_token, patient_token, visit_id = _doctor_and_visit(client)
    headers = {"Authorization": f"Bearer {doctor_token}"}
    candidate = json.loads(SUMMARY_JSON)
    candidate["patient_medications"] = [{
        "name": "باراسيتامول",
        "strength": "500 مجم",
        "dose": "قرص واحد",
        "quantity": "قرص واحد",
        "frequency": None,
        "time_taken": "أمس",
        "source_text": "أخذت قرص باراسيتامول 500 مجم أمس من نفسي",
        "provenance": "patient_reported",
    }]
    candidate["doctor_prescribed_medications"] = [{
        "name": "دواء اختباري",
        "strength": "250 مجم",
        "dose": None,
        "dose_unit": None,
        "quantity": None,
        "frequency": None,
        "duration": None,
        "administration_instructions": None,
        "start_date": None,
        "end_date": None,
        "time_taken": None,
        "source_text": "الطبيب: دواء اختباري 250 مجم",
        "provenance": "doctor_prescribed",
        "confirmed_by_doctor": False,
    }]
    candidate["medical_tasks"] = [{
        "title": "تحليل صورة دم كاملة CBC",
        "description": "إجراء صورة دم كاملة وإحضار النتيجة",
        "category": "laboratory_test",
        "due_date": None,
        "source_text": "عايزك تعمل تحليل صورة دم كاملة",
        "confirmed_by_doctor": False,
    }]
    candidate["follow_up_plan"] = {
        "interval_text": "بعد 5 أيام",
        "instructions": "إحضار نتيجة التحليل",
        "follow_up_date": None,
        "confirmed_by_doctor": False,
    }

    class StructuredSummary:
        async def summarize(self, _text):
            return MedicalSummaryPayload.model_validate(candidate)

    app.dependency_overrides[get_speech_to_text_service] = lambda: SpeechToTextService(Settings(groq_api_key="test-key"), FakeGroq())
    app.dependency_overrides[get_medical_summarization_service] = lambda: StructuredSummary()
    monkeypatch.setattr("app.api.doctor.get_settings", _enabled_settings)
    try:
        generated = client.post(f"/api/v1/doctor/visits/{visit_id}/transcribe", headers=headers, files={"file": ("recording.wav", WAV, "audio/wav")})
        assert generated.status_code == 200
        draft = generated.json()["summary"]
        assert client.get("/api/v1/sync/state", headers={"Authorization": f"Bearer {patient_token}"}).json()["visits"] == []
        assert client.post(
            f"/api/v1/doctor/visits/{visit_id}/approve",
            headers=headers,
            json={"expected_updated_at": generated.json()["summary_updated_at"]},
        ).status_code == 409

        prescription = draft["doctor_prescribed_medications"][0]
        prescription.update({
            "dose": "قرص واحد",
            "quantity": "10 أقراص",
            "frequency": "كل 8 ساعات",
            "duration": "5 أيام",
            "administration_instructions": "بعد الطعام",
            "confirmed_by_doctor": True,
        })
        draft["medical_tasks"][0]["confirmed_by_doctor"] = True
        draft["follow_up_plan"]["confirmed_by_doctor"] = True
        saved = client.put(
            f"/api/v1/doctor/visits/{visit_id}/summary",
            headers=headers,
            json={"summary": draft, "expected_updated_at": generated.json()["summary_updated_at"]},
        )
        assert saved.status_code == 200, saved.text
        approved = client.post(
            f"/api/v1/doctor/visits/{visit_id}/approve",
            headers=headers,
            json={"expected_updated_at": saved.json()["updated_at"]},
        )
        assert approved.status_code == 200, approved.text

        with SessionLocal() as db:
            plan = db.query(CarePlan).filter_by(visit_id=UUID(visit_id)).one()
            prescriptions = db.query(MedicationInstruction).filter_by(care_plan_id=plan.id).all()
            tasks = db.query(FollowUpTask).filter_by(care_plan_id=plan.id).all()
            assert plan.status == "approved"
            assert plan.follow_up_interval_text == "بعد 5 أيام"
            assert plan.follow_up_instructions == "إحضار نتيجة التحليل"
            assert plan.follow_up_date is None
            assert len(prescriptions) == 1
            assert prescriptions[0].medication_name == "دواء اختباري"
            assert prescriptions[0].strength_text == "250 مجم"
            assert prescriptions[0].dosage_text == "قرص واحد"
            assert prescriptions[0].quantity_text == "10 أقراص"
            assert prescriptions[0].frequency_text == "كل 8 ساعات"
            assert prescriptions[0].duration_text == "5 أيام"
            assert prescriptions[0].confirmed_by_doctor is True
            assert prescriptions[0].status == "approved"
            assert len(tasks) == 1 and tasks[0].title == "تحليل صورة دم كاملة CBC"

        patient_state = client.get("/api/v1/sync/state", headers={"Authorization": f"Bearer {patient_token}"}).json()
        patient_visit = patient_state["visits"][0]
        assert len(patient_visit["summary"]["prescribedMedications"]) == 1
        assert patient_visit["summary"]["prescribedMedications"][0]["name"] == "دواء اختباري"
        assert patient_visit["summary"]["followUpInterval"] == "بعد 5 أيام"
        assert patient_visit["summary"]["followUpDate"] == ""
        assert patient_state["tasks"][0]["category"] == "laboratory_test"
        task_id = patient_state["tasks"][0]["id"]

        with SessionLocal() as db:
            other_patient = User(email="other-task-patient@example.com", display_name="Other Patient", password_hash=hash_password("Patient123!"), role=UserRole.PATIENT)
            db.add(other_patient)
            db.commit()
        other_patient_token = login(client, "other-task-patient@example.com", "Patient123!")
        assert client.patch(f"/api/v1/patient/tasks/{task_id}", headers={"Authorization": f"Bearer {other_patient_token}"}, json={"status": "completed"}).status_code == 404
        assert client.post(f"/api/v1/doctor/visits/{visit_id}/approve", headers={"Authorization": f"Bearer {patient_token}"}).status_code == 403
        assert client.patch(f"/api/v1/patient/tasks/{task_id}", headers={"Authorization": f"Bearer {patient_token}"}, json={"status": "completed"}).status_code == 200
        doctor_state = client.get("/api/v1/sync/state", headers=headers).json()
        assert next(item for item in doctor_state["tasks"] if item["id"] == task_id)["status"] == "completed"

        with SessionLocal() as db:
            patient_id = db.get(Visit, UUID(visit_id)).patient_id
            other_doctor = User(email="other-plan-doctor@example.com", display_name="Other Doctor", password_hash=hash_password("Doctor123!"), role=UserRole.DOCTOR)
            db.add(other_doctor)
            db.flush()
            db.add(DoctorProfile(user_id=other_doctor.id, specialty="Testing"))
            db.add(DoctorPatientLink(doctor_id=other_doctor.id, patient_id=patient_id))
            other_visit = Visit(doctor_id=other_doctor.id, patient_id=patient_id, status=VisitStatus.APPROVED)
            db.add(other_visit)
            db.flush()
            other_plan = CarePlan(visit_id=other_visit.id, patient_id=patient_id, doctor_id=other_doctor.id, status="approved")
            db.add(other_plan)
            db.flush()
            other_task = FollowUpTask(care_plan_id=other_plan.id, patient_id=patient_id, title="مهمة طبيب آخر", category="medical_investigation", task_type="medical_investigation", description="مهمة طبيب آخر", status=TaskStatus.PENDING)
            db.add(other_task)
            db.commit()
            other_visit_id = str(other_visit.id)
            other_task_id = str(other_task.id)
        isolated_doctor_state = client.get("/api/v1/sync/state", headers=headers).json()
        assert all(item["id"] != other_visit_id for item in isolated_doctor_state["visits"])
        assert all(item["id"] != other_task_id for item in isolated_doctor_state["tasks"])

        assert client.post(f"/api/v1/doctor/visits/{visit_id}/approve", headers=headers).status_code == 409
        with SessionLocal() as db:
            plan = db.query(CarePlan).filter_by(visit_id=UUID(visit_id)).one()
            assert db.query(MedicationInstruction).filter_by(care_plan_id=plan.id).count() == 1
            assert db.query(FollowUpTask).filter_by(care_plan_id=plan.id).count() == 1
    finally:
        app.dependency_overrides.pop(get_speech_to_text_service, None)
        app.dependency_overrides.pop(get_medical_summarization_service, None)


def test_failed_summarization_preserves_transcript_and_retry(client, monkeypatch):
    doctor_token, _patient_token, visit_id = _doctor_and_visit(client)
    headers = {"Authorization": f"Bearer {doctor_token}"}
    speech = SpeechToTextService(settings=Settings(groq_api_key="test-key"), client=type("G", (), {"audio": type("A", (), {"transcriptions": type("T", (), {"create": lambda self, **_: {"text": "نص محفوظ لإعادة المحاولة"}})()})()})())

    class FailingSummary:
        async def summarize(self, _text):
            raise SummarizationRateLimitError("test")

    class WorkingSummary:
        async def summarize(self, _text):
            return MedicalSummaryPayload.model_validate(__import__("json").loads(SUMMARY_JSON))

    monkeypatch.setattr("app.api.doctor.get_settings", _enabled_settings)
    app.dependency_overrides[get_speech_to_text_service] = lambda: speech
    app.dependency_overrides[get_medical_summarization_service] = lambda: FailingSummary()
    try:
        response = client.post(f"/api/v1/doctor/visits/{visit_id}/transcribe", headers=headers, files={"file": ("recording.wav", WAV, "audio/wav")})
        assert response.status_code == 200
        assert response.json()["summary_status"] == "failed"
        draft = client.get(f"/api/v1/doctor/visits/{visit_id}/summary", headers=headers).json()
        assert draft["transcript"] == "نص محفوظ لإعادة المحاولة"
        app.dependency_overrides[get_medical_summarization_service] = lambda: WorkingSummary()
        retried = client.post(f"/api/v1/doctor/visits/{visit_id}/summary/retry", headers=headers)
        assert retried.status_code == 200
        assert retried.json()["status"] == "draft"
    finally:
        app.dependency_overrides.pop(get_speech_to_text_service, None)
        app.dependency_overrides.pop(get_medical_summarization_service, None)


def test_summarization_accepts_existing_and_future_patient_accounts(client, monkeypatch):
    doctor_token, patient_token, visit_id = _doctor_and_visit(client)
    calls = []

    class CountingSummary:
        async def summarize(self, transcript):
            calls.append(transcript)
            return MedicalSummaryPayload.model_validate(json.loads(SUMMARY_JSON))

    app.dependency_overrides[get_speech_to_text_service] = lambda: SpeechToTextService(Settings(groq_api_key="test-key"), FakeGroq())
    app.dependency_overrides[get_medical_summarization_service] = lambda: CountingSummary()
    monkeypatch.setattr("app.api.doctor.get_settings", _enabled_settings)
    headers = {"Authorization": f"Bearer {doctor_token}"}
    try:
        with SessionLocal() as db:
            visit = db.get(Visit, UUID(visit_id))
            visit.is_synthetic = False
            db.get(User, visit.patient_id).email = "existing-patient@example.org"
            db.commit()
        response = client.post(f"/api/v1/doctor/visits/{visit_id}/transcribe", headers=headers, files={"file": ("recording.wav", WAV, "audio/wav")})
        assert response.status_code == 200 and response.json()["summary_status"] == "ready"
        assert len(calls) == 1

        invitation = client.post("/api/v1/doctor/patient-invitations", headers=headers, json={}).json()
        activation = client.post("/api/v1/auth/activate-patient", json={
            "invitation_code": invitation["invitation_code"],
            "email": "future-patient@example.org",
            "display_name": "Future Patient",
            "phone": "01000000012",
            "password": "Patient123!",
        })
        assert activation.status_code == 201
        future_id = activation.json()["user"]["id"]
        future_visit = client.post(f"/api/v1/doctor/patients/{future_id}/visits", headers=headers, json={"recording_consent": True}).json()["id"]
        future_result = client.post(f"/api/v1/doctor/visits/{future_visit}/transcribe", headers=headers, files={"file": ("recording.wav", WAV, "audio/wav")})
        assert future_result.status_code == 200 and future_result.json()["summary_status"] == "ready"
        assert len(calls) == 2
        assert client.post(f"/api/v1/doctor/visits/{visit_id}/summary/retry", headers={"Authorization": f"Bearer {patient_token}"}).status_code == 403
    finally:
        app.dependency_overrides.pop(get_speech_to_text_service, None)
        app.dependency_overrides.pop(get_medical_summarization_service, None)


def test_database_write_failure_still_returns_successful_transcript(client, monkeypatch):
    doctor_token, _patient_token, visit_id = _doctor_and_visit(client)
    monkeypatch.setattr("app.api.doctor.get_settings", _enabled_settings)
    app.dependency_overrides[get_speech_to_text_service] = lambda: SpeechToTextService(Settings(groq_api_key="test-key"), FakeGroq())
    original_commit = SQLAlchemySession.commit
    attempted = []

    def fail_once(session):
        if not attempted:
            attempted.append(True)
            raise SQLAlchemyError("test-only database failure")
        return original_commit(session)

    monkeypatch.setattr(SQLAlchemySession, "commit", fail_once)
    try:
        response = client.post(f"/api/v1/doctor/visits/{visit_id}/transcribe", headers={"Authorization": f"Bearer {doctor_token}"}, files={"file": ("recording.wav", WAV, "audio/wav")})
        assert response.status_code == 200
        assert response.json()["transcript"]
        assert response.json()["summary_status"] == "failed"
        assert client.get(f"/api/v1/doctor/visits/{visit_id}/summary", headers={"Authorization": f"Bearer {doctor_token}"}).status_code == 404
    finally:
        app.dependency_overrides.pop(get_speech_to_text_service, None)
