"""ElevenLabs-backed Arabic speech synthesis.

Patient-specific text is never cached by default. Callers may explicitly opt in
to the small process-memory cache only for reviewed, non-sensitive reusable
phrases such as a generic greeting.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from hashlib import sha256
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.core.config import Settings, get_settings


class TextToSpeechError(RuntimeError):
    pass


class TextToSpeechNotConfiguredError(TextToSpeechError):
    pass


class TextToSpeechInputError(TextToSpeechError):
    pass


class TextToSpeechTimeoutError(TextToSpeechError):
    pass


class TextToSpeechAuthenticationError(TextToSpeechError):
    pass


class TextToSpeechCreditsError(TextToSpeechError):
    pass


class TextToSpeechRateLimitError(TextToSpeechError):
    pass


class TextToSpeechVoiceError(TextToSpeechError):
    pass


class TextToSpeechProviderError(TextToSpeechError):
    pass


@dataclass(frozen=True)
class SynthesizedSpeech:
    audio: bytes
    media_type: str
    output_format: str
    model: str
    voice_id: str
    from_cache: bool = False


class ElevenLabsTextToSpeechService:
    _cache: "OrderedDict[str, SynthesizedSpeech]" = OrderedDict()
    _cache_limit = 32

    def __init__(self, settings: Settings | None = None, client: Any | None = None):
        self.settings = settings or get_settings()
        self._client = client

    async def synthesize_speech(
        self,
        text: str,
        voice_id: str | None = None,
        *,
        cacheable: bool = False,
    ) -> SynthesizedSpeech:
        normalized = " ".join(text.strip().split())
        if not normalized:
            raise TextToSpeechInputError("Speech text is required")
        if len(normalized) > self.settings.elevenlabs_max_text_chars:
            raise TextToSpeechInputError("Speech text is too long")
        selected_voice = (voice_id or self.settings.elevenlabs_voice_id or "").strip()
        if not self.settings.elevenlabs_api_key or not selected_voice:
            raise TextToSpeechNotConfiguredError("ElevenLabs speech synthesis is not configured")

        cache_key = self._cache_key(normalized, selected_voice)
        if cacheable and cache_key in self._cache:
            cached = self._cache.pop(cache_key)
            self._cache[cache_key] = cached
            return SynthesizedSpeech(**{**cached.__dict__, "from_cache": True})

        url = f"{self.settings.elevenlabs_base_url.rstrip('/')}/text-to-speech/{selected_voice}"
        owns_client = self._client is None
        client = self._client or httpx.AsyncClient(timeout=self.settings.elevenlabs_timeout_seconds)
        try:
            response = await client.post(
                url,
                params={"output_format": self.settings.elevenlabs_output_format},
                headers={
                    "xi-api-key": self.settings.elevenlabs_api_key,
                    "Accept": self._media_type(self.settings.elevenlabs_output_format),
                    "Content-Type": "application/json",
                },
                json={"text": normalized, "model_id": self.settings.elevenlabs_model_id},
            )
        except httpx.TimeoutException as exc:
            raise TextToSpeechTimeoutError("ElevenLabs speech synthesis timed out") from exc
        except httpx.RequestError as exc:
            raise TextToSpeechProviderError("ElevenLabs speech synthesis is unavailable") from exc
        finally:
            if owns_client:
                await client.aclose()

        if response.status_code != 200:
            self._raise_provider_error(response)
        audio = bytes(response.content or b"")
        if not audio:
            raise TextToSpeechProviderError("ElevenLabs returned empty audio")
        result = SynthesizedSpeech(
            audio=audio,
            media_type=self._media_type(self.settings.elevenlabs_output_format),
            output_format=self.settings.elevenlabs_output_format,
            model=self.settings.elevenlabs_model_id,
            voice_id=selected_voice,
        )
        if cacheable:
            self._cache[cache_key] = result
            while len(self._cache) > self._cache_limit:
                self._cache.popitem(last=False)
        return result

    async def stream_speech(
        self,
        text: str,
        voice_id: str | None = None,
    ) -> AsyncIterator[bytes]:
        """Yield ElevenLabs HTTP streaming audio without buffering the provider response."""
        normalized = " ".join(text.strip().split())
        if not normalized:
            raise TextToSpeechInputError("Speech text is required")
        if len(normalized) > self.settings.elevenlabs_max_text_chars:
            raise TextToSpeechInputError("Speech text is too long")
        selected_voice = (voice_id or self.settings.elevenlabs_voice_id or "").strip()
        if not self.settings.elevenlabs_api_key or not selected_voice:
            raise TextToSpeechNotConfiguredError("ElevenLabs speech synthesis is not configured")

        url = f"{self.settings.elevenlabs_base_url.rstrip('/')}/text-to-speech/{selected_voice}/stream"
        owns_client = self._client is None
        client = self._client or httpx.AsyncClient(timeout=self.settings.elevenlabs_timeout_seconds)
        try:
            try:
                async with client.stream(
                    "POST",
                    url,
                    params={"output_format": self.settings.elevenlabs_output_format},
                    headers={
                        "xi-api-key": self.settings.elevenlabs_api_key,
                        "Accept": self._media_type(self.settings.elevenlabs_output_format),
                        "Content-Type": "application/json",
                    },
                    json={"text": normalized, "model_id": self.settings.elevenlabs_model_id},
                ) as response:
                    if response.status_code != 200:
                        await response.aread()
                        self._raise_provider_error(response)
                    yielded = False
                    async for chunk in response.aiter_bytes(16 * 1024):
                        if chunk:
                            yielded = True
                            yield bytes(chunk)
                    if not yielded:
                        raise TextToSpeechProviderError("ElevenLabs returned empty audio")
            except httpx.TimeoutException as exc:
                raise TextToSpeechTimeoutError("ElevenLabs speech synthesis timed out") from exc
            except httpx.RequestError as exc:
                raise TextToSpeechProviderError("ElevenLabs speech synthesis is unavailable") from exc
        finally:
            if owns_client:
                await client.aclose()

    def _cache_key(self, text: str, voice_id: str) -> str:
        material = "\0".join((text, voice_id, self.settings.elevenlabs_model_id, self.settings.elevenlabs_output_format))
        return sha256(material.encode("utf-8")).hexdigest()

    @staticmethod
    def _media_type(output_format: str) -> str:
        if output_format.startswith("mp3_"):
            return "audio/mpeg"
        if output_format.startswith("opus_"):
            return "audio/ogg"
        if output_format.startswith("ulaw_"):
            return "audio/basic"
        return "audio/wav" if output_format.startswith("wav_") else "application/octet-stream"

    @staticmethod
    def _error_code(response: Any) -> str:
        try:
            payload = response.json()
        except Exception:
            return ""
        detail = payload.get("detail", payload) if isinstance(payload, dict) else {}
        if isinstance(detail, dict):
            return str(detail.get("code") or detail.get("status") or "").lower()
        return ""

    def _raise_provider_error(self, response: Any) -> None:
        code = self._error_code(response)
        status_code = int(response.status_code)
        if status_code == 402 or code in {"insufficient_credits", "quota_exceeded", "payment_required"}:
            raise TextToSpeechCreditsError("ElevenLabs credits are insufficient")
        if status_code == 401 or code in {"invalid_api_key", "missing_permissions"}:
            raise TextToSpeechAuthenticationError("ElevenLabs authentication or permissions failed")
        if status_code == 429 or code in {"rate_limit_exceeded", "concurrent_limit_exceeded", "system_busy"}:
            raise TextToSpeechRateLimitError("ElevenLabs rate limit reached")
        if status_code == 404 or code in {"voice_not_found", "voice_access_denied"}:
            raise TextToSpeechVoiceError("Configured ElevenLabs voice is unavailable")
        if status_code in {400, 422}:
            raise TextToSpeechInputError("ElevenLabs rejected the speech request")
        raise TextToSpeechProviderError("ElevenLabs speech synthesis failed")
