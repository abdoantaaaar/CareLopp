from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from types import SimpleNamespace
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.security import create_access_token, hash_password
from app.db.session import SessionLocal
from app.main import app
from app.api import rag as rag_api
from app.models import (
    DoctorPatientLink,
    PatientFollowUpOpportunity,
    Notification,
    PatientOnboardingSession,
    PatientRecord,
    PatientReportEmbedding,
    PatientReportIndexingJob,
    PatientReportedVisitReport,
    User,
    UserRole,
    Visit,
)
from app.schemas.patient_story import PatientReportedFact, PatientStory
from app.schemas.rag import RagAnswerOut
from app.services.onboarding_manager import PatientOnboardingConversationManager
from app.services.patient_longitudinal_service import (
    demo_clock_allowed,
    demo_clock_details,
    effective_now,
    get_available_followup,
    list_followups,
    schedule_followup_test_minutes,
    set_demo_clock,
    skip_followup_test_waiting,
    timeline_for_patient,
)
from app.services.patient_report_document_service import build_patient_report_document
from app.services.patient_report_indexing_service import enqueue_patient_report_indexing, process_next_patient_report_job
from app.services.patient_story_policy import PatientStoryQuestionPolicy
from app import services
from app.services import patient_report_indexing_service


class FakeEmbeddings:
    async def generate_document_embedding(self, _text: str):
        return [1.0] * 2048


def _story(symptom: str, progress: str | None = None) -> PatientStory:
    evidence = [symptom]
    return PatientStory(
        symptoms=PatientReportedFact(status="reported", mentioned=True, values=[symptom], evidence=evidence),
        symptom_progress=(
            PatientReportedFact(status="reported", mentioned=True, values=[progress], evidence=[progress])
            if progress else PatientReportedFact()
        ),
    )


def _records():
    with SessionLocal() as db:
        doctor = db.query(User).filter_by(email="doctor@example.com").one()
        patient_user = User(
            email="step3-patient@example.com", display_name="Synthetic Patient",
            password_hash=hash_password("Patient123!"), role=UserRole.PATIENT,
        )
        db.add(patient_user); db.flush()
        patient = PatientRecord(full_name="محمد التجريبي", portal_user_id=patient_user.id, created_by_doctor_id=doctor.id)
        db.add(patient); db.flush()
        db.add(DoctorPatientLink(doctor_id=doctor.id, patient_id=patient.id))
        visit = Visit(doctor_id=doctor.id, patient_id=patient.id, is_synthetic=True, chief_complaint="ألم في البطن")
        db.add(visit); db.flush()
        session = PatientOnboardingSession(
            patient_id=patient.id, visit_id=visit.id, status="completed", stage="completed",
            draft_story=_story("ألم في البطن").model_dump(mode="json"), opening_message="أهلًا",
        )
        db.add(session); db.flush()
        report = PatientReportedVisitReport(
            session_id=session.id, patient_id=patient.id, visit_id=visit.id,
            report_json=_story("ألم في البطن").model_dump(mode="json"), report_type="initial",
        )
        db.add(report); db.flush()
        opportunity = PatientFollowUpOpportunity(
            patient_id=patient.id, visit_id=visit.id, source_report_id=report.id,
            interval_days=3, due_at=datetime.now(timezone.utc) + timedelta(days=3),
        )
        db.add(opportunity); db.commit()
        return doctor.id, patient_user.id, patient.id, visit.id, report.id, opportunity.id


def test_demo_clock_is_per_patient_and_unlocks_due_followup():
    _, user_id, patient_id, _, _, opportunity_id = _records()
    with SessionLocal() as db:
        user = db.get(User, user_id); patient = db.get(PatientRecord, patient_id)
        assert list_followups(db, patient_id)[0].available is False
        state = set_demo_clock(db, patient, user, advance_days=3, reset=False)
        assert state.offset_days == 3
        assert effective_now(db, patient_id) > datetime.now(timezone.utc) + timedelta(days=2)
        assert next(item for item in list_followups(db, patient_id) if item.id == opportunity_id).available is True
        visit = db.get(Visit, patient.id if False else db.get(PatientFollowUpOpportunity, opportunity_id).visit_id)
        visit_date = visit.visit_date.replace(tzinfo=timezone.utc) if visit.visit_date.tzinfo is None else visit.visit_date
        assert visit_date <= datetime.now(timezone.utc) + timedelta(minutes=1)


def test_minute_demo_clock_countdown_uses_injected_clock_without_waiting():
    _, user_id, patient_id, _, _, opportunity_id = _records()
    current = [datetime(2030, 1, 1, 12, 0, tzinfo=timezone.utc)]
    now = lambda: current[0]
    with SessionLocal() as db:
        user = db.get(User, user_id); patient = db.get(PatientRecord, patient_id)
        state = schedule_followup_test_minutes(db, patient, user, minutes=3, now_provider=now)
        assert state.opportunity_id == opportunity_id
        details = demo_clock_details(db, patient_id, now_provider=now)
        assert details["mode"] == "minutes"
        assert details["countdown_seconds"] == 180
        assert list_followups(db, patient_id, now_provider=now)[0].available is False

        current[0] += timedelta(seconds=179)
        assert demo_clock_details(db, patient_id, now_provider=now)["countdown_seconds"] == 1
        assert list_followups(db, patient_id, now_provider=now)[0].available is False

        current[0] += timedelta(seconds=1)
        assert demo_clock_details(db, patient_id, now_provider=now)["countdown_seconds"] == 0
        assert list_followups(db, patient_id, now_provider=now)[0].available is True

        current[0] += timedelta(minutes=10)
        assert list_followups(db, patient_id, now_provider=now)[0].available is True


def test_available_followup_endpoint_creates_one_in_app_notification_without_duplicates():
    _, user_id, patient_id, _, _, opportunity_id = _records()
    with SessionLocal() as db:
        user = db.get(User, user_id)
        patient = db.get(PatientRecord, patient_id)
        skip_followup_test_waiting(db, patient, user)
    token = create_access_token(user_id, "patient")
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/patient/followups",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        assert any(item["id"] == str(opportunity_id) and item["available"] for item in response.json())
        client.get("/api/v1/patient/followups", headers={"Authorization": f"Bearer {token}"})
    with SessionLocal() as db:
        rows = db.query(Notification).filter_by(
            recipient_user_id=user_id, type="follow_up", related_entity_id=opportunity_id
        ).all()
        assert len(rows) == 1


def test_doctor_can_confirm_voice_followup_and_patient_gets_in_app_notice_once():
    doctor_id, patient_user_id, patient_id, visit_id, report_id, _ = _records()
    token = create_access_token(doctor_id, "doctor")
    payload = {"source_report_id": str(report_id), "delay_minutes": 90}
    with TestClient(app) as client:
        first = client.post(
            "/api/v1/doctor/assistant/followups",
            json=payload,
            headers={"Authorization": f"Bearer {token}"},
        )
        second = client.post(
            "/api/v1/doctor/assistant/followups",
            json=payload,
            headers={"Authorization": f"Bearer {token}"},
        )

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["opportunity_id"] == second.json()["opportunity_id"]
    assert first.json()["delay_minutes"] == 90
    patient_token = create_access_token(patient_user_id, "patient")
    with TestClient(app) as client:
        synced = client.get("/api/v1/sync/state", headers={"Authorization": f"Bearer {patient_token}"})
    assert synced.status_code == 200
    assert any(item["kind"] == "follow_up" and item["title"] == "تم تحديد متابعة جديدة" for item in synced.json()["notifications"])
    with SessionLocal() as db:
        opportunity = db.get(PatientFollowUpOpportunity, UUID(first.json()["opportunity_id"]))
        notices = db.query(Notification).filter_by(
            recipient_user_id=patient_user_id,
            type="follow_up_scheduled",
            related_entity_id=opportunity.id,
        ).all()
        assert opportunity.patient_id == patient_id
        assert opportunity.visit_id == visit_id
        assert opportunity.source_report_id == report_id
        assert opportunity.status == "scheduled"
        assert len(notices) == 1
        assert "متابعة صوتية" in notices[0].body


def test_doctor_followup_confirmation_requires_doctor_role():
    _, patient_user_id, _, _, report_id, _ = _records()
    token = create_access_token(patient_user_id, "patient")
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/doctor/assistant/followups",
            json={"source_report_id": str(report_id), "delay_minutes": 60},
            headers={"Authorization": f"Bearer {token}"},
        )
    assert response.status_code == 403


def test_skip_waiting_and_reset_minute_demo_clock():
    _, user_id, patient_id, _, _, _ = _records()
    current = [datetime.now(timezone.utc)]
    now = lambda: current[0]
    with SessionLocal() as db:
        user = db.get(User, user_id); patient = db.get(PatientRecord, patient_id)
        schedule_followup_test_minutes(db, patient, user, minutes=2, now_provider=now)
        assert list_followups(db, patient_id, now_provider=now)[0].available is False
        skip_followup_test_waiting(db, patient, user, now_provider=now)
        assert list_followups(db, patient_id, now_provider=now)[0].available is True

        set_demo_clock(db, patient, user, advance_days=None, reset=True)
        assert demo_clock_details(db, patient_id, now_provider=now)["mode"] == "real"
        assert list_followups(db, patient_id, now_provider=now)[0].available is False


def test_minute_demo_clock_is_disabled_for_production_even_for_synthetic_records():
    _, user_id, patient_id, _, _, _ = _records()
    with SessionLocal() as db:
        user = db.get(User, user_id); patient = db.get(PatientRecord, patient_id)
        production = Settings(careloop_environment="production", synthetic_staging_database=True)
        assert demo_clock_allowed(db, patient, user, production) is False


def test_development_demo_clock_requires_exact_designated_synthetic_patient():
    _, user_id, patient_id, _, _, _ = _records()
    with SessionLocal() as db:
        user = db.get(User, user_id); patient = db.get(PatientRecord, patient_id)
        disabled = Settings(careloop_environment="development", development_followup_test_all_accounts=False)
        assert demo_clock_allowed(db, patient, user, disabled) is False

        wrong_patient = Settings(
            careloop_environment="development",
            development_followup_test_mode=True,
            development_followup_test_all_accounts=False,
            development_followup_test_patient_id="00000000-0000-0000-0000-000000000001",
        )
        assert demo_clock_allowed(db, patient, user, wrong_patient) is False

        designated = Settings(
            careloop_environment="development",
            development_followup_test_mode=True,
            development_followup_test_all_accounts=False,
            development_followup_test_patient_id=str(patient_id),
        )
        assert demo_clock_allowed(db, patient, user, designated) is True


def test_development_global_demo_clock_opt_in_allows_accounts_but_not_production():
    _, user_id, patient_id, _, _, _ = _records()
    with SessionLocal() as db:
        user = db.get(User, user_id)
        patient = db.get(PatientRecord, patient_id)
        development = Settings(
            careloop_environment="development",
            development_followup_test_mode=True,
            development_followup_test_all_accounts=True,
        )
        assert demo_clock_allowed(db, patient, user, development) is True
        production = Settings(
            careloop_environment="production",
            development_followup_test_mode=True,
            development_followup_test_all_accounts=True,
        )
        assert demo_clock_allowed(db, patient, user, production) is False


@pytest.mark.anyio
async def test_available_followup_reuses_existing_conversation_manager_and_session():
    _, user_id, patient_id, _, _, opportunity_id = _records()

    class FakeOpening:
        async def generate_followup(self, **_kwargs):
            return "إزيك يا محمد؟ احكيلي إيه اللي اتغير من آخر مرة."

    with SessionLocal() as db:
        user = db.get(User, user_id); patient = db.get(PatientRecord, patient_id)
        skip_followup_test_waiting(db, patient, user)
        item, prior = get_available_followup(db, patient_id, opportunity_id)
        manager = PatientOnboardingConversationManager(opening_generator=FakeOpening())
        first = await manager.start_or_resume_followup(db, patient, item, prior)
        existing = db.get(PatientOnboardingSession, first.session_id)
        existing.draft_story = PatientStory(
            symptom_progress=PatientReportedFact(
                status="reported", mentioned=True, values=["اتحسنت"], evidence=["اتحسنت"]
            )
        ).model_dump(mode="json")
        db.commit()
        db.refresh(item)
        second = await manager.start_or_resume_followup(db, patient, item, prior)
        assert first.session_id == second.session_id
        assert first.conversation_type == "followup"
        assert first.follow_up_opportunity_id == opportunity_id
        assert second.resumed is True
        assert first.draft_story.symptoms.values == ["ألم في البطن"]
        assert second.draft_story.symptoms.values == ["ألم في البطن"]
        assert second.draft_story.symptom_progress.values == ["اتحسنت"]


def test_followup_call_review_confirmation_timeline_and_doctor_tools_are_connected():
    from app.api import patient_longitudinal, patient_onboarding
    from app.schemas.patient_story import StoryExtractionResult, StoryProcessingResult
    from app.services.doctor_agent_service import DoctorAgentToolExecutor
    import asyncio

    doctor_id, user_id, patient_id, _, initial_id, opportunity_id = _records()
    class Opening:
        async def generate_followup(self, **kwargs):
            return "إزيك يا محمد، عامل إيه دلوقتي؟"
    class Story:
        async def process_patient_story(self, story_input):
            assert story_input.conversation_type == "followup"
            assert story_input.prior_confirmed_story.symptom_progress.values == ["كان بيزيد"]
            assert story_input.current_story.symptom_progress.status == "unknown"
            proposed = story_input.current_story.model_copy(deep=True)
            proposed.symptom_progress = PatientReportedFact(status="reported", mentioned=True, values=["اتحسنت"], evidence=["اتحسنت"])
            return StoryProcessingResult(extracted_data=StoryExtractionResult(extracted_story=proposed), proposed_story=proposed, proposed_updates=[], missing_topics=[], ready_for_review=True)
    manager = PatientOnboardingConversationManager(opening_generator=Opening(), story_service=Story())
    with SessionLocal() as db:
        initial = db.get(PatientReportedVisitReport, initial_id)
        initial.report_json = _story("ألم في البطن", "كان بيزيد").model_dump(mode="json")
        db.commit()
        original = dict(initial.report_json)
        skip_followup_test_waiting(db, db.get(PatientRecord, patient_id), db.get(User, user_id))
    headers = {"Authorization": f"Bearer {create_access_token(user_id, 'patient')}"}
    app.dependency_overrides[patient_longitudinal._manager] = lambda: manager
    app.dependency_overrides[patient_onboarding.get_onboarding_manager] = lambda: manager
    try:
        with TestClient(app) as client:
            started = client.post(f"/api/v1/patient/followups/{opportunity_id}/start", headers=headers)
            assert started.status_code == 200, started.text
            session_id = started.json()["session"]["session_id"]
            assert started.json()["session"]["draft_story"]["symptom_progress"]["status"] == "unknown"
            message = client.post("/api/v1/patient/onboarding/message", headers=headers, json={"session_id": session_id, "message": "اتحسنت", "client_request_id": "followup-integration-turn"})
            assert message.status_code == 200 and message.json()["ready_for_review"]
            review = client.get(f"/api/v1/patient/onboarding/session?session_id={session_id}", headers=headers).json()
            assert review["conversation_type"] == "followup"
            payload = {"session_id": session_id, "final_story": review["draft_story"], "expected_updated_at": review["updated_at"]}
            confirmed = client.post("/api/v1/patient/onboarding/confirm", headers=headers, json=payload)
            assert confirmed.status_code == 200 and confirmed.json()["report_type"] == "followup"
            assert client.post("/api/v1/patient/onboarding/confirm", headers=headers, json=payload).json()["already_completed"]
            timeline = client.get("/api/v1/patient/timeline", headers=headers).json()
            assert timeline[-1]["event_type"] == "followup_report" and "اتحسنت" in timeline[-1]["summary"]
            opportunities = client.get("/api/v1/patient/followups", headers=headers).json()
            assert next(x for x in opportunities if x["id"] == str(opportunity_id))["status"] == "completed"
        with SessionLocal() as db:
            assert db.get(PatientReportedVisitReport, initial_id).report_json == original
            result = asyncio.run(DoctorAgentToolExecutor(db, doctor_id, current_patient_id=patient_id).execute("get_patient_followups", {}))
            assert result["records"][0]["report_id"] == confirmed.json()["report_id"]
    finally:
        app.dependency_overrides.pop(patient_longitudinal._manager, None)
        app.dependency_overrides.pop(patient_onboarding.get_onboarding_manager, None)


def test_timeline_preserves_reports_and_unverified_provenance():
    _, _, patient_id, visit_id, report_id, _ = _records()
    with SessionLocal() as db:
        initial = db.get(PatientReportedVisitReport, report_id)
        follow_session = PatientOnboardingSession(
            patient_id=patient_id, visit_id=visit_id, conversation_type="followup", status="completed", stage="completed",
            draft_story=_story("ألم بعد الأكل", "اتحسن شوية").model_dump(mode="json"), opening_message="متابعة",
        )
        db.add(follow_session); db.flush()
        db.add(PatientReportedVisitReport(
            session_id=follow_session.id, patient_id=patient_id, visit_id=visit_id,
            report_type="followup", sequence_number=1, parent_report_id=initial.id,
            report_json=_story("ألم بعد الأكل", "اتحسن شوية").model_dump(mode="json"),
        ))
        db.commit()
        timeline = timeline_for_patient(db, patient_id)
        assert [item.event_type for item in timeline] == ["initial_report", "followup_report"]
        assert all(item.clinical_verification == "unverified" for item in timeline)
        assert "اتحسن شوية" in timeline[-1].summary


def test_followup_policy_only_asks_about_prior_recorded_items():
    prior = _story("ألم في البطن")
    result = PatientStoryQuestionPolicy(max_followup_questions=10).evaluate(
        PatientStory(), [], conversation_type="followup", prior_story=prior
    )
    assert "test_completion" not in result.missing_topics
    assert "medication_adherence" not in result.missing_topics
    assert result.selected_topic == "symptom_progress"


@pytest.mark.anyio
async def test_confirmed_report_document_indexes_idempotently(monkeypatch: pytest.MonkeyPatch):
    _, _, _, _, report_id, _ = _records()
    config = Settings(
        careloop_environment="test", synthetic_staging_database=True, rag_enabled=True,
        openrouter_api_key="test", openrouter_embedding_model="nvidia/nemotron-3.5-embed-1b:free",
    )
    monkeypatch.setattr(patient_report_indexing_service, "get_settings", lambda: config)
    with SessionLocal() as db:
        report = db.get(PatientReportedVisitReport, report_id)
        document = build_patient_report_document(db, report.id)
        assert '"clinical_verification":"unverified"' in document.content
        assert enqueue_patient_report_indexing(db, report, config) is not None
        db.commit()
        assert enqueue_patient_report_indexing(db, report, config).id == db.query(PatientReportIndexingJob).one().id
    assert await process_next_patient_report_job(FakeEmbeddings(), config) is True
    with SessionLocal() as db:
        assert len(db.query(PatientReportEmbedding).one().embedding) == 2048
        assert db.query(PatientReportIndexingJob).one().status == "ready"


def test_timeline_endpoints_enforce_patient_and_doctor_scope():
    doctor_id, patient_user_id, patient_id, _, _, _ = _records()
    patient_token = create_access_token(patient_user_id, "patient")
    doctor_token = create_access_token(doctor_id, "doctor")
    with TestClient(app) as client:
        own = client.get("/api/v1/patient/timeline", headers={"Authorization": f"Bearer {patient_token}"})
        linked = client.get(f"/api/v1/doctor/patients/{patient_id}/timeline", headers={"Authorization": f"Bearer {doctor_token}"})
        assert own.status_code == 200 and linked.status_code == 200
        other = User(email="other@example.com", display_name="Other", password_hash=hash_password("Doctor123!"), role=UserRole.DOCTOR)
        with SessionLocal() as db:
            db.add(other); db.commit(); db.refresh(other)
        token = create_access_token(other.id, "doctor")
        denied = client.get(f"/api/v1/doctor/patients/{patient_id}/timeline", headers={"Authorization": f"Bearer {token}"})
        assert denied.status_code == 404


def test_patient_voice_assistant_uses_same_authorized_answer_pipeline():
    _, patient_user_id, _, _, _, _ = _records()
    token = create_access_token(patient_user_id, "patient")

    class FakeStt:
        def transcribe(self, **_kwargs):
            return SimpleNamespace(text="أنا قلت إيه في آخر متابعة؟", model="fake-whisper")

    class FakeTts:
        async def synthesize_speech(self, _text, **_kwargs):
            return SimpleNamespace(audio=b"ID3synthetic-audio", media_type="audio/mpeg")

    class FakeAnswer:
        async def answer_patient_question(self, _db, _patient_id, question, audience, _history):
            assert audience == "patient" and "متابعة" in question
            return RagAnswerOut(
                question=question, answer="إنت قلت إنك اتحسنت شوية.", source_visit_ids=[],
                sources=[], abstained=True, generated_by_model=False,
            )

    app.dependency_overrides[rag_api.get_assistant_stt_service] = lambda: FakeStt()
    app.dependency_overrides[rag_api.get_assistant_tts_service] = lambda: FakeTts()
    app.dependency_overrides[rag_api.get_rag_answer_service] = lambda: FakeAnswer()
    wav = b"RIFF" + (b"\x00" * 4) + b"WAVE" + (b"\x00" * 24)
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/patient/assistant/voice",
                headers={"Authorization": f"Bearer {token}"},
                data={"consent_confirmed": "true"},
                files={"file": ("question.wav", wav, "audio/wav")},
            )
        assert response.status_code == 200, response.text
        assert response.json()["transcript"].endswith("متابعة؟")
        assert response.json()["audio_media_type"] == "audio/mpeg"
    finally:
        app.dependency_overrides.clear()
