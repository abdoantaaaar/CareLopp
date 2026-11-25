from __future__ import annotations

import asyncio
import logging
import math
from dataclasses import dataclass
from time import perf_counter
from typing import Any, Literal, Protocol

import httpx

from app.core.config import Settings, get_settings


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EmbeddingRequestDiagnostics:
    model: str
    input_type: Literal["passage", "query"]
    status_code: int
    dimensions: int
    duration_ms: int


class EmbeddingError(RuntimeError):
    pass


class EmbeddingNotConfiguredError(EmbeddingError):
    pass


class EmbeddingProviderError(EmbeddingError):
    pass


class EmbeddingRateLimitError(EmbeddingError):
    pass


class EmbeddingTimeoutError(EmbeddingError):
    pass


class EmbeddingInvalidResponseError(EmbeddingError):
    pass


class EmbeddingProvider(Protocol):
    async def generate_document_embedding(self, text: str) -> list[float]: ...

    async def generate_query_embedding(self, text: str) -> list[float]: ...


class OpenRouterEmbeddingService:
    def __init__(self, settings: Settings | None = None, client: Any | None = None):
        self.settings = settings or get_settings()
        self.client = client
        self.last_diagnostics: EmbeddingRequestDiagnostics | None = None

    async def generate_document_embedding(self, text: str) -> list[float]:
        return await self._generate(text, "passage")

    async def generate_query_embedding(self, text: str) -> list[float]:
        return await self._generate(text, "query")

    async def _generate(self, text: str, input_type: Literal["passage", "query"]) -> list[float]:
        cleaned = text.strip()
        if not cleaned:
            raise EmbeddingInvalidResponseError("Embedding input is empty")
        if not self.settings.openrouter_api_key:
            raise EmbeddingNotConfiguredError("Embedding provider is not configured")

        payload = {
            "model": self.settings.openrouter_embedding_model,
            "input": cleaned,
            "input_type": input_type,
            "dimensions": self.settings.embedding_dimensions,
            "encoding_format": "float",
        }
        headers = {
            "Authorization": f"Bearer {self.settings.openrouter_api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": self.settings.openrouter_http_referer,
            "X-Title": "CareLoop AI",
        }
        client = self.client or httpx.AsyncClient(timeout=self.settings.embedding_timeout_seconds)
        owns_client = self.client is None
        started_at = perf_counter()
        try:
            for attempt in range(3):
                try:
                    response = await client.post(
                        self.settings.openrouter_embeddings_url,
                        headers=headers,
                        json=payload,
                    )
                except httpx.TimeoutException as exc:
                    if attempt < 2:
                        await asyncio.sleep(0.15 * (2**attempt))
                        continue
                    raise EmbeddingTimeoutError("Embedding provider timed out") from exc
                except httpx.HTTPError as exc:
                    if attempt < 2:
                        await asyncio.sleep(0.15 * (2**attempt))
                        continue
                    raise EmbeddingProviderError("Embedding provider is unavailable") from exc

                if response.status_code == 429:
                    if attempt < 2:
                        await asyncio.sleep(0.2 * (2**attempt))
                        continue
                    raise EmbeddingRateLimitError("Embedding provider rate limit reached")
                if response.status_code in (401, 403):
                    raise EmbeddingProviderError("Embedding provider authentication failed")
                if response.status_code in (500, 502, 503, 504):
                    if attempt < 2:
                        await asyncio.sleep(0.15 * (2**attempt))
                        continue
                    raise EmbeddingProviderError("Embedding provider is unavailable")
                if response.status_code >= 400:
                    raise EmbeddingProviderError("Embedding provider rejected the request")
                vector = self._parse_embedding(response)
                diagnostics = EmbeddingRequestDiagnostics(
                    model=self.settings.openrouter_embedding_model,
                    input_type=input_type,
                    status_code=response.status_code,
                    dimensions=len(vector),
                    duration_ms=round((perf_counter() - started_at) * 1000),
                )
                self.last_diagnostics = diagnostics
                logger.info(
                    "Embedding request succeeded model=%s input_type=%s status=%s dimensions=%s duration_ms=%s",
                    diagnostics.model,
                    diagnostics.input_type,
                    diagnostics.status_code,
                    diagnostics.dimensions,
                    diagnostics.duration_ms,
                )
                return vector
            raise EmbeddingProviderError("Embedding provider is unavailable")
        finally:
            if owns_client:
                await client.aclose()

    def _parse_embedding(self, response: httpx.Response) -> list[float]:
        try:
            raw = response.json()["data"][0]["embedding"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise EmbeddingInvalidResponseError("Embedding provider returned an invalid response") from exc
        if not isinstance(raw, list) or len(raw) != self.settings.embedding_dimensions:
            raise EmbeddingInvalidResponseError("Embedding vector has an invalid dimension")
        vector: list[float] = []
        for value in raw:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise EmbeddingInvalidResponseError("Embedding vector contains a non-numeric value")
            number = float(value)
            if not math.isfinite(number):
                raise EmbeddingInvalidResponseError("Embedding vector contains a non-finite value")
            vector.append(number)
        return vector
