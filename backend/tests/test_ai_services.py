from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api import ai_services as ai_api
from app.core.config import Settings, get_settings
from app.main import app
from app.services.rag_answer_provider import GroqRagAnswerProvider
from app.services.speech_to_text import SpeechToTextService
from app.services.text_to_speech import (
    ElevenLabsTextToSpeechService,
    SynthesizedSpeech,
    TextToSpeechAuthenticationError,
    TextToSpeechCreditsError,
    TextToSpeechNotConfiguredError,
    TextToSpeechRateLimitError,
    TextToSpeechTimeoutError,
)


class FakeResponse:
    def __init__(self, status_code=200, content=b"ID3-audio", payload=None):
        self.status_code = status_code
        self.content = content
        self._payload = payload or {}

    def json(self):
        return self._payload


class FakeHttpClient:
    def __init__(self, response=None, error=None):
        self.response = response or FakeResponse()
        self.error = error
        self.calls = []

    async def post(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        if self.error:
            raise self.error
        return self.response


def tts_settings(**overrides) -> Settings:
    values = {
        "elevenlabs_api_key": "test-key",
        "elevenlabs_voice_id": "custom-voice-id",
        "elevenlabs_model_id": "eleven_multilingual_v2",
        "elevenlabs_output_format": "mp3_44100_128",
        "elevenlabs_max_text_chars": 500,
    }
    values.update(overrides)
    return Settings(**values)


@pytest.fixture(autouse=True)
def clear_tts_process_state():
    ElevenLabsTextToSpeechService._cache.clear()
    ai_api._requests.clear()
    yield
    app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_elevenlabs_arabic_tts_uses_custom_voice_model_and_mp3():
    client = FakeHttpClient()
    service = ElevenLabsTextToSpeechService(tts_settings(), client)
    result = await service.synthesize_speech("إزيك، عامل إيه النهارده؟")
    assert result.audio == b"ID3-audio"
    assert result.media_type == "audio/mpeg"
    assert result.voice_id == "custom-voice-id"
    args, kwargs = client.calls[0]
    assert args[0].endswith("/text-to-speech/custom-voice-id")
    assert kwargs["headers"]["xi-api-key"] == "test-key"
    assert kwargs["params"]["output_format"] == "mp3_44100_128"
    assert kwargs["json"] == {"text": "إزيك، عامل إيه النهارده؟", "model_id": "eleven_multilingual_v2"}


@pytest.mark.anyio
async def test_elevenlabs_http_streaming_uses_multilingual_model_and_yields_audio():
    captured = {}

    def handler(request: httpx.Request):
        captured["url"] = str(request.url)
        captured["api_key"] = request.headers.get("xi-api-key")
        captured["body"] = request.read()
        return httpx.Response(200, content=b"ID3-streamed-audio", headers={"content-type": "audio/mpeg"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        service = ElevenLabsTextToSpeechService(tts_settings(), client)
        chunks = [chunk async for chunk in service.stream_speech("سؤال مصري تجريبي؟")]
    finally:
        await client.aclose()
    assert b"".join(chunks) == b"ID3-streamed-audio"
    assert "/text-to-speech/custom-voice-id/stream" in captured["url"]
    assert "output_format=mp3_44100_128" in captured["url"]
    assert captured["api_key"] == "test-key"
    assert b'"model_id":"eleven_multilingual_v2"' in captured["body"]


@pytest.mark.anyio
async def test_cache_is_explicit_and_process_memory_only():
    client = FakeHttpClient()
    service = ElevenLabsTextToSpeechService(tts_settings(), client)
    first = await service.synthesize_speech("أهلًا بيك في CareLoop", cacheable=True)
    second = await service.synthesize_speech("أهلًا بيك في CareLoop", cacheable=True)
    assert first.from_cache is False
    assert second.from_cache is True
    assert len(client.calls) == 1
    # Default behavior never reuses arbitrary/potentially sensitive text.
    await service.synthesize_speech("تفاصيل خاصة بالمريض")
    await service.synthesize_speech("تفاصيل خاصة بالمريض")
    assert len(client.calls) == 3


@pytest.mark.anyio
async def test_missing_tts_credentials_and_timeout_are_safe():
    with pytest.raises(TextToSpeechNotConfiguredError):
        await ElevenLabsTextToSpeechService(tts_settings(elevenlabs_api_key=None)).synthesize_speech("اختبار")
    request = httpx.Request("POST", "https://api.elevenlabs.io")
    client = FakeHttpClient(error=httpx.ReadTimeout("timeout", request=request))
    with pytest.raises(TextToSpeechTimeoutError):
        await ElevenLabsTextToSpeechService(tts_settings(), client).synthesize_speech("اختبار")


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("status_code", "payload", "error_type"),
    [
        (401, {"detail": {"code": "invalid_api_key"}}, TextToSpeechAuthenticationError),
        (402, {"detail": {"code": "insufficient_credits"}}, TextToSpeechCreditsError),
        (400, {"detail": {"status": "quota_exceeded"}}, TextToSpeechCreditsError),
        (401, {"detail": {"status": "quota_exceeded"}}, TextToSpeechCreditsError),
        (401, {"detail": {"status": "missing_permissions"}}, TextToSpeechAuthenticationError),
        (429, {"detail": {"code": "rate_limit_exceeded"}}, TextToSpeechRateLimitError),
    ],
)
async def test_elevenlabs_provider_errors_are_classified(status_code, payload, error_type):
    service = ElevenLabsTextToSpeechService(tts_settings(), FakeHttpClient(FakeResponse(status_code, b"", payload)))
    with pytest.raises(error_type):
        await service.synthesize_speech("اختبار آمن")


class FakeTtsService:
    def __init__(self, error=None):
        self.error = error
        self.calls = []

    async def synthesize_speech(self, text, voice_id=None, *, cacheable=False):
        self.calls.append((text, voice_id, cacheable))
        if self.error:
            raise self.error
        return SynthesizedSpeech(b"ID3-endpoint", "audio/mpeg", "mp3_44100_128", "eleven_multilingual_v2", "hidden-voice")


def _doctor_token(client: TestClient) -> str:
    response = client.post("/api/v1/auth/login", json={"email": "doctor@example.com", "password": "Doctor123!"})
    assert response.status_code == 200
    return response.json()["access_token"]


def test_tts_test_endpoint_is_authenticated_development_only_and_returns_audio():
    with TestClient(app) as client:
        assert client.post("/api/v1/ai/tts/test", json={"text": "اختبار"}).status_code == 401
        token = _doctor_token(client)
        fake = FakeTtsService()
        app.dependency_overrides[ai_api.get_text_to_speech_service] = lambda: fake
        response = client.post(
            "/api/v1/ai/tts/test",
            headers={"Authorization": f"Bearer {token}"},
            json={"text": "إزيك، عامل إيه النهارده؟"},
        )
        assert response.status_code == 200
        assert response.content == b"ID3-endpoint"
        assert response.headers["content-type"].startswith("audio/mpeg")
        assert response.headers["cache-control"] == "no-store, private"
        assert "hidden-voice" not in str(response.headers)
        assert fake.calls[0][2] is False

        settings = get_settings()
        original = settings.careloop_environment
        settings.careloop_environment = "production"
        try:
            hidden = client.post(
                "/api/v1/ai/tts/test",
                headers={"Authorization": f"Bearer {token}"},
                json={"text": "اختبار"},
            )
            assert hidden.status_code == 404
        finally:
            settings.careloop_environment = original


def test_tts_endpoint_maps_credit_failure_without_leaking_provider_details():
    with TestClient(app) as client:
        token = _doctor_token(client)
        app.dependency_overrides[ai_api.get_text_to_speech_service] = lambda: FakeTtsService(TextToSpeechCreditsError("secret provider response"))
        response = client.post(
            "/api/v1/ai/tts/test",
            headers={"Authorization": f"Bearer {token}"},
            json={"text": "اختبار"},
        )
        assert response.status_code == 402
        assert "secret provider response" not in response.text


def test_tts_test_endpoint_rate_limits_credit_usage_per_doctor():
    with TestClient(app) as client:
        token = _doctor_token(client)
        app.dependency_overrides[ai_api.get_text_to_speech_service] = lambda: FakeTtsService()
        headers = {"Authorization": f"Bearer {token}"}
        for index in range(5):
            response = client.post("/api/v1/ai/tts/test", headers=headers, json={"text": f"عبارة تجريبية {index}"})
            assert response.status_code == 200
        limited = client.post("/api/v1/ai/tts/test", headers=headers, json={"text": "محاولة إضافية"})
        assert limited.status_code == 429


@pytest.mark.anyio
async def test_existing_stt_async_adapter_reuses_whisper_service():
    create = lambda **_kwargs: SimpleNamespace(text="نص عربي تجريبي")
    client = SimpleNamespace(audio=SimpleNamespace(transcriptions=SimpleNamespace(create=create)))
    service = SpeechToTextService(Settings(groq_stt_model="whisper-large-v3"), client)
    result = await service.transcribe_audio(filename="sample.wav", content_type="audio/wav", data=b"synthetic")
    assert result == "نص عربي تجريبي"


class FakeCompletions:
    def __init__(self):
        self.kwargs = None

    async def create(self, **kwargs):
        self.kwargs = kwargs
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="أهلًا بيك، احكيلي براحتك."))])


@pytest.mark.anyio
async def test_existing_gpt_oss_adapter_generates_text_with_selected_model():
    completions = FakeCompletions()
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    settings = Settings(groq_api_key="test", rag_answer_provider="groq", rag_answer_model="openai/gpt-oss-120b")
    provider = GroqRagAnswerProvider(settings, client)
    result = await provider.generate_text(
        'Respond naturally in Egyptian Arabic: "أهلًا يا محمد"',
        max_completion_tokens=3000,
        reasoning_effort="low",
    )
    assert result == "أهلًا بيك، احكيلي براحتك."
    assert completions.kwargs["model"] == "openai/gpt-oss-120b"
    assert completions.kwargs["max_completion_tokens"] == 3000
    assert completions.kwargs["extra_body"]["reasoning_effort"] == "low"
    assert "response_format" not in completions.kwargs
