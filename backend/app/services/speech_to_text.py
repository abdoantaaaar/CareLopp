"""Groq-backed Arabic speech transcription.

This service deliberately returns raw speech text only. It does not summarize,
interpret, diagnose, or persist audio/transcripts.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from groq import APIConnectionError, APIStatusError, APITimeoutError, Groq
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings, get_settings


class SpeechToTextError(RuntimeError):
    """Base class for safe provider-facing transcription failures."""


class SpeechProviderNotConfiguredError(SpeechToTextError):
    pass


class SpeechProviderTimeoutError(SpeechToTextError):
    pass


class SpeechProviderRateLimitError(SpeechToTextError):
    pass


class SpeechProviderAuthError(SpeechToTextError):
    pass


class SpeechProviderUnavailableError(SpeechToTextError):
    pass


class EmptyTranscriptionError(SpeechToTextError):
    pass


class UnclearTranscriptionError(EmptyTranscriptionError):
    """Acoustic metadata indicates that the recording should be repeated."""


@dataclass(frozen=True)
class TranscriptionResult:
    text: str
    language: str
    model: str


class SpeechToTextService:
    def __init__(self, settings: Settings | None = None, client: Any | None = None):
        self.settings = settings or get_settings()
        self._client = client

    @property
    def client(self):
        if self._client is None:
            if not self.settings.groq_api_key:
                raise SpeechProviderNotConfiguredError("Speech transcription is not configured")
            self._client = Groq(
                api_key=self.settings.groq_api_key,
                timeout=self.settings.groq_timeout_seconds,
                max_retries=0,
            )
        return self._client

    def transcribe(self, *, filename: str, content_type: str, data: bytes) -> TranscriptionResult:
        try:
            response = self.client.audio.transcriptions.create(
                file=(filename, data, content_type),
                model=self.settings.groq_stt_model,
                language="ar",
                temperature=0.0,
                # Style context only; no patient names, diagnoses, drug lists
                # or previous clinical facts are injected into recognition.
                prompt=(
                    "حوار باللغة العربية باللهجة المصرية، اكتبه كما قيل بما فيه التردد والنفي والأرقام. "
                    "مصطلحات محتملة في كلام الطبيب: روشتة، وصفة طبية، افتحلي، وريني."
                ),
                response_format="verbose_json",
            )
        except APITimeoutError as exc:
            raise SpeechProviderTimeoutError("Speech provider timed out") from exc
        except APIStatusError as exc:
            status_code = getattr(exc, "status_code", None)
            if status_code == 429:
                raise SpeechProviderRateLimitError("Speech provider rate limit reached") from exc
            if status_code in (401, 403):
                raise SpeechProviderAuthError("Speech provider authentication failed") from exc
            raise SpeechProviderUnavailableError("Speech provider rejected the request") from exc
        except APIConnectionError as exc:
            raise SpeechProviderUnavailableError("Speech provider is unavailable") from exc
        except SpeechToTextError:
            raise
        except Exception as exc:  # SDK transport/version errors must not leak to clients.
            raise SpeechProviderUnavailableError("Speech provider is unavailable") from exc

        text = response.get("text", "") if isinstance(response, dict) else getattr(response, "text", "")
        text = str(text or "").strip()
        if not text:
            raise EmptyTranscriptionError("The speech provider returned an empty transcription")
        segments = response.get("segments", []) if isinstance(response, dict) else getattr(response, "segments", [])
        def unclear(segment: Any) -> bool:
            def value(key: str, default: float) -> float:
                raw = segment.get(key, default) if isinstance(segment, dict) else getattr(segment, key, default)
                return float(raw) if isinstance(raw, (int, float)) else default
            # Conservative acoustic rejection, not a clinical confidence score.
            return value("no_speech_prob", 0) > 0.85 or (
                value("avg_logprob", 0) < -1.5 and value("compression_ratio", 0) > 3
            )
        if segments and all(unclear(segment) for segment in segments):
            raise UnclearTranscriptionError("Recording was not clear enough to transcribe safely")
        return TranscriptionResult(text=text, language="ar", model=self.settings.groq_stt_model)

    async def transcribe_audio(self, *, filename: str, content_type: str, data: bytes) -> str:
        """Thin async adapter for future orchestration; existing STT stays unchanged."""
        result = await run_in_threadpool(
            lambda: self.transcribe(filename=filename, content_type=content_type, data=data)
        )
        return result.text
