from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
import httpx
from groq import AsyncGroq, BadRequestError

from app.core.config import Settings
from app.db.session import SessionLocal
from app.models import Document, DoctorPatientLink, PatientOnboardingSession, PatientRecord, PatientReportedVisitReport, User, UserRole, Visit, PatientFollowUpOpportunity
from app.api.doctor_assistant_voice import DOCTOR_VOICE_GREETING
from app.schemas.rag import DoctorAssistantIn
from app.services.doctor_agent_service import (
    DOCTOR_AGENT_TOOL_DEFINITIONS,
    DoctorAgentService,
    DoctorAgentToolExecutor,
    normalize_doctor_voice_transcript,
)
from app.services.rag_answer_service import RagAnswerGroundingError


def _doctor_id() -> tuple[User, object]:
    with SessionLocal() as db:
        doctor = db.query(User).filter_by(role=UserRole.DOCTOR).first()
        return doctor, doctor.id


def _patient_with_visit(with_report: bool = False):
    doctor, doctor_id = _doctor_id()
    with SessionLocal() as db:
        patient = PatientRecord(full_name="أحمد علي", phone=f"01{uuid4().int % 10**9:09d}")
        db.add(patient)
        db.flush()
        db.add(DoctorPatientLink(doctor_id=doctor_id, patient_id=patient.id, is_active=True))
        visit = Visit(doctor_id=doctor_id, patient_id=patient.id, visit_date=datetime.now(timezone.utc))
        db.add(visit)
        db.flush()
        if with_report:
            session = PatientOnboardingSession(
                patient_id=patient.id,
                visit_id=visit.id,
                status="completed",
                stage="completed",
                opening_message="زيارة",
            )
            db.add(session)
            db.flush()
            db.add(PatientReportedVisitReport(
                session_id=session.id,
                patient_id=patient.id,
                visit_id=visit.id,
                report_json={"symptoms": {"values": ["ألم في البطن"]}},
            ))
        db.commit()
        return doctor_id, patient.id, visit.id


class FakeCompletions:
    def __init__(self, sequence):
        self.sequence = sequence
        self.calls = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        item = self.sequence[len(self.calls) - 1]
        if callable(item):
            item = item(kwargs)
        return item


class FakeClient:
    def __init__(self, completions):
        self.chat = SimpleNamespace(completions=completions)


def _tool_response(name: str, call_id: str, arguments: dict):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(
            content=None,
            tool_calls=[SimpleNamespace(
                id=call_id,
                function=SimpleNamespace(name=name, arguments=json.dumps(arguments)),
            )],
        ))]
    )


def _final_response(visit_id: str | None, abstained: bool = False):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
        content=json.dumps({
            "answer": "السجل يذكر ألمًا في البطن.",
            "source_visit_ids": [] if abstained or not visit_id else [str(visit_id)],
            "abstained": abstained,
        }, ensure_ascii=False),
        tool_calls=None,
    ))])


def agent_settings() -> Settings:
    return Settings(
        rag_enabled=False,
        rag_answer_enabled=True,
        doctor_agent_enabled=True,
        groq_api_key="test-key",
        rag_answer_model="openai/gpt-oss-120b",
    )


def test_read_tool_optional_arguments_and_strict_terminal_are_provider_compatible():
    for definition in DOCTOR_AGENT_TOOL_DEFINITIONS:
        parameters = definition["function"]["parameters"]
        properties = parameters.get("properties", {})
        if definition["function"]["strict"]:
            assert parameters.get("required") == list(properties)
        else:
            assert set(parameters.get("required", [])) <= set(properties)
        assert parameters.get("additionalProperties") is False


@pytest.mark.anyio
async def test_selected_patient_gets_approved_clinical_notes_without_patient_report():
    from app.models import CarePlan, ClinicalNote, VisitStatus
    doctor_id, patient_id, visit_id = _patient_with_visit()
    with SessionLocal() as db:
        visit = db.get(Visit, visit_id); visit.status = VisitStatus.APPROVED
        db.add(ClinicalNote(visit_id=visit_id, symptoms="دوخة مسجلة بواسطة الطبيب"))
        db.add(CarePlan(visit_id=visit_id, patient_id=patient_id, doctor_id=doctor_id, status="approved"))
        db.commit()
        executor = DoctorAgentToolExecutor(db, doctor_id, current_patient_id=patient_id)
        records = await executor.execute("get_patient_reports", {})
        assert records["records"][0]["source"] == "approved_medical_visit"
        assert "دوخة" in records["records"][0]["content"]
        fallback = await executor.execute("search_patient_reports", {"query": "كان بيعاني من إيه"})
        assert fallback["records"] and fallback["exact_match"] is False


@pytest.mark.anyio
async def test_intake_only_complaint_is_available_but_never_marked_approved():
    doctor_id, patient_id, visit_id = _patient_with_visit()
    with SessionLocal() as db:
        visit = db.get(Visit, visit_id); visit.chief_complaint = "دوخة وقت الحجز"
        db.commit()
        result = await DoctorAgentToolExecutor(db, doctor_id, current_patient_id=patient_id).execute("get_patient_reports", {})
    assert result["records"][0]["source"] == "visit_metadata"
    assert result["records"][0]["clinical_verification"] == "unverified"
    assert "دوخة" in result["records"][0]["content"]


@pytest.mark.anyio
async def test_turn_budget_cancels_slow_provider_instead_of_waiting_each_round():
    import asyncio
    from app.services.rag_answer_provider import RagAnswerTimeoutError
    doctor_id, _, _ = _patient_with_visit()
    class Slow:
        async def create(self, **kwargs):
            await asyncio.sleep(10)
    settings = agent_settings().model_copy(update={"doctor_agent_deadline_seconds": 0.02})
    with SessionLocal() as db:
        with pytest.raises(RagAnswerTimeoutError, match="budget"):
            await DoctorAgentService(settings, FakeClient(Slow())).handle_doctor_agent_request(db, doctor_id, DoctorAssistantIn(question="مين آخر مريض؟"))


def test_sources_preserve_multiple_followup_reports_for_the_same_visit():
    visit_id, patient_id = uuid4(), uuid4()
    report_ids = [uuid4(), uuid4()]
    evidence = [{"visit_id": str(visit_id), "report_id": str(report_id), "content": "تقرير متابعة تجريبي", "source": "confirmed_patient_report", "clinical_verification": "unverified", "source_version": 1} for report_id in report_ids]
    result = DoctorAgentService(agent_settings())._build_final_answer(
        "المتابعة اتغيرت إزاي؟", _final_response(visit_id).choices[0].message,
        evidence, patient_id, [], [], False,
    )
    assert {item.report_id for item in result.sources} == set(report_ids)


@pytest.mark.parametrize("terminal", ["submit_doctor_answer", "json"])
@pytest.mark.anyio
async def test_registered_terminal_answer_is_validated_against_authorized_tool_results(terminal):
    doctor_id, patient_id, _ = _patient_with_visit()
    completions = FakeCompletions([
        _tool_response("list_doctor_patients", "list", {"limit": 20}),
        _tool_response(terminal, "final", {
            "answer": "عندك مريض مرتبط بحسابك.", "source_visit_ids": [], "abstained": False,
        }),
    ])
    with SessionLocal() as db:
        result = await DoctorAgentService(agent_settings(), FakeClient(completions)).handle_doctor_agent_request(
            db, doctor_id, DoctorAssistantIn(question="مين المرضى بتوعي؟")
        )
    assert result.patient_choices[0].patient_id == patient_id


@pytest.mark.anyio
async def test_invalid_terminal_citation_repairs_once_using_only_authorized_results():
    doctor_id, patient_id, _ = _patient_with_visit()
    completions = FakeCompletions([
        _tool_response("list_doctor_patients", "list", {}),
        _tool_response("submit_doctor_answer", "final", {
            "answer": "عندك مريض مرتبط بحسابك.", "source_visit_ids": [str(patient_id)], "abstained": False,
        }),
        _final_response(None),
    ])
    with SessionLocal() as db:
        result = await DoctorAgentService(agent_settings(), FakeClient(completions)).handle_doctor_agent_request(
            db, doctor_id, DoctorAssistantIn(question="مين المرضى بتوعي؟")
        )
    assert result.source_visit_ids == []
    assert result.patient_choices[0].patient_id == patient_id
    assert len(completions.calls) == 3
    assert "tools" not in completions.calls[-1]
    envelope = json.loads(completions.calls[-1]["messages"][1]["content"])
    assert len(envelope["authorized_tool_results"]) == 1


@pytest.mark.anyio
async def test_terminal_citation_repair_never_accepts_a_second_unauthorized_id():
    from app.services.rag_answer_provider import RagAnswerInvalidResponseError
    doctor_id, _, _ = _patient_with_visit()
    foreign_visit = uuid4()
    completions = FakeCompletions([
        _tool_response("list_doctor_patients", "list", {}),
        _tool_response("json", "final", {"answer": "سجل تجريبي.", "source_visit_ids": [str(foreign_visit)], "abstained": False}),
        _final_response(foreign_visit),
    ])
    with SessionLocal() as db:
        with pytest.raises(RagAnswerInvalidResponseError, match="unauthorized"):
            await DoctorAgentService(agent_settings(), FakeClient(completions)).handle_doctor_agent_request(
                db, doctor_id, DoctorAssistantIn(question="مين المرضى بتوعي؟")
            )
    assert len(completions.calls) == 3


@pytest.mark.anyio
async def test_tool_protocol_failure_recovers_once_without_replaying_tools():
    doctor_id, _, _ = _patient_with_visit()
    def failed(_kwargs):
        raise BadRequestError("tool syntax failed", response=httpx.Response(400, request=httpx.Request("POST", "https://provider.invalid")), body={"error": {"code": "tool_use_failed"}})
    completions = FakeCompletions([
        _tool_response("list_doctor_patients", "list", {"limit": 20}), failed, failed, _final_response(None),
    ])
    with SessionLocal() as db:
        result = await DoctorAgentService(agent_settings(), FakeClient(completions)).handle_doctor_agent_request(
            db, doctor_id, DoctorAssistantIn(question="مين المرضى بتوعي؟")
        )
    assert result.patient_choices
    assert len(completions.calls) == 4
    assert "tools" not in completions.calls[-1]
    assert completions.calls[-1]["response_format"]["type"] == "json_schema"
    assert [message["role"] for message in completions.calls[-1]["messages"]] == ["system", "user"]
    assert len(json.loads(completions.calls[-1]["messages"][1]["content"])["authorized_tool_results"]) == 1


@pytest.mark.anyio
async def test_real_installed_sdk_serializes_reasoning_and_strict_tools_without_network():
    requests = []
    async def transport(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={"id": "mock", "object": "chat.completion", "created": 0, "model": "openai/gpt-oss-120b", "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": '{"answer":"أهلًا","source_visit_ids":[],"abstained":true}'}}]})
    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        async with AsyncGroq(api_key="synthetic-test-key", http_client=http) as sdk:
            await DoctorAgentService(agent_settings(), sdk)._complete([{"role": "user", "content": "سؤال تجريبي"}])
    assert requests[0]["reasoning_effort"] == "low"
    assert requests[0]["reasoning_format"] == "hidden"
    assert "submit_doctor_answer" in [tool["function"]["name"] for tool in requests[0]["tools"]]


@pytest.mark.anyio
async def test_explicit_name_switches_from_previous_authorized_patient_context():
    doctor_id, old_patient_id, _ = _patient_with_visit()
    with SessionLocal() as db:
        patient = PatientRecord(full_name="محمود سعيد")
        db.add(patient); db.flush()
        db.add(DoctorPatientLink(doctor_id=doctor_id, patient_id=patient.id, is_active=True)); db.commit()
        executor = DoctorAgentToolExecutor(db, doctor_id, current_patient_id=old_patient_id, settings=agent_settings())
        result = await executor.execute("get_patient_reports", {"patient_name": "محمود سعيد"})
        assert result["ok"] and result["patient_id"] == str(patient.id)
        assert executor.current_patient_id == patient.id


@pytest.mark.anyio
async def test_arabic_spelling_and_name_order_keep_selected_patient_without_rediscovery():
    doctor_id, patient_id, _ = _patient_with_visit(with_report=True)
    with SessionLocal() as db:
        executor = DoctorAgentToolExecutor(db, doctor_id, current_patient_id=patient_id)
        result = await executor.execute("get_patient_reports", {"patient_name": "علي احمد"})
        assert result["ok"] and result["patient_id"] == str(patient_id)
        assert result["records"]


@pytest.mark.anyio
async def test_unknown_explicit_name_never_defaults_to_the_only_linked_patient():
    doctor_id, _, _ = _patient_with_visit(with_report=True)
    with SessionLocal() as db:
        result = await DoctorAgentToolExecutor(db, doctor_id).execute("get_patient_reports", {"patient_name": "اسم غير موجود"})
    assert result["ok"] is False and result["code"] == "patient_not_found"


@pytest.mark.parametrize("tool", ["list_doctor_patients", "get_doctor_visits", "get_patient_reports", "get_patient_followups", "compare_patient_progress", "search_patient_reports", "get_patient_documents"])
@pytest.mark.anyio
async def test_every_registered_read_tool_returns_authorized_data(tool):
    doctor_id, patient_id, visit_id = _patient_with_visit(with_report=True)
    with SessionLocal() as db:
        report = db.query(PatientReportedVisitReport).filter_by(patient_id=patient_id).one()
        report.report_type = "followup"
        db.add(Document(owner_patient_id=patient_id, uploader_user_id=doctor_id, filename="synthetic.jpg", mime_type="image/jpeg", storage_key="synthetic.jpg"))
        db.commit()
        arguments = {"query": "ألم", "search_mode": "structured"} if tool == "search_patient_reports" else {}
        result = await DoctorAgentToolExecutor(db, doctor_id, current_patient_id=patient_id).execute(tool, arguments)
    assert result["ok"] is True
    assert result.get("records") or result.get("patients") or result.get("attachments")


def test_doctor_voice_recovers_after_provider_error_and_uses_same_grounded_agent(monkeypatch):
    from fastapi.testclient import TestClient
    from app.api import doctor_assistant_voice as voice_api
    from app.main import app
    from app.core.security import create_access_token
    from app.schemas.rag import RagAnswerOut
    from app.services.rag_answer_provider import RagAnswerProviderError
    doctor_id, patient_id, _ = _patient_with_visit()
    class Speech:
        def transcribe(self, **kwargs):
            return SimpleNamespace(text="مين المرضى بتوعي؟")
    class TTS:
        settings = SimpleNamespace(elevenlabs_output_format="mp3_44100_128")
        def _media_type(self, output): return "audio/mpeg"
        async def stream_speech(self, text):
            yield b"ID3synthetic-audio"
    class Agent:
        calls = 0
        async def handle_doctor_agent_request(self, db, user_id, payload):
            assert user_id == doctor_id and payload.patient_id == patient_id
            self.calls += 1
            if self.calls == 1: raise RagAnswerProviderError("test provider failure")
            return RagAnswerOut(question=payload.question, answer="تمت مراجعة البيانات المصرح بها.", source_visit_ids=[], sources=[], abstained=True, generated_by_model=False)
    monkeypatch.setattr(voice_api, "SpeechToTextService", Speech)
    monkeypatch.setattr(voice_api, "ElevenLabsTextToSpeechService", TTS)
    monkeypatch.setattr(voice_api, "DoctorAgentService", Agent)
    wav = b"RIFF" + b"\x00" * 4 + b"WAVE" + b"\x00" * 32
    with TestClient(app) as client:
        ticket = client.post(f"/api/v1/doctor/assistant/voice-ticket?patient_id={patient_id}", headers={"Authorization": f"Bearer {create_access_token(doctor_id, 'doctor')}"})
        assert ticket.status_code == 200
        with client.websocket_connect("/api/v1/doctor/assistant/voice") as ws:
            ws.send_json({"type": "authenticate", "ticket": ticket.json()["ticket"]})
            assert ws.receive_json()["type"] == "session_ready"
            for turn_number in (1, 2):
                turn_id = f"voice-test-{turn_number}"
                ws.send_json({"type": "turn_start", "turn_id": turn_id, "filename": "test.wav", "content_type": "audio/wav"})
                assert ws.receive_json()["type"] == "turn_accepted"
                ws.send_json({"type": "audio_chunk", "turn_id": turn_id, "sequence": 0})
                ws.send_bytes(wav)
                ws.send_json({"type": "turn_end", "turn_id": turn_id, "last_sequence": 0})
                assert ws.receive_json()["type"] == "transcribing"
                assert ws.receive_json()["type"] == "transcription_complete"
                assert ws.receive_json()["type"] == "processing"
                if turn_number == 1:
                    assert ws.receive_json()["type"] == "recoverable_error"
                    ws.send_json({"type": "ping"})
                    assert ws.receive_json()["type"] == "pong"
                else:
                    assert ws.receive_json()["type"] == "assistant_response"
                    assert ws.receive_json()["type"] == "assistant_audio_start"
                    assert ws.receive_json()["type"] == "assistant_audio_chunk"
                    assert ws.receive_bytes().startswith(b"ID3")
                    assert ws.receive_json()["type"] == "assistant_audio_end"
                    ws.send_json({"type": "replay_response"})
                    assert ws.receive_json()["type"] == "assistant_audio_start"
                    assert ws.receive_json()["type"] == "assistant_audio_chunk"
                    assert ws.receive_bytes().startswith(b"ID3")
                    assert ws.receive_json()["type"] == "assistant_audio_end"


def test_doctor_voice_credit_error_is_specific_and_session_remains_replayable(monkeypatch, caplog):
    from fastapi.testclient import TestClient
    from app.api import doctor_assistant_voice as voice_api
    from app.main import app
    from app.core.security import create_access_token
    from app.services.text_to_speech import TextToSpeechCreditsError

    _, doctor_id = _doctor_id()
    class TTS:
        settings = SimpleNamespace(elevenlabs_output_format="mp3_44100_128")
        calls = 0
        def _media_type(self, _output): return "audio/mpeg"
        async def stream_speech(self, _text):
            self.calls += 1
            if self.calls == 1:
                raise TextToSpeechCreditsError("SENSITIVE_PROVIDER_DETAILS")
            yield b"ID3synthetic-replay"
    tts = TTS()
    monkeypatch.setattr(voice_api, "ElevenLabsTextToSpeechService", lambda: tts)
    with TestClient(app) as client:
        ticket = client.post("/api/v1/doctor/assistant/voice-ticket", headers={"Authorization": f"Bearer {create_access_token(doctor_id, 'doctor')}"})
        with client.websocket_connect("/api/v1/doctor/assistant/voice") as ws:
            ws.send_json({"type": "authenticate", "ticket": ticket.json()["ticket"]})
            assert ws.receive_json()["type"] == "session_ready"
            ws.send_json({"type": "call_start"})
            assert ws.receive_json()["type"] == "assistant_response"
            assert ws.receive_json()["type"] == "assistant_audio_start"
            error = ws.receive_json()
            assert error["code"] == "voice_credits_exhausted"
            assert "SENSITIVE" not in json.dumps(error)
            ws.send_json({"type": "ping"})
            assert ws.receive_json()["type"] == "pong"
            assert tts.calls == 1, "No automatic credit-consuming retry"
            ws.send_json({"type": "replay_response"})
            assert ws.receive_json()["type"] == "assistant_audio_start"
            assert ws.receive_json()["type"] == "assistant_audio_chunk"
            assert ws.receive_bytes() == b"ID3synthetic-replay"
            assert ws.receive_json()["type"] == "assistant_audio_end"
    assert "SENSITIVE_PROVIDER_DETAILS" not in caplog.text
    assert "voice_credits_exhausted" in caplog.text


def test_voice_prescription_alias_reaches_document_open_action(monkeypatch):
    from fastapi.testclient import TestClient
    from app.api import doctor_assistant_voice as voice_api
    from app.main import app
    from app.core.security import create_access_token

    doctor_id, patient_id, _ = _patient_with_visit()
    with SessionLocal() as db:
        db.add(Document(
            owner_patient_id=patient_id,
            uploader_user_id=doctor_id,
            filename="synthetic-prescription.jpg",
            mime_type="image/jpeg",
            storage_key="synthetic-prescription.jpg",
        ))
        db.commit()

    class Speech:
        def transcribe(self, **_kwargs):
            return SimpleNamespace(text="افتحلي روشيتة أحمد علي")

    class TTS:
        settings = SimpleNamespace(elevenlabs_output_format="mp3_44100_128")
        def _media_type(self, _output): return "audio/mpeg"
        async def stream_speech(self, _text):
            yield b"ID3synthetic-audio"

    completions = FakeCompletions([])
    real_agent = DoctorAgentService(
        agent_settings().model_copy(update={"doctor_agent_enabled": False}),
        FakeClient(completions),
    )
    monkeypatch.setattr(voice_api, "SpeechToTextService", Speech)
    monkeypatch.setattr(voice_api, "ElevenLabsTextToSpeechService", TTS)
    monkeypatch.setattr(voice_api, "DoctorAgentService", lambda: real_agent)
    wav = b"RIFF" + b"\x00" * 4 + b"WAVE" + b"\x00" * 32

    with TestClient(app) as client:
        token = create_access_token(doctor_id, "doctor")
        ticket = client.post(
            f"/api/v1/doctor/assistant/voice-ticket?patient_id={patient_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert ticket.status_code == 200
        with client.websocket_connect("/api/v1/doctor/assistant/voice") as ws:
            ws.send_json({"type": "authenticate", "ticket": ticket.json()["ticket"]})
            assert ws.receive_json()["type"] == "session_ready"
            ws.send_json({"type": "turn_start", "turn_id": "voice-prescription-1", "filename": "test.wav", "content_type": "audio/wav"})
            assert ws.receive_json()["type"] == "turn_accepted"
            ws.send_json({"type": "audio_chunk", "turn_id": "voice-prescription-1", "sequence": 0})
            ws.send_bytes(wav)
            ws.send_json({"type": "turn_end", "turn_id": "voice-prescription-1", "last_sequence": 0})
            assert ws.receive_json()["type"] == "transcribing"
            assert ws.receive_json()["type"] == "transcription_complete"
            assert ws.receive_json()["type"] == "processing"
            response = ws.receive_json()
            assert response["type"] == "assistant_response"
            assert response["patient_id"] == str(patient_id)
            assert len(response["attachments"]) == 1
            assert response["ui_actions"][0]["type"] == "open_document"
            assert ws.receive_json()["type"] == "assistant_audio_start"
            assert ws.receive_json()["type"] == "assistant_audio_chunk"
            assert ws.receive_bytes().startswith(b"ID3")
            assert ws.receive_json()["type"] == "assistant_audio_end"

    assert completions.calls == []


@pytest.mark.anyio
async def test_native_tool_call_receives_definitions_and_returns_tool_result_to_model():
    doctor_id, _, visit_id = _patient_with_visit()
    completions = FakeCompletions([
        _tool_response("get_doctor_visits", "call-visits", {"limit": 1}),
        lambda kwargs: _final_response(json.loads(kwargs["messages"][-1]["content"])["records"][0]["visit_id"]),
    ])
    agent = DoctorAgentService(agent_settings(), FakeClient(completions))
    with SessionLocal() as db:
        result = await agent.handle_doctor_agent_request(db, doctor_id, DoctorAssistantIn(question="مين آخر مريض جالي؟"))

    assert result.abstained is False
    assert result.source_visit_ids == [visit_id]
    assert result.sources[0].source == "visit_metadata"
    assert result.sources[0].clinical_verification == "unverified"
    first = completions.calls[0]
    assert {item["function"]["name"] for item in first["tools"]} == {
        item["function"]["name"] for item in DOCTOR_AGENT_TOOL_DEFINITIONS
    }
    assert first["tool_choice"] == "auto"
    assert first["parallel_tool_calls"] is False
    assert first["extra_body"]["reasoning_effort"] == "low"
    assert first["reasoning_format"] == "hidden"
    assert any(message.get("role") == "tool" and message.get("tool_call_id") == "call-visits" for message in completions.calls[1]["messages"])


@pytest.mark.anyio
async def test_native_agent_accepts_fenced_json_and_normalizes_authorized_report_id():
    doctor_id, patient_id, visit_id = _patient_with_visit(with_report=True)
    with SessionLocal() as db:
        report = db.query(PatientReportedVisitReport).filter_by(patient_id=patient_id, visit_id=visit_id).one()
    fenced = "```json\n" + json.dumps({
        "answer": "Ø§Ù„Ø³Ø¬Ù„ ÙŠØ°ÙƒØ± Ø£Ù„Ù…Ù‹Ø§ ÙÙŠ Ø§Ù„Ø¨Ø·Ù†.",
        "source_visit_ids": [str(report.id)],
        "abstained": False,
    }, ensure_ascii=False) + "\n```"
    completions = FakeCompletions([
        _tool_response("get_patient_reports", "call-reports", {"patient_id": str(patient_id), "limit": 5}),
        SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=fenced, tool_calls=None))]),
    ])
    agent = DoctorAgentService(agent_settings(), FakeClient(completions))
    with SessionLocal() as db:
        result = await agent.handle_doctor_agent_request(
            db, doctor_id, DoctorAssistantIn(question="Ø£Ø­Ù…Ø¯ Ø¹Ù„ÙŠ ÙƒØ§Ù† Ø¨ÙŠØ¹Ø§Ù†ÙŠ Ù…Ù† Ø¥ÙŠÙ‡ØŸ")
        )

    assert result.source_visit_ids == [visit_id]
    assert result.abstained is False


@pytest.mark.anyio
async def test_model_can_request_sequential_tools_using_previous_result():
    doctor_id, patient_id, visit_id = _patient_with_visit(with_report=True)
    completions = FakeCompletions([
        _tool_response("list_doctor_patients", "call-list", {"limit": 20}),
        _tool_response("get_patient_reports", "call-reports", {"patient_name": "أحمد علي", "limit": 5}),
        _final_response(visit_id),
    ])
    agent = DoctorAgentService(agent_settings(), FakeClient(completions))
    with SessionLocal() as db:
        result = await agent.handle_doctor_agent_request(db, doctor_id, DoctorAssistantIn(question="أحمد علي كان بيعاني من إيه؟"))

    assert result.patient_id == patient_id
    assert result.source_visit_ids == [visit_id]
    assert len(completions.calls) == 3
    assert completions.calls[1]["messages"][-1]["role"] == "tool"
    assert completions.calls[2]["messages"][-1]["role"] == "tool"


@pytest.mark.anyio
async def test_invalid_model_tool_name_is_returned_as_safe_tool_error():
    doctor_id, _, _ = _patient_with_visit()
    completions = FakeCompletions([
        _tool_response("drop_database", "call-invalid", {}),
        _final_response(None, abstained=True),
    ])
    agent = DoctorAgentService(agent_settings(), FakeClient(completions))
    with SessionLocal() as db:
        result = await agent.handle_doctor_agent_request(db, doctor_id, DoctorAssistantIn(question="سؤال غير واضح"))

    assert result.abstained is True
    tool_message = completions.calls[1]["messages"][-1]
    assert json.loads(tool_message["content"])["code"] == "invalid_tool"


@pytest.mark.anyio
async def test_list_patients_is_allowed_as_nonclinical_grounded_result():
    doctor_id, patient_id, _ = _patient_with_visit()
    completions = FakeCompletions([
        _tool_response("list_doctor_patients", "call-list", {"limit": 20}),
        _final_response(None),
    ])
    agent = DoctorAgentService(agent_settings(), FakeClient(completions))
    with SessionLocal() as db:
        result = await agent.handle_doctor_agent_request(db, doctor_id, DoctorAssistantIn(question="مين المرضى بتوعي؟"))
    assert result.abstained is False
    assert result.source_visit_ids == []
    assert result.patient_choices[0].patient_id == patient_id


@pytest.mark.anyio
async def test_invalid_arguments_are_rejected_before_tool_execution():
    doctor_id, _, _ = _patient_with_visit()
    with SessionLocal() as db:
        executor = DoctorAgentToolExecutor(db, doctor_id, settings=agent_settings())
        result = await executor.execute("get_patient_reports", {"limit": 0, "unexpected": True})

    assert result == {
        "ok": False,
        "code": "invalid_arguments",
        "message": "Tool arguments did not match the strict schema.",
    }


@pytest.mark.anyio
async def test_unlinked_patient_scope_is_denied_by_each_native_tool():
    doctor_id, _, _ = _patient_with_visit()
    with SessionLocal() as db:
        unlinked = PatientRecord(full_name="ØºÙŠØ± Ù…Ø±ØªØ¨Ø·", phone=f"01{uuid4().int % 10**9:09d}")
        db.add(unlinked)
        db.commit()
        executor = DoctorAgentToolExecutor(db, doctor_id, settings=agent_settings())
        result = await executor.execute("get_patient_reports", {"patient_id": str(unlinked.id)})

    assert result["ok"] is False
    assert result["code"] == "unauthorized_patient"


@pytest.mark.anyio
async def test_semantic_rag_is_called_only_when_model_selects_semantic_mode():
    doctor_id, patient_id, _ = _patient_with_visit(with_report=True)

    class FakeRetrieval:
        def __init__(self):
            self.calls = []

        async def search_patient_history(self, db, requested_patient_id, question, top_k):
            self.calls.append((requested_patient_id, question, top_k))
            return [{
                "visit_id": str(uuid4()),
                "report_id": None,
                "visit_date": datetime.now(timezone.utc),
                "source": "confirmed_patient_report",
                "clinical_verification": "unverified",
                "source_version": 1,
                "similarity": 0.91,
                "content": "Ø£Ù„Ù… ÙÙŠ Ø§Ù„Ø¨Ø·Ù†",
            }]

    retrieval = FakeRetrieval()
    with SessionLocal() as db:
        executor = DoctorAgentToolExecutor(
            db,
            doctor_id,
            current_patient_id=patient_id,
            retrieval_service=retrieval,
            settings=agent_settings(),
        )
        structured = await executor.execute("search_patient_reports", {"query": "Ø£Ù„Ù…", "search_mode": "structured"})
        semantic = await executor.execute("search_patient_reports", {"query": "Ø£Ù„Ù… Ø¨Ø¹Ø¯ Ø§Ù„Ø£ÙƒÙ„", "search_mode": "semantic"})

    assert structured["search_mode"] == "structured"
    assert retrieval.calls == [(patient_id, "Ø£Ù„Ù… Ø¨Ø¹Ø¯ Ø§Ù„Ø£ÙƒÙ„", 8)]
    assert semantic["search_mode"] == "semantic"


@pytest.mark.anyio
async def test_unsafe_treatment_directive_from_model_is_rejected():
    doctor_id, _, visit_id = _patient_with_visit()
    completions = FakeCompletions([
        _tool_response("get_doctor_visits", "call-visits", {"limit": 1}),
        lambda kwargs: SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
            content=json.dumps({
                "answer": "\u062e\u062f \u0627\u0644\u062f\u0648\u0627\u0621 \u062f\u0647 \u062f\u0644\u0648\u0642\u062a\u064a.",
                "source_visit_ids": [str(visit_id)],
                "abstained": False,
            }, ensure_ascii=False),
            tool_calls=None,
        ))]),
    ])
    agent = DoctorAgentService(agent_settings(), FakeClient(completions))
    with SessionLocal() as db:
        with pytest.raises(RagAnswerGroundingError):
            await agent.handle_doctor_agent_request(db, doctor_id, DoctorAssistantIn(question="Ø§Ù„Ø¹Ù„Ø§Ø¬"))


def test_doctor_voice_greeting_is_short_and_deterministic():
    assert DOCTOR_VOICE_GREETING == "\u0625\u0632\u064a\u0643 \u064a\u0627 \u062f\u0643\u062a\u0648\u0631\u060c \u062a\u062d\u0628 \u0623\u0633\u0627\u0639\u062f\u0643 \u0641\u064a \u0625\u064a\u0647 \u0627\u0644\u0646\u0647\u0627\u0631\u062f\u0647\u061f"
    assert "CareLoop" not in DOCTOR_VOICE_GREETING


@pytest.mark.anyio
async def test_followups_return_latest_confirmed_report_only():
    doctor_id, patient_id, visit_id = _patient_with_visit()
    with SessionLocal() as db:
        older_session = PatientOnboardingSession(
            patient_id=patient_id, visit_id=visit_id, conversation_type="followup",
            status="completed", stage="completed", opening_message="followup-old",
        )
        latest_session = PatientOnboardingSession(
            patient_id=patient_id, visit_id=visit_id, conversation_type="followup",
            status="completed", stage="completed", opening_message="followup-new",
        )
        draft_session = PatientOnboardingSession(
            patient_id=patient_id, visit_id=visit_id, conversation_type="followup",
            status="in_progress", stage="storytelling", opening_message="followup-draft",
        )
        db.add_all([older_session, latest_session, draft_session])
        db.flush()
        older = PatientReportedVisitReport(
            session_id=older_session.id, patient_id=patient_id, visit_id=visit_id,
            report_type="followup", report_json={"symptoms": {"values": ["improved"]}},
            confirmed_at=datetime.now(timezone.utc) - timedelta(days=2),
        )
        latest = PatientReportedVisitReport(
            session_id=latest_session.id, patient_id=patient_id, visit_id=visit_id,
            report_type="followup", report_json={"symptoms": {"values": ["less dizziness"]}},
            confirmed_at=datetime.now(timezone.utc) - timedelta(hours=2),
        )
        db.add_all([older, latest])
        db.commit()
        executor = DoctorAgentToolExecutor(db, doctor_id, current_patient_id=patient_id, settings=agent_settings())
        result = await executor.execute("get_patient_followups", {"limit": 5})

    assert result["ok"] is True
    assert [item["report_id"] for item in result["records"]] == [str(latest.id), str(older.id)]
    assert all(item["report_type"] == "followup" for item in result["records"])
    assert all(item["source"] == "confirmed_patient_report" for item in result["records"])
    assert all(item["clinical_verification"] == "unverified" for item in result["records"])
    assert all(item["report_id"] != str(draft_session.id) for item in result["records"])


@pytest.mark.anyio
async def test_single_authorized_document_emits_trusted_open_action():
    doctor_id, patient_id, _ = _patient_with_visit()
    with SessionLocal() as db:
        document = Document(
            owner_patient_id=patient_id,
            uploader_user_id=doctor_id,
            filename="prescription.jpg",
            mime_type="image/jpeg",
            storage_key=f"test/{uuid4()}.jpg",
        )
        db.add(document)
        db.commit()
        completions = FakeCompletions([
            _tool_response("get_patient_documents", "call-document", {"patient_id": str(patient_id), "limit": 10}),
            lambda kwargs: _final_response(None),
        ])
        agent = DoctorAgentService(agent_settings(), FakeClient(completions))
        result = await agent.handle_doctor_agent_request(
            db,
            doctor_id,
            DoctorAssistantIn(question="open prescription", patient_id=patient_id),
        )

    assert [item.model_dump() for item in result.ui_actions] == [{"type": "open_document", "document_id": document.id, "presentation": "modal"}]
    assert result.answer == "حاضر يا دكتور، فتحتلك الروشتة."
    assert len(completions.calls) == 0


def test_open_prescription_request_selects_latest_or_requested_prescription_group():
    from app.schemas.rag import AssistantDocumentReference

    now = datetime.now(timezone.utc)
    first_id, second_id, patient_id = uuid4(), uuid4(), uuid4()
    attachments = [
        AssistantDocumentReference(document_id=uuid4(), patient_id=patient_id, filename="front.jpg", mime_type="image/jpeg", uploaded_at=now, prescription_id=first_id, side="front"),
        AssistantDocumentReference(document_id=uuid4(), patient_id=patient_id, filename="back.jpg", mime_type="image/jpeg", uploaded_at=now, prescription_id=first_id, side="back"),
        AssistantDocumentReference(document_id=uuid4(), patient_id=patient_id, filename="older.jpg", mime_type="image/jpeg", uploaded_at=now - timedelta(days=3), prescription_id=second_id, side="front"),
    ]
    latest = DoctorAgentService._select_document_attachments("افتح آخر روشتة", attachments)
    second = DoctorAgentService._select_document_attachments("افتح الروشتة رقم 2", attachments)

    assert [item.side for item in latest] == ["front", "back"]
    assert [item.prescription_id for item in second] == [second_id]


@pytest.mark.anyio
async def test_voice_transcription_broshour_alias_opens_authorized_prescription_without_model_call():
    doctor_id, patient_id, _ = _patient_with_visit()
    with SessionLocal() as db:
        db.add(Document(
            owner_patient_id=patient_id,
            uploader_user_id=doctor_id,
            filename="prescription.jpg",
            mime_type="image/jpeg",
            storage_key=f"test/{uuid4()}.jpg",
        ))
        db.commit()
        completions = FakeCompletions([])
        agent = DoctorAgentService(agent_settings(), FakeClient(completions))
        result = await agent.handle_doctor_agent_request(
            db,
            doctor_id,
            DoctorAssistantIn(question="افتحلي بروشورته لأحمد علي", patient_id=patient_id),
        )

    assert result.patient_id == patient_id
    assert result.attachments[0].filename == "prescription.jpg"
    assert result.ui_actions[0].type == "open_document"
    assert completions.calls == []


@pytest.mark.anyio
async def test_latest_followup_is_answered_concisely_from_latest_confirmed_report_without_model_call():
    doctor_id, patient_id, visit_id = _patient_with_visit()
    with SessionLocal() as db:
        older_session = PatientOnboardingSession(
            patient_id=patient_id,
            visit_id=visit_id,
            conversation_type="followup",
            status="completed",
            stage="completed",
            opening_message="old followup",
        )
        latest_session = PatientOnboardingSession(
            patient_id=patient_id,
            visit_id=visit_id,
            conversation_type="followup",
            status="completed",
            stage="completed",
            opening_message="latest followup",
        )
        db.add_all([older_session, latest_session])
        db.flush()
        db.add_all([
            PatientReportedVisitReport(
                session_id=older_session.id,
                patient_id=patient_id,
                visit_id=visit_id,
                report_type="followup",
                report_json={"symptoms": {"status": "reported", "values": ["الدوخة موجودة"], "evidence": ["ما زالت الدوخة"]}},
                confirmed_at=datetime.now(timezone.utc) - timedelta(days=1),
            ),
            PatientReportedVisitReport(
                session_id=latest_session.id,
                patient_id=patient_id,
                visit_id=visit_id,
                report_type="followup",
                report_json={
                    "symptoms": {"status": "reported", "values": ["الدوخة قلت"], "evidence": ["الدوخة قلت"]},
                    "symptom_progress": {"status": "reported", "values": ["أحسن من الأول"], "evidence": ["بقيت أحسن"]},
                },
                confirmed_at=datetime.now(timezone.utc),
            ),
        ])
        db.commit()
        latest_report = db.query(PatientReportedVisitReport).filter_by(patient_id=patient_id, report_type="followup").order_by(PatientReportedVisitReport.confirmed_at.desc()).first()
        db.add(PatientFollowUpOpportunity(
            patient_id=patient_id,
            visit_id=visit_id,
            source_report_id=latest_report.id,
            interval_days=3,
            due_at=datetime.now(timezone.utc) + timedelta(days=3),
            status="scheduled",
        ))
        db.commit()
        completions = FakeCompletions([])
        agent = DoctorAgentService(agent_settings(), FakeClient(completions))
        result = await agent.handle_doctor_agent_request(
            db,
            doctor_id,
            DoctorAssistantIn(question="آخر متابعة ذكر فيها إيه؟", patient_id=patient_id),
        )
        status_result = await agent.handle_doctor_agent_request(
            db,
            doctor_id,
            DoctorAssistantIn(question="آخر متابعة لأحمد علي؟", patient_id=patient_id),
        )

    assert result.patient_id == patient_id
    assert "آخر متابعة مؤكدة للمريض أحمد علي" in result.answer
    assert "الدوخة قلت" in result.answer
    assert "أحسن من الأول" in result.answer
    assert "غير متحققة طبيًا" in result.answer
    assert result.sources[0].report_id is not None
    assert result.generated_by_model is False
    assert "موعدها" in status_result.answer
    assert "مجدولة" in status_result.answer
    assert completions.calls == []


def test_latest_report_and_document_intent_recognize_common_voice_phrasing():
    assert DoctorAgentService._is_open_document_request("افتحلي بروشورته") is True
    normalized_voice = normalize_doctor_voice_transcript("افتحلي روشيتة أحمد علي")
    assert normalized_voice == "افتحلي روشتة أحمد علي"
    assert DoctorAgentService._is_open_document_request(normalized_voice) is True
    assert DoctorAgentService._is_latest_patient_report_request("اخر تحديثات احمد علي") is True
    assert DoctorAgentService._is_latest_patient_report_request("اخر متابعة ذكر فيها ايه") is True
    assert DoctorAgentService._is_latest_patient_report_request("افتحلي الروشتة") is False


@pytest.mark.anyio
async def test_voice_prescription_request_opens_authorized_document_without_llm_when_agent_disabled():
    doctor_id, patient_id, _ = _patient_with_visit()
    with SessionLocal() as db:
        db.add(Document(
            owner_patient_id=patient_id,
            uploader_user_id=doctor_id,
            filename="synthetic-prescription.jpg",
            mime_type="image/jpeg",
            storage_key="synthetic-prescription.jpg",
        ))
        db.commit()
        completions = FakeCompletions([])
        disabled_settings = agent_settings().model_copy(update={"doctor_agent_enabled": False})
        service = DoctorAgentService(disabled_settings, FakeClient(completions))
        question = normalize_doctor_voice_transcript("افتحلي روشيتة أحمد علي")
        response = await service.handle_doctor_agent_request(
            db, doctor_id, DoctorAssistantIn(question=question, patient_id=patient_id)
        )

    assert response.patient_id == patient_id
    assert response.answer == "حاضر يا دكتور، فتحتلك الروشتة."
    assert len(response.attachments) == 1
    assert response.ui_actions[0].type == "open_document"
    assert completions.calls == []


@pytest.mark.anyio
async def test_followup_tool_prepares_proposal_without_saving_anything():
    from app.core.security import hash_password

    doctor_id, patient_id, visit_id = _patient_with_visit(with_report=True)
    with SessionLocal() as db:
        patient = db.get(PatientRecord, patient_id)
        portal = User(
            email=f"portal-{uuid4()}@example.com",
            display_name="Synthetic Patient",
            password_hash=hash_password("Patient123!"),
            role=UserRole.PATIENT,
        )
        db.add(portal); db.flush(); patient.portal_user_id = portal.id
        db.commit()

        executor = DoctorAgentToolExecutor(db, doctor_id, current_patient_id=patient_id, settings=agent_settings())
        result = await executor.execute("propose_patient_followup", {"delay_minutes": 3 * 24 * 60})
        count = db.query(PatientFollowUpOpportunity).filter_by(patient_id=patient_id).count()

    assert result["ok"] is True
    assert result["saved"] is False
    assert result["follow_up_proposal"]["patient_id"] == str(patient_id)
    assert result["follow_up_proposal"]["delay_minutes"] == 3 * 24 * 60
    assert count == 0


@pytest.mark.anyio
async def test_doctor_agent_returns_confirmable_followup_proposal_for_voice_or_chat():
    from app.core.security import hash_password

    doctor_id, patient_id, _ = _patient_with_visit(with_report=True)
    with SessionLocal() as db:
        patient = db.get(PatientRecord, patient_id)
        portal = User(
            email=f"portal-{uuid4()}@example.com",
            display_name="Synthetic Patient",
            password_hash=hash_password("Patient123!"),
            role=UserRole.PATIENT,
        )
        db.add(portal); db.flush(); patient.portal_user_id = portal.id
        db.commit()
        completions = FakeCompletions([
            _tool_response("propose_patient_followup", "call-followup", {"patient_id": str(patient_id), "delay_minutes": 1440}),
            lambda _kwargs: _final_response(None, abstained=True),
        ])
        agent = DoctorAgentService(agent_settings(), FakeClient(completions))
        response = await agent.handle_doctor_agent_request(
            db, doctor_id, DoctorAssistantIn(question="حدد متابعة صوتية للمريض ده بعد يوم", patient_id=patient_id)
        )
        opportunity_count = db.query(PatientFollowUpOpportunity).filter_by(patient_id=patient_id).count()

    assert response.proposed_followup is not None
    assert response.proposed_followup.patient_id == patient_id
    assert response.proposed_followup.delay_minutes == 1440
    assert "أكد الجدولة" in response.answer
    assert opportunity_count == 0
    assert len(completions.calls) == 1
