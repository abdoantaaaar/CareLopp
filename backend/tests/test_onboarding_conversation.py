from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.api import patient_onboarding as onboarding_api
from app.api.patient_onboarding import get_onboarding_manager
from app.core.security import create_access_token, hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models import (
    Clinic,
    PatientOnboardingSession,
    PatientOnboardingTurn,
    PatientRecord,
    User,
    UserRole,
    Visit,
)
from app.schemas.patient_story import (
    PatientReportedFact,
    PatientStory,
    ProposedStoryUpdate,
    StoryCorrection,
    StoryExtractionResult,
    StoryProcessingResult,
)
from app.services.onboarding_manager import (
    PatientOnboardingConversationManager,
    PatientOnboardingOpeningGenerator,
)
from app.services.patient_story_service import PatientStoryInvalidOutputError, PatientStoryProviderError
from app.services.speech_to_text import TranscriptionResult
from app.services.text_to_speech import SynthesizedSpeech, TextToSpeechCreditsError

WAV = b"RIFF" + (36).to_bytes(4, "little") + b"WAVEfmt " + b"\x00" * 28


class FakeOpeningGenerator:
    def __init__(self):
        self.calls = []

    async def generate(self, **context):
        self.calls.append(context)
        return f"إزيك يا {context['first_name']}، احكيلي براحتك إيه اللي حصل في زيارتك؟"


class QueueStoryService:
    def __init__(self, results=None, error=None):
        self.results = list(results or [])
        self.error = error
        self.calls = []

    async def process_patient_story(self, story_input):
        self.calls.append(story_input)
        if self.error:
            raise self.error
        return self.results.pop(0)


class FakeTextProvider:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = 0

    async def generate_text(self, *_args, **_kwargs):
        self.calls += 1
        if self.error:
            raise self.error
        return self.response


class FakeSpeechService:
    def __init__(self):
        self.calls = []

    def transcribe(self, **kwargs):
        self.calls.append(kwargs)
        return TranscriptionResult(text="بطني بتوجعني بقالي تلات أيام", language="ar", model="whisper-large-v3")


class FakeTtsService:
    def __init__(self, error=None):
        self.error = error
        self.calls = []

    async def synthesize_speech(self, text, voice_id=None, *, cacheable=False):
        self.calls.append((text, cacheable))
        if self.error:
            raise self.error
        return SynthesizedSpeech(
            audio=b"ID3synthetic-mp3",
            media_type="audio/mpeg",
            output_format="mp3_44100_128",
            model="eleven_multilingual_v2",
            voice_id="synthetic-voice",
        )

    async def stream_speech(self, text, voice_id=None):
        self.calls.append((text, "stream"))
        if self.error:
            raise self.error
        yield b"ID3-stream-1"
        yield b"stream-2"

    @property
    def settings(self):
        return type("VoiceSettings", (), {
            "elevenlabs_output_format": "mp3_44100_128",
        })()

    @staticmethod
    def _media_type(_output_format):
        return "audio/mpeg"


def reported(value: str, evidence: str) -> PatientReportedFact:
    return PatientReportedFact(status="reported", values=[value], mentioned=True, evidence=[evidence])


def processing_result(
    *,
    story: PatientStory | None = None,
    topic=None,
    question=None,
    ready=False,
    corrections=None,
    contradictions=None,
):
    extraction = StoryExtractionResult(
        extracted_story=story or PatientStory(),
        corrections=corrections or [],
        contradictions=contradictions or [],
    )
    return StoryProcessingResult(
        extracted_data=extraction,
        proposed_story=story or PatientStory(),
        proposed_updates=[
            ProposedStoryUpdate(
                field="symptom_duration",
                operation="add",
                status="reported",
                values=(story.symptom_duration.values if story else []),
                evidence=(story.symptom_duration.evidence if story else []),
            )
        ]
        if story and story.symptom_duration.status == "reported"
        else [],
        missing_topics=[topic] if topic else [],
        selected_topic=topic,
        next_question=question,
        ready_for_review=ready,
        clarification_required=bool(contradictions),
    )


@pytest.fixture
def client():
    with TestClient(app) as value:
        yield value
    app.dependency_overrides.pop(get_onboarding_manager, None)
    app.dependency_overrides.pop(onboarding_api.get_onboarding_speech_service, None)
    app.dependency_overrides.pop(onboarding_api.get_onboarding_tts_service, None)


def create_patient_context(*, second_patient=False):
    with SessionLocal() as db:
        doctor = db.query(User).filter_by(email="doctor@example.com").one()
        clinic = db.query(Clinic).one()
        suffix = "two" if second_patient else "one"
        user = User(
            email=f"onboarding-{suffix}@example.com",
            display_name="محمد أحمد" if not second_patient else "علي حسن",
            password_hash=hash_password("Patient123!"),
            role=UserRole.PATIENT,
        )
        db.add(user)
        db.flush()
        patient = PatientRecord(
            clinic_id=clinic.id,
            full_name=user.display_name,
            phone="01090000002" if second_patient else "01090000001",
            portal_user_id=user.id,
            created_by_doctor_id=doctor.id,
        )
        db.add(patient)
        db.flush()
        older = Visit(
            clinic_id=clinic.id,
            doctor_id=doctor.id,
            patient_id=patient.id,
            specialty="باطنة",
            chief_complaint="ألم في البطن",
            visit_date=datetime.now(timezone.utc) - timedelta(days=5),
        )
        newer = Visit(
            clinic_id=clinic.id,
            doctor_id=doctor.id,
            patient_id=patient.id,
            specialty="صدر",
            chief_complaint="كحة",
            visit_date=datetime.now(timezone.utc) - timedelta(days=1),
        )
        db.add_all([older, newer])
        db.commit()
        return {
            "user_id": user.id,
            "patient_id": patient.id,
            "older_visit_id": older.id,
            "newer_visit_id": newer.id,
            "headers": {"Authorization": f"Bearer {create_access_token(user.id, user.role.value)}"},
        }


def install_manager(story_service, opening=None):
    manager = PatientOnboardingConversationManager(
        story_service=story_service,
        opening_generator=opening or FakeOpeningGenerator(),
    )
    app.dependency_overrides[get_onboarding_manager] = lambda: manager
    return manager


def test_start_selects_latest_authorized_visit_and_resume_does_not_regenerate_greeting(client: TestClient):
    identity = create_patient_context()
    opening = FakeOpeningGenerator()
    install_manager(QueueStoryService(), opening)

    first = client.post("/api/v1/patient/onboarding/start", headers=identity["headers"], json={})
    assert first.status_code == 201, first.text
    body = first.json()
    assert body["visit_context"]["visit_id"] == str(identity["newer_visit_id"])
    assert body["visit_context"]["specialty"] == "صدر"
    assert body["resumed"] is False
    assert "محمد" in body["opening_message"]

    resumed = client.post("/api/v1/patient/onboarding/start", headers=identity["headers"], json={})
    assert resumed.status_code == 201
    assert resumed.json()["session_id"] == body["session_id"]
    assert resumed.json()["resumed"] is True
    assert len(opening.calls) == 1


def test_explicit_visit_selection_and_status_are_patient_scoped(client: TestClient):
    identity = create_patient_context()
    install_manager(QueueStoryService())
    started = client.post(
        "/api/v1/patient/onboarding/start",
        headers=identity["headers"],
        json={"visit_id": str(identity["older_visit_id"])},
    )
    assert started.status_code == 201
    assert started.json()["visit_context"]["visit_id"] == str(identity["older_visit_id"])
    status_response = client.get(
        f"/api/v1/patient/onboarding/status?visit_id={identity['older_visit_id']}",
        headers=identity["headers"],
    )
    assert status_response.json()["has_session"] is True


def test_multi_turn_persists_draft_tracks_topics_and_reaches_review(client: TestClient):
    identity = create_patient_context()
    first_story = PatientStory(symptom_duration=reported("3 أيام", "بقالي 3 أيام"))
    second_story = PatientStory(
        symptom_duration=reported("3 أيام", "بقالي 3 أيام"),
        chronic_conditions=PatientReportedFact(status="denied", evidence=["معنديش أمراض مزمنة"]),
    )
    story_service = QueueStoryService(
        [
            processing_result(
                story=first_story,
                topic="chronic_conditions",
                question="تمام يا محمد، عندك أي أمراض مزمنة بتتابع معاها؟",
            ),
            processing_result(story=second_story, ready=True),
        ]
    )
    install_manager(story_service)
    session_id = client.post("/api/v1/patient/onboarding/start", headers=identity["headers"], json={}).json()["session_id"]

    first = client.post(
        "/api/v1/patient/onboarding/message",
        headers=identity["headers"],
        json={"session_id": session_id, "message": "بقالي 3 أيام", "client_request_id": "turn-0001"},
    )
    assert first.status_code == 200, first.text
    assert first.json()["selected_topic"] == "chronic_conditions"
    assert first.json()["ready_for_review"] is False

    second = client.post(
        "/api/v1/patient/onboarding/message",
        headers=identity["headers"],
        json={"session_id": session_id, "message": "معنديش أمراض مزمنة", "client_request_id": "turn-0002"},
    )
    assert second.status_code == 200
    assert second.json()["status"] == "ready_for_review"
    assert second.json()["ready_for_review"] is True
    assert story_service.calls[1].asked_topics == ["chronic_conditions"]

    loaded = client.get(
        f"/api/v1/patient/onboarding/session?session_id={session_id}",
        headers=identity["headers"],
    ).json()
    assert len(loaded["turns"]) == 2
    assert loaded["draft_story"]["symptom_duration"]["values"] == ["3 أيام"]
    summary = client.get(
        f"/api/v1/patient/onboarding/summary?session_id={session_id}",
        headers=identity["headers"],
    ).json()
    assert summary["clinical_verification"] == "unverified"
    assert summary["ready_for_review"] is True


def test_correction_replaces_draft_and_is_kept_as_patient_reported(client: TestClient):
    identity = create_patient_context()
    corrected_story = PatientStory(symptom_duration=reported("5 أيام تقريبًا", "بدأ من 5 أيام تقريبًا"))
    correction = StoryCorrection(
        field="symptom_duration",
        previous_value="3 أيام",
        corrected_value="5 أيام تقريبًا",
        evidence="بدأ من 5 أيام تقريبًا",
    )
    install_manager(
        QueueStoryService(
            [processing_result(story=corrected_story, ready=True, corrections=[correction])]
        )
    )
    session_id = client.post("/api/v1/patient/onboarding/start", headers=identity["headers"], json={}).json()["session_id"]
    response = client.post(
        "/api/v1/patient/onboarding/message",
        headers=identity["headers"],
        json={"session_id": session_id, "message": "بدأ من 5 أيام تقريبًا", "client_request_id": "correct-001"},
    )
    assert response.status_code == 200
    summary = client.get(
        f"/api/v1/patient/onboarding/summary?session_id={session_id}", headers=identity["headers"]
    ).json()
    assert summary["patient_reported_story"]["symptom_duration"]["values"] == ["5 أيام تقريبًا"]
    assert summary["corrections"][0]["previous_value"] == "3 أيام"
    assert summary["clinical_verification"] == "unverified"


def test_duplicate_client_request_is_idempotent_and_does_not_repeat_llm_processing(client: TestClient):
    identity = create_patient_context()
    service = QueueStoryService(
        [processing_result(topic="symptom_duration", question="الأعراض بدأت من إمتى تقريبًا؟")]
    )
    install_manager(service)
    session_id = client.post("/api/v1/patient/onboarding/start", headers=identity["headers"], json={}).json()["session_id"]
    payload = {"session_id": session_id, "message": "بطني وجعاني", "client_request_id": "same-request-001"}
    first = client.post("/api/v1/patient/onboarding/message", headers=identity["headers"], json=payload)
    second = client.post("/api/v1/patient/onboarding/message", headers=identity["headers"], json=payload)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert len(service.calls) == 1
    collision = client.post(
        "/api/v1/patient/onboarding/message",
        headers=identity["headers"],
        json={"session_id": session_id, "message": "رسالة مختلفة", "client_request_id": "same-request-001"},
    )
    assert collision.status_code == 409
    with SessionLocal() as db:
        assert db.query(PatientOnboardingTurn).filter_by(session_id=UUID(session_id)).count() == 1


def test_cross_patient_session_and_visit_access_are_denied(client: TestClient):
    owner = create_patient_context()
    other = create_patient_context(second_patient=True)
    install_manager(QueueStoryService())
    session_id = client.post("/api/v1/patient/onboarding/start", headers=owner["headers"], json={}).json()["session_id"]

    assert client.get(
        f"/api/v1/patient/onboarding/session?session_id={session_id}", headers=other["headers"]
    ).status_code == 404
    assert client.post(
        "/api/v1/patient/onboarding/start",
        headers=other["headers"],
        json={"visit_id": str(owner["older_visit_id"])},
    ).status_code == 404
    assert client.post(
        "/api/v1/patient/onboarding/message",
        headers=other["headers"],
        json={"session_id": session_id, "message": "محاولة", "client_request_id": "cross-0001"},
    ).status_code == 404


def test_provider_failure_returns_503_and_preserves_existing_draft(client: TestClient):
    identity = create_patient_context()
    failing = QueueStoryService(error=PatientStoryProviderError("provider unavailable"))
    install_manager(failing)
    session_id = client.post("/api/v1/patient/onboarding/start", headers=identity["headers"], json={}).json()["session_id"]
    response = client.post(
        "/api/v1/patient/onboarding/message",
        headers=identity["headers"],
        json={"session_id": session_id, "message": "بطني وجعاني", "client_request_id": "failed-001"},
    )
    assert response.status_code == 503
    loaded = client.get(
        f"/api/v1/patient/onboarding/session?session_id={session_id}", headers=identity["headers"]
    ).json()
    assert loaded["turns"] == []
    assert loaded["draft_story"]["symptoms"]["status"] == "unknown"


def test_invalid_structured_output_returns_502_and_preserves_existing_draft(client: TestClient):
    identity = create_patient_context()
    install_manager(QueueStoryService(error=PatientStoryInvalidOutputError("invalid provider JSON")))
    session_id = client.post("/api/v1/patient/onboarding/start", headers=identity["headers"], json={}).json()["session_id"]
    response = client.post(
        "/api/v1/patient/onboarding/message",
        headers=identity["headers"],
        json={"session_id": session_id, "message": "بطني وجعاني", "client_request_id": "invalid-001"},
    )
    assert response.status_code == 502
    assert "invalid provider JSON" not in response.text
    loaded = client.get(
        f"/api/v1/patient/onboarding/session?session_id={session_id}", headers=identity["headers"]
    ).json()
    assert loaded["turns"] == []
    assert loaded["draft_story"]["symptoms"]["status"] == "unknown"


def test_authenticated_voice_websocket_streams_turn_through_existing_services(client: TestClient):
    identity = create_patient_context()
    story_service = QueueStoryService([
        processing_result(
            story=PatientStory(symptom_duration=reported("تلات أيام", "بقالي تلات أيام")),
            topic="chronic_conditions",
            question="تمام، وإيه الأمراض المزمنة اللي بتتابع معاها؟",
        )
    ])
    install_manager(story_service)
    speech = FakeSpeechService()
    voice = FakeTtsService()
    app.dependency_overrides[onboarding_api.get_onboarding_speech_service] = lambda: speech
    app.dependency_overrides[onboarding_api.get_onboarding_tts_service] = lambda: voice
    session_id = client.post(
        "/api/v1/patient/onboarding/start", headers=identity["headers"], json={}
    ).json()["session_id"]
    issued = client.post(
        "/api/v1/patient/onboarding/voice-ticket",
        headers=identity["headers"],
        json={"session_id": session_id},
    )
    assert issued.status_code == 200
    ticket = issued.json()["ticket"]

    with client.websocket_connect("/api/v1/patient/onboarding/voice") as websocket:
        websocket.send_json({"type": "authenticate", "ticket": ticket})
        assert websocket.receive_json()["type"] == "session_ready"
        websocket.send_json({"type": "call_start"})
        assert websocket.receive_json()["type"] == "assistant_response"
        assert websocket.receive_json()["type"] == "assistant_audio_start"
        assert websocket.receive_json()["sequence"] == 0
        assert websocket.receive_bytes() == b"ID3-stream-1"
        assert websocket.receive_json()["sequence"] == 1
        assert websocket.receive_bytes() == b"stream-2"
        assert websocket.receive_json()["type"] == "assistant_audio_end"

        websocket.send_json({
            "type": "turn_start",
            "turn_id": "voice-turn-001",
            "filename": "patient-story.wav",
            "content_type": "audio/wav",
            "consent_confirmed": True,
        })
        assert websocket.receive_json()["type"] == "turn_accepted"
        websocket.send_json({"type": "audio_chunk", "turn_id": "voice-turn-001", "sequence": 0})
        websocket.send_bytes(WAV)
        websocket.send_json({"type": "turn_end", "turn_id": "voice-turn-001", "last_sequence": 0})
        assert websocket.receive_json()["type"] == "transcribing"
        assert websocket.receive_json()["type"] == "transcription_complete"
        assert websocket.receive_json()["type"] == "processing"
        answer = websocket.receive_json()
        assert answer["type"] == "assistant_response"
        assert answer["selected_topic"] == "chronic_conditions"
        assert answer["ready_for_review"] is False
        assert websocket.receive_json()["type"] == "assistant_audio_start"
        assert websocket.receive_json()["sequence"] == 0
        websocket.receive_bytes()
        assert websocket.receive_json()["sequence"] == 1
        websocket.receive_bytes()
        assert websocket.receive_json()["type"] == "assistant_audio_end"
        websocket.send_json({
            "type": "turn_start",
            "turn_id": "voice-turn-001",
            "filename": "patient-story.wav",
            "content_type": "audio/wav",
            "consent_confirmed": True,
        })
        duplicate = websocket.receive_json()
        assert duplicate["type"] == "recoverable_error"
        assert duplicate["code"] == "duplicate_turn"
        websocket.send_json({"type": "call_end"})
        assert websocket.receive_json()["type"] == "call_ended"

    assert len(speech.calls) == 1
    assert len(story_service.calls) == 1
    with SessionLocal() as db:
        assert db.query(PatientOnboardingTurn).filter_by(
            session_id=UUID(session_id), client_request_id="voice-voice-turn-001"
        ).count() == 1


def test_voice_websocket_rejects_missing_invalid_and_cross_patient_session(client: TestClient):
    first = create_patient_context()
    second = create_patient_context(second_patient=True)
    install_manager(QueueStoryService())
    session_id = client.post(
        "/api/v1/patient/onboarding/start", headers=first["headers"], json={}
    ).json()["session_id"]
    cross = client.post(
        "/api/v1/patient/onboarding/voice-ticket",
        headers=second["headers"],
        json={"session_id": session_id},
    )
    assert cross.status_code == 404
    with pytest.raises(Exception):
        with client.websocket_connect("/api/v1/patient/onboarding/voice") as websocket:
            websocket.send_json({"type": "authenticate", "ticket": "invalid"})
            websocket.receive_json()


def test_stop_request_pauses_and_remains_resumable(client: TestClient):
    identity = create_patient_context()
    install_manager(QueueStoryService([processing_result(ready=True)]))
    session_id = client.post("/api/v1/patient/onboarding/start", headers=identity["headers"], json={}).json()["session_id"]
    response = client.post(
        "/api/v1/patient/onboarding/message",
        headers=identity["headers"],
        json={"session_id": session_id, "message": "مش عايز أكمل دلوقتي", "client_request_id": "pause-0001"},
    )
    assert response.json()["stage"] == "paused"
    assert response.json()["status"] == "in_progress"
    assert response.json()["ready_for_review"] is False
    resumed = client.post("/api/v1/patient/onboarding/start", headers=identity["headers"], json={}).json()
    assert resumed["session_id"] == session_id
    assert resumed["resumed"] is True


def test_database_constraint_prevents_duplicate_active_sessions_for_same_visit():
    identity = create_patient_context()
    with SessionLocal() as db:
        first = PatientOnboardingSession(
            patient_id=identity["patient_id"],
            visit_id=identity["newer_visit_id"],
            status="in_progress",
            stage="storytelling",
            draft_story=PatientStory().model_dump(mode="json"),
            asked_topics=[],
            corrections=[],
            uncertainty={},
            opening_message="رسالة أولى",
        )
        db.add(first)
        db.commit()
        db.add(
            PatientOnboardingSession(
                patient_id=identity["patient_id"],
                visit_id=identity["newer_visit_id"],
                status="in_progress",
                stage="storytelling",
                draft_story=PatientStory().model_dump(mode="json"),
                asked_topics=[],
                corrections=[],
                uncertainty={},
                opening_message="رسالة ثانية",
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


@pytest.mark.anyio
async def test_opening_generation_uses_structured_persona_and_safe_fallback():
    valid_provider = FakeTextProvider('{"message":"إزيك يا محمد، احكيلي براحتك إيه اللي حصل في زيارتك؟"}')
    generated = await PatientOnboardingOpeningGenerator(valid_provider).generate(
        first_name="محمد", specialty="باطنة", chief_complaint="ألم في البطن"
    )
    assert generated.startswith("إزيك يا محمد")
    assert generated == "إزيك يا محمد، احكيلي براحتك إيه اللي حصل في زيارتك؟"
    assert valid_provider.calls == 1

    fallback = await PatientOnboardingOpeningGenerator(FakeTextProvider(error=RuntimeError("busy"))).generate(
        first_name="محمد", specialty="باطنة", chief_complaint="ألم في البطن"
    )
    assert "محمد" in fallback
    assert "باطنة" in fallback
    assert "ألم في البطن" in fallback
    assert fallback.count("؟") == 1

    translated = PatientOnboardingOpeningGenerator.fallback("محمد", "Internal medicine", "الم في البطن")
    assert "دكتور باطنة" in translated
    assert "Internal medicine" not in translated


def test_patient_authentication_and_profile_are_required(client: TestClient):
    install_manager(QueueStoryService())
    assert client.post("/api/v1/patient/onboarding/start", json={}).status_code == 401
    doctor = client.post(
        "/api/v1/auth/login", json={"identifier": "doctor@example.com", "password": "Doctor123!"}
    ).json()["access_token"]
    assert client.post(
        "/api/v1/patient/onboarding/start",
        headers={"Authorization": f"Bearer {doctor}"},
        json={},
    ).status_code == 403

    with SessionLocal() as db:
        orphan = User(
            email="orphan-patient@example.com",
            display_name="No Record",
            password_hash=hash_password("Patient123!"),
            role=UserRole.PATIENT,
        )
        db.add(orphan)
        db.commit()
        orphan_token = create_access_token(orphan.id, orphan.role.value)
    assert client.post(
        "/api/v1/patient/onboarding/start",
        headers={"Authorization": f"Bearer {orphan_token}"},
        json={},
    ).status_code == 404


def test_patient_audio_transcription_is_authorized_validated_and_not_persisted(client: TestClient):
    owner = create_patient_context()
    other = create_patient_context(second_patient=True)
    install_manager(QueueStoryService())
    session_id = client.post("/api/v1/patient/onboarding/start", headers=owner["headers"], json={}).json()["session_id"]
    speech = FakeSpeechService()
    app.dependency_overrides[onboarding_api.get_onboarding_speech_service] = lambda: speech

    denied = client.post(
        "/api/v1/patient/onboarding/transcribe",
        headers=other["headers"],
        data={"session_id": session_id, "consent_confirmed": "true"},
        files={"file": ("story.wav", WAV, "audio/wav")},
    )
    assert denied.status_code == 404
    no_consent = client.post(
        "/api/v1/patient/onboarding/transcribe",
        headers=owner["headers"],
        data={"session_id": session_id, "consent_confirmed": "false"},
        files={"file": ("story.wav", WAV, "audio/wav")},
    )
    assert no_consent.status_code == 409
    bad_audio = client.post(
        "/api/v1/patient/onboarding/transcribe",
        headers=owner["headers"],
        data={"session_id": session_id, "consent_confirmed": "true"},
        files={"file": ("story.wav", b"not-wave", "audio/wav")},
    )
    assert bad_audio.status_code == 415
    response = client.post(
        "/api/v1/patient/onboarding/transcribe",
        headers=owner["headers"],
        data={"session_id": session_id, "consent_confirmed": "true"},
        files={"file": ("story.wav", WAV, "audio/wav")},
    )
    assert response.status_code == 200, response.text
    assert response.json()["transcript"] == "بطني بتوجعني بقالي تلات أيام"
    assert len(speech.calls) == 1
    with SessionLocal() as db:
        session = db.get(PatientOnboardingSession, UUID(session_id))
        assert session.draft_story["symptoms"]["status"] == "unknown"
        assert db.query(PatientOnboardingTurn).filter_by(session_id=session.id).count() == 0


def test_authenticated_onboarding_speech_uses_server_text_and_short_retry_cache(client: TestClient):
    owner = create_patient_context()
    other = create_patient_context(second_patient=True)
    service = QueueStoryService(
        [processing_result(topic="symptom_duration", question="الأعراض بدأت من إمتى تقريبًا؟")]
    )
    install_manager(service)
    session_id = client.post("/api/v1/patient/onboarding/start", headers=owner["headers"], json={}).json()["session_id"]
    tts = FakeTtsService()
    app.dependency_overrides[onboarding_api.get_onboarding_tts_service] = lambda: tts

    assert client.get(f"/api/v1/patient/onboarding/speech?session_id={session_id}").status_code == 401

    opening = client.post(
        "/api/v1/patient/onboarding/speech",
        headers=owner["headers"],
        json={"session_id": session_id},
    )
    assert opening.status_code == 200
    assert opening.headers["content-type"].startswith("audio/mpeg")
    assert opening.headers["x-careloop-voice-cache"] == "miss"
    repeated = client.post(
        "/api/v1/patient/onboarding/speech",
        headers=owner["headers"],
        json={"session_id": session_id},
    )
    assert repeated.headers["x-careloop-voice-cache"] == "hit"
    assert len(tts.calls) == 1
    streamed = client.get(
        f"/api/v1/patient/onboarding/speech?session_id={session_id}",
        headers=owner["headers"],
    )
    assert streamed.status_code == 200
    assert streamed.content == b"ID3synthetic-mp3"
    assert streamed.headers["x-careloop-voice-cache"] == "hit"

    request_id = "voice-turn-001"
    message = client.post(
        "/api/v1/patient/onboarding/message",
        headers=owner["headers"],
        json={"session_id": session_id, "message": "بطني وجعاني", "client_request_id": request_id},
    )
    assert message.status_code == 200
    turn_audio = client.post(
        "/api/v1/patient/onboarding/speech",
        headers=owner["headers"],
        json={"session_id": session_id, "client_request_id": request_id},
    )
    assert turn_audio.status_code == 200
    assert tts.calls[-1][0] == message.json()["assistant_message"]
    assert tts.calls[-1][1] is False
    assert client.post(
        "/api/v1/patient/onboarding/speech",
        headers=other["headers"],
        json={"session_id": session_id},
    ).status_code == 404


def test_tts_failure_does_not_erase_persisted_text_turn(client: TestClient):
    identity = create_patient_context()
    install_manager(QueueStoryService([processing_result(ready=True)]))
    session_id = client.post("/api/v1/patient/onboarding/start", headers=identity["headers"], json={}).json()["session_id"]
    request_id = "tts-failure-001"
    processed = client.post(
        "/api/v1/patient/onboarding/message",
        headers=identity["headers"],
        json={"session_id": session_id, "message": "دي كل التفاصيل", "client_request_id": request_id},
    )
    app.dependency_overrides[onboarding_api.get_onboarding_tts_service] = lambda: FakeTtsService(
        TextToSpeechCreditsError("no credits")
    )
    voice = client.post(
        "/api/v1/patient/onboarding/speech",
        headers=identity["headers"],
        json={"session_id": session_id, "client_request_id": request_id},
    )
    assert voice.status_code == 402
    loaded = client.get(
        f"/api/v1/patient/onboarding/session?session_id={session_id}", headers=identity["headers"]
    ).json()
    assert loaded["turns"][0]["assistant_message"] == processed.json()["assistant_message"]
    assert loaded["status"] == "ready_for_review"
