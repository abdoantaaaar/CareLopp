from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.doctor import get_speech_to_text_service
from app.core.config import Settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models import DoctorPatientLink, DoctorProfile, User, UserRole, Visit, VisitStatus
from app.services.speech_to_text import (
    SpeechProviderRateLimitError,
    SpeechToTextService,
    TranscriptionResult,
    UnclearTranscriptionError,
)
from tests.test_api import login


WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 24


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


class FakeGroqTranscriptions:
    def __init__(self, response=None, error=None):
        self.response = response or {"text": "نص عربي اصطناعي"}
        self.error = error
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.response


class FakeGroq:
    def __init__(self, response=None, error=None):
        self.audio = type("Audio", (), {})()
        self.audio.transcriptions = FakeGroqTranscriptions(response=response, error=error)


def test_speech_service_uses_configured_high_accuracy_arabic_model():
    client = FakeGroq()
    settings = Settings(groq_api_key="test-key", groq_stt_model="whisper-large-v3")
    result = SpeechToTextService(settings=settings, client=client).transcribe(filename="sample.wav", content_type="audio/wav", data=WAV)
    call = client.audio.transcriptions.calls[0]
    assert result == TranscriptionResult(text="نص عربي اصطناعي", language="ar", model="whisper-large-v3")
    assert call["model"] == "whisper-large-v3"
    assert call["language"] == "ar"
    assert call["temperature"] == 0.0
    assert call["response_format"] == "verbose_json"
    assert "المصرية" in call["prompt"]
    assert "روشتة" in call["prompt"]


def test_unclear_speech_is_not_silently_accepted_as_medical_information():
    client = FakeGroq(response={"text": "كلام غير موثوق", "segments": [{"no_speech_prob": 0.99}]})
    with pytest.raises(UnclearTranscriptionError):
        SpeechToTextService(settings=Settings(groq_api_key="test"), client=client).transcribe(filename="sample.wav", content_type="audio/wav", data=WAV)


def test_clear_short_denial_is_preserved_without_spelling_or_clinical_rewrite():
    client = FakeGroq(response={"text": "لأ", "segments": [{"no_speech_prob": 0.01, "avg_logprob": -0.1}]})
    result = SpeechToTextService(settings=Settings(groq_api_key="test"), client=client).transcribe(filename="sample.wav", content_type="audio/wav", data=WAV)
    assert result.text == "لأ"


def _doctor_and_visit(client: TestClient):
    doctor_token = login(client, "doctor@example.com", "Doctor123!")
    headers = {"Authorization": f"Bearer {doctor_token}"}
    invitation = client.post("/api/v1/doctor/patient-invitations", headers=headers, json={}).json()
    activation = client.post(
        "/api/v1/auth/activate-patient",
        json={"invitation_code": invitation["invitation_code"], "email": "speech-patient@example.com", "display_name": "Speech Patient", "phone": "01000000011", "password": "Patient123!"},
    )
    patient_id = activation.json()["user"]["id"]
    visit = client.post(f"/api/v1/doctor/patients/{patient_id}/visits", headers=headers, json={"recording_consent": True})
    return doctor_token, activation.json()["access_token"], visit.json()["id"]


def test_transcription_endpoint_requires_authorization_and_rejects_bad_audio(client: TestClient):
    doctor_token, patient_token, visit_id = _doctor_and_visit(client)
    patient_headers = {"Authorization": f"Bearer {patient_token}"}
    assert client.post(f"/api/v1/doctor/visits/{visit_id}/transcribe", headers=patient_headers, files={"file": ("a.wav", WAV, "audio/wav")}).status_code == 403
    assert client.post(f"/api/v1/doctor/visits/{visit_id}/transcribe", headers={"Authorization": f"Bearer {doctor_token}"}, files={"file": ("a.txt", b"not audio", "text/plain")}).status_code == 415
    assert client.post(f"/api/v1/doctor/visits/{visit_id}/transcribe", headers={"Authorization": f"Bearer {doctor_token}"}, files={"file": ("a.wav", b"", "audio/wav")}).status_code == 400
    oversized = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"x" * (20 * 1024 * 1024)
    assert client.post(f"/api/v1/doctor/visits/{visit_id}/transcribe", headers={"Authorization": f"Bearer {doctor_token}"}, files={"file": ("large.wav", oversized, "audio/wav")}).status_code == 413
    assert client.post(f"/api/v1/doctor/visits/{visit_id}/transcribe", headers={"Authorization": f"Bearer {doctor_token}"}).status_code == 422


def test_transcription_requires_persisted_explicit_consent(client: TestClient):
    doctor_token = login(client, "doctor@example.com", "Doctor123!")
    headers = {"Authorization": f"Bearer {doctor_token}"}
    invitation = client.post("/api/v1/doctor/patient-invitations", headers=headers, json={}).json()
    activation = client.post(
        "/api/v1/auth/activate-patient",
        json={"invitation_code": invitation["invitation_code"], "email": "no-consent@example.com", "display_name": "No Consent", "phone": "01000000012", "password": "Patient123!"},
    )
    patient_id = activation.json()["user"]["id"]
    visit_id = client.post(
        f"/api/v1/doctor/patients/{patient_id}/visits",
        headers=headers,
        json={"recording_consent": False},
    ).json()["id"]
    response = client.post(
        f"/api/v1/doctor/visits/{visit_id}/transcribe",
        headers=headers,
        files={"file": ("recording.wav", WAV, "audio/wav")},
    )
    assert response.status_code == 409


def test_transcription_endpoint_returns_transcript_and_maps_provider_errors(client: TestClient):
    doctor_token, _patient_token, visit_id = _doctor_and_visit(client)
    headers = {"Authorization": f"Bearer {doctor_token}"}
    fake = FakeGroq()
    app.dependency_overrides[get_speech_to_text_service] = lambda: SpeechToTextService(settings=Settings(groq_api_key="test-key"), client=fake)
    try:
        response = client.post(f"/api/v1/doctor/visits/{visit_id}/transcribe", headers=headers, files={"file": ("recording.wav", WAV, "audio/wav")})
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["visit_id"] == visit_id
        assert payload["status"] == "completed"
        assert payload["transcript"] == "نص عربي اصطناعي"
        assert payload["language"] == "ar"
        assert payload["model"] == "whisper-large-v3"

        class RateLimitedService:
            def transcribe(self, **_kwargs):
                raise SpeechProviderRateLimitError("test")

        app.dependency_overrides[get_speech_to_text_service] = lambda: RateLimitedService()
        assert client.post(f"/api/v1/doctor/visits/{visit_id}/transcribe", headers=headers, files={"file": ("recording.wav", WAV, "audio/wav")}).status_code == 429
    finally:
        app.dependency_overrides.pop(get_speech_to_text_service, None)


def test_transcription_endpoint_does_not_allow_another_doctors_visit(client: TestClient):
    doctor_token = login(client, "doctor@example.com", "Doctor123!")
    with SessionLocal() as db:
        other = User(email="other-doctor@example.com", display_name="Other Doctor", password_hash=hash_password("Doctor123!"), role=UserRole.DOCTOR)
        db.add(other)
        db.flush()
        db.add(DoctorProfile(user_id=other.id, specialty="Testing"))
        patient = User(email="other-patient@example.com", display_name="Other Patient", password_hash=hash_password("Patient123!"), role=UserRole.PATIENT)
        db.add(patient)
        db.flush()
        db.add(DoctorPatientLink(doctor_id=other.id, patient_id=patient.id))
        visit = Visit(doctor_id=other.id, patient_id=patient.id, status=VisitStatus.IN_PROGRESS)
        db.add(visit)
        db.commit()
        visit_id = str(visit.id)
    response = client.post(f"/api/v1/doctor/visits/{visit_id}/transcribe", headers={"Authorization": f"Bearer {doctor_token}"}, files={"file": ("recording.wav", WAV, "audio/wav")})
    assert response.status_code == 404


def test_transcription_endpoint_is_safe_when_groq_is_not_configured(client: TestClient):
    doctor_token, _patient_token, visit_id = _doctor_and_visit(client)
    response = client.post(
        f"/api/v1/doctor/visits/{visit_id}/transcribe",
        headers={"Authorization": f"Bearer {doctor_token}"},
        files={"file": ("recording.wav", WAV, "audio/wav")},
    )
    assert response.status_code == 503
