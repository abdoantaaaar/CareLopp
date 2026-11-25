import math

import httpx
import pytest

from app.core.config import Settings
from app.services.embedding_service import (
    EmbeddingInvalidResponseError,
    EmbeddingNotConfiguredError,
    EmbeddingProviderError,
    EmbeddingRateLimitError,
    EmbeddingTimeoutError,
    OpenRouterEmbeddingService,
)


class FakeResponse:
    def __init__(self, status_code: int, body: dict):
        self.status_code = status_code
        self._body = body

    def json(self):
        return self._body


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def settings(**kwargs) -> Settings:
    api_key = kwargs.pop("openrouter_api_key", "test-key")
    return Settings(
        openrouter_api_key=api_key,
        openrouter_embedding_model="nvidia/nemotron-3.5-embed-1b:free",
        embedding_dimensions=4,
        **kwargs,
    )


@pytest.mark.anyio
async def test_document_and_query_embedding_contract_and_success():
    client = FakeClient([
        FakeResponse(200, {"data": [{"embedding": [1, 2.5, 3, 4]}]}),
        FakeResponse(200, {"data": [{"embedding": [4, 3, 2, 1]}]}),
    ])
    service = OpenRouterEmbeddingService(settings(), client)
    assert await service.generate_document_embedding("approved synthetic visit") == [1.0, 2.5, 3.0, 4.0]
    assert await service.generate_query_embedding("requested tests") == [4.0, 3.0, 2.0, 1.0]
    assert client.calls[0][1]["json"]["input_type"] == "passage"
    assert client.calls[1][1]["json"]["input_type"] == "query"
    assert client.calls[0][1]["json"]["dimensions"] == 4
    assert service.last_diagnostics is not None
    assert service.last_diagnostics.model == "nvidia/nemotron-3.5-embed-1b:free"
    assert service.last_diagnostics.input_type == "query"
    assert service.last_diagnostics.status_code == 200
    assert service.last_diagnostics.dimensions == 4


@pytest.mark.anyio
@pytest.mark.parametrize(
    "body",
    [
        {"data": []},
        {"data": [{"embedding": [1, 2]}]},
        {"data": [{"embedding": [1, 2, "bad", 4]}]},
        {"data": [{"embedding": [1, 2, math.nan, 4]}]},
        {"data": [{"embedding": [1, 2, math.inf, 4]}]},
    ],
)
async def test_invalid_embedding_responses_are_rejected(body):
    service = OpenRouterEmbeddingService(settings(), FakeClient([FakeResponse(200, body)]))
    with pytest.raises(EmbeddingInvalidResponseError):
        await service.generate_query_embedding("question")


@pytest.mark.anyio
async def test_missing_key_rate_limit_and_timeout_are_clear_errors():
    with pytest.raises(EmbeddingNotConfiguredError):
        await OpenRouterEmbeddingService(settings(openrouter_api_key=""), FakeClient([])).generate_query_embedding("question")

    rate_limited = OpenRouterEmbeddingService(
        settings(),
        FakeClient([FakeResponse(429, {}), FakeResponse(429, {}), FakeResponse(429, {})]),
    )
    with pytest.raises(EmbeddingRateLimitError):
        await rate_limited.generate_query_embedding("question")

    request = httpx.Request("POST", "https://example.test")
    timed_out = OpenRouterEmbeddingService(
        settings(),
        FakeClient([httpx.ReadTimeout("timeout", request=request)] * 3),
    )
    with pytest.raises(EmbeddingTimeoutError):
        await timed_out.generate_query_embedding("question")


@pytest.mark.anyio
async def test_malformed_json_response_is_rejected():
    class MalformedResponse(FakeResponse):
        def json(self):
            raise ValueError("malformed")

    service = OpenRouterEmbeddingService(settings(), FakeClient([MalformedResponse(200, {})]))
    with pytest.raises(EmbeddingInvalidResponseError):
        await service.generate_document_embedding("synthetic visit")


@pytest.mark.anyio
async def test_transient_provider_errors_are_retried_then_sanitized():
    service = OpenRouterEmbeddingService(
        settings(),
        FakeClient([FakeResponse(503, {}), FakeResponse(503, {}), FakeResponse(503, {})]),
    )
    with pytest.raises(EmbeddingProviderError, match="provider is unavailable") as error:
        await service.generate_document_embedding("synthetic visit")
    assert "synthetic visit" not in str(error.value)
