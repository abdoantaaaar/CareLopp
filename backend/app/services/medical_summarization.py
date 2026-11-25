from __future__ import annotations

import asyncio
import json
from typing import Any, Protocol

import httpx

from app.core.config import Settings, get_settings
from app.schemas.api import MedicalSummaryPayload
from app.services.medical_quality import normalize_and_check_summary
from app.services.medical_prompts import SYSTEM_PROMPT, user_prompt


class SummarizationError(RuntimeError):
    pass


class SummarizationNotConfiguredError(SummarizationError):
    pass


class SummarizationProviderError(SummarizationError):
    pass


class SummarizationRateLimitError(SummarizationError):
    pass


class SummarizationTimeoutError(SummarizationError):
    pass


class SummarizationInvalidOutputError(SummarizationError):
    pass


class SummarizationTruncatedError(SummarizationError):
    pass


class MedicalSummarizationProvider(Protocol):
    async def summarize(self, transcript: str) -> MedicalSummaryPayload: ...


class MedicalSummarizationService:
    def __init__(self, settings: Settings | None = None, client: Any | None = None):
        self.settings = settings or get_settings()
        self.client = client

    async def summarize(self, transcript: str) -> MedicalSummaryPayload:
        cleaned = transcript.strip()
        if not cleaned:
            raise SummarizationInvalidOutputError("Transcript is empty")
        if len(cleaned) > self.settings.medical_summarization_max_transcript_chars:
            raise SummarizationInvalidOutputError("Transcript is too long")
        if not self.settings.openrouter_api_key:
            raise SummarizationNotConfiguredError("Medical summarization is not configured")

        payload = {
            "model": self.settings.openrouter_model,
            "temperature": self.settings.medical_summarization_temperature,
            "max_tokens": self.settings.medical_summarization_max_tokens,
            "reasoning": {"enabled": False},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt(cleaned)},
            ],
        }
        headers = {
            "Authorization": f"Bearer {self.settings.openrouter_api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": self.settings.openrouter_http_referer,
            "X-Title": "CareLoop AI",
        }
        client = self.client or httpx.AsyncClient(timeout=self.settings.openrouter_timeout_seconds)
        owns_client = self.client is None
        try:
            for attempt in range(2):
                try:
                    response = await client.post(
                        f"{self.settings.openrouter_base_url.rstrip('/')}/chat/completions",
                        headers=headers,
                        json=payload,
                    )
                except httpx.TimeoutException as exc:
                    if attempt == 0:
                        await asyncio.sleep(0.15)
                        continue
                    raise SummarizationTimeoutError("Summarization provider timed out") from exc
                except httpx.HTTPError as exc:
                    if attempt == 0:
                        await asyncio.sleep(0.15)
                        continue
                    raise SummarizationProviderError("Summarization provider is unavailable") from exc

                if response.status_code == 429:
                    if attempt == 0:
                        await asyncio.sleep(0.25)
                        continue
                    raise SummarizationRateLimitError("Summarization provider rate limit reached")
                if response.status_code in (401, 403):
                    raise SummarizationProviderError("Summarization provider authentication failed")
                if response.status_code in (500, 502, 503, 504) and attempt == 0:
                    await asyncio.sleep(0.15)
                    continue
                if response.status_code >= 400:
                    raise SummarizationProviderError("Summarization provider rejected the request")
                return self._parse_response(response, cleaned)
            raise SummarizationProviderError("Summarization provider is unavailable")
        finally:
            if owns_client:
                await client.aclose()

    @staticmethod
    def _parse_response(response: httpx.Response, transcript: str) -> MedicalSummaryPayload:
        try:
            body = response.json()
            choice = body["choices"][0]
            if choice.get("finish_reason") == "length":
                raise SummarizationTruncatedError("Summarization response was truncated")
            content = choice["message"]["content"]
        except SummarizationError:
            raise
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise SummarizationInvalidOutputError("Summarization provider returned an invalid response") from exc
        if not isinstance(content, str) or not content.strip():
            raise SummarizationInvalidOutputError("Summarization provider returned an empty response")
        raw = content.strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[1] if "\n" in raw else raw
            raw = raw.rsplit("```", 1)[0].strip()
        try:
            parsed = json.loads(raw)
            validated = MedicalSummaryPayload.model_validate(parsed)
            return normalize_and_check_summary(validated, transcript)
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            raise SummarizationInvalidOutputError("Summarization JSON failed validation") from exc
