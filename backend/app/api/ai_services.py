from collections import defaultdict, deque
from time import monotonic

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.api.deps import require_doctor
from app.core.config import get_settings
from app.models import User
from app.services.text_to_speech import (
    ElevenLabsTextToSpeechService,
    TextToSpeechAuthenticationError,
    TextToSpeechCreditsError,
    TextToSpeechInputError,
    TextToSpeechNotConfiguredError,
    TextToSpeechProviderError,
    TextToSpeechRateLimitError,
    TextToSpeechTimeoutError,
    TextToSpeechVoiceError,
)

router = APIRouter(prefix="/api/v1/ai", tags=["AI service diagnostics"])
_requests: dict[str, deque[float]] = defaultdict(deque)
_WINDOW_SECONDS = 60.0
_MAX_REQUESTS = 5


class TtsTestIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)


def get_text_to_speech_service() -> ElevenLabsTextToSpeechService:
    return ElevenLabsTextToSpeechService()


def _enforce_development_rate_limit(user_id: str) -> None:
    now = monotonic()
    bucket = _requests[user_id]
    while bucket and now - bucket[0] >= _WINDOW_SECONDS:
        bucket.popleft()
    if len(bucket) >= _MAX_REQUESTS:
        raise HTTPException(status_code=429, detail="TTS test rate limit reached")
    bucket.append(now)


@router.post("/tts/test")
async def test_text_to_speech(
    payload: TtsTestIn,
    user: User = Depends(require_doctor),
    service: ElevenLabsTextToSpeechService = Depends(get_text_to_speech_service),
):
    environment = get_settings().careloop_environment.strip().lower()
    if environment not in {"development", "synthetic-staging", "test"}:
        raise HTTPException(status_code=404, detail="Endpoint not available")
    _enforce_development_rate_limit(str(user.id))
    try:
        # Arbitrary diagnostic text may contain sensitive data, so this endpoint
        # never opts into the reusable phrase cache.
        result = await service.synthesize_speech(payload.text, cacheable=False)
    except TextToSpeechNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail="Text-to-speech is not configured") from exc
    except TextToSpeechInputError as exc:
        raise HTTPException(status_code=422, detail="Speech text is invalid") from exc
    except TextToSpeechTimeoutError as exc:
        raise HTTPException(status_code=504, detail="Text-to-speech timed out") from exc
    except TextToSpeechCreditsError as exc:
        raise HTTPException(status_code=402, detail="Text-to-speech credits are insufficient") from exc
    except TextToSpeechRateLimitError as exc:
        raise HTTPException(status_code=429, detail="Text-to-speech is temporarily busy") from exc
    except (TextToSpeechAuthenticationError, TextToSpeechVoiceError) as exc:
        raise HTTPException(status_code=502, detail="Text-to-speech configuration was rejected") from exc
    except TextToSpeechProviderError as exc:
        raise HTTPException(status_code=502, detail="Text-to-speech provider is unavailable") from exc
    return Response(
        content=result.audio,
        media_type=result.media_type,
        headers={
            "Cache-Control": "no-store, private",
            "Content-Disposition": "inline; filename=careloop-tts-test.mp3",
            "X-CareLoop-TTS-Model": result.model,
        },
    )
