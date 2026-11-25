from __future__ import annotations

import json
from typing import Any, Literal, Protocol

from groq import APIConnectionError, APIStatusError, APITimeoutError, AsyncGroq
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.schemas.rag import RagModelAnswer
from app.services.rag_answer_prompts import build_rag_answer_system_prompt, build_rag_answer_user_prompt


class RagAnswerProvider(Protocol):
    async def generate_answer(
        self,
        question: str,
        evidence: list[dict],
        audience: Literal["patient", "doctor"] = "patient",
        history: list[dict] | None = None,
    ) -> RagModelAnswer: ...


class RagAnswerProviderError(RuntimeError):
    pass


class RagAnswerNotConfiguredError(RagAnswerProviderError):
    pass


class RagAnswerTimeoutError(RagAnswerProviderError):
    pass


class RagAnswerRateLimitError(RagAnswerProviderError):
    pass


class RagAnswerInvalidResponseError(RagAnswerProviderError):
    pass


STRICT_ANSWER_SCHEMA = {
    "name": "careloop_grounded_answer",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "answer": {"type": "string", "minLength": 1, "maxLength": 4000},
            "source_visit_ids": {
                "type": "array",
                "items": {"type": "string"},
                "maxItems": 10,
            },
            "abstained": {"type": "boolean"},
        },
        "required": ["answer", "source_visit_ids", "abstained"],
        "additionalProperties": False,
    },
}


class GroqRagAnswerProvider:
    def __init__(
        self,
        settings: Settings | None = None,
        client: Any | None = None,
        *,
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
    ):
        self.settings = settings or get_settings()
        self._client = client
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries

    @property
    def client(self):
        if self._client is None:
            if not self.settings.groq_api_key:
                raise RagAnswerNotConfiguredError("RAG answer provider is not configured")
            self._client = AsyncGroq(
                api_key=self.settings.groq_api_key,
                timeout=(
                    self._timeout_seconds
                    if self._timeout_seconds is not None
                    else self.settings.rag_answer_timeout_seconds
                ),
                max_retries=(
                    self._max_retries
                    if self._max_retries is not None
                    else self.settings.rag_answer_max_retries
                ),
            )
        return self._client

    async def generate_answer(
        self,
        question: str,
        evidence: list[dict],
        audience: Literal["patient", "doctor"] = "patient",
        history: list[dict] | None = None,
    ) -> RagModelAnswer:
        if self.settings.rag_answer_provider.lower() != "groq":
            raise RagAnswerNotConfiguredError("Configured RAG answer provider is unsupported")
        try:
            response = await self.client.chat.completions.create(
                model=self.settings.rag_answer_model,
                messages=[
                    {"role": "system", "content": build_rag_answer_system_prompt(audience)},
                    {
                        "role": "user",
                        "content": build_rag_answer_user_prompt(question, evidence, history),
                    },
                ],
                temperature=self.settings.rag_answer_temperature,
                max_completion_tokens=self.settings.rag_answer_max_tokens,
                response_format={"type": "json_schema", "json_schema": STRICT_ANSWER_SCHEMA},
            )
        except APITimeoutError as exc:
            raise RagAnswerTimeoutError("RAG answer provider timed out") from exc
        except APIStatusError as exc:
            status_code = getattr(exc, "status_code", None)
            if status_code == 429:
                raise RagAnswerRateLimitError("RAG answer provider rate limit reached") from exc
            raise RagAnswerProviderError("RAG answer provider rejected the request") from exc
        except APIConnectionError as exc:
            raise RagAnswerProviderError("RAG answer provider is unavailable") from exc
        except RagAnswerProviderError:
            raise
        except Exception as exc:
            raise RagAnswerProviderError("RAG answer provider is unavailable") from exc

        content = self._response_content(response)
        try:
            return RagModelAnswer.model_validate(json.loads(content))
        except (json.JSONDecodeError, ValidationError, TypeError) as exc:
            raise RagAnswerInvalidResponseError("RAG answer provider returned invalid structured output") from exc

    async def generate_text(
        self,
        prompt: str,
        *,
        system_prompt: str = "Respond naturally in Egyptian Arabic.",
        response_schema: dict | None = None,
        max_completion_tokens: int | None = None,
        reasoning_effort: Literal["low", "medium", "high"] | None = None,
    ) -> str:
        """Reusable GPT-OSS text adapter for later workflows.

        It intentionally performs no onboarding orchestration or medical
        extraction. A caller may supply a reviewed JSON schema in a later task.
        """
        normalized = prompt.strip()
        if not normalized:
            raise RagAnswerProviderError("Generation prompt is required")
        if self.settings.rag_answer_provider.lower() != "groq":
            raise RagAnswerNotConfiguredError("Configured RAG answer provider is unsupported")
        kwargs: dict[str, Any] = {
            "model": self.settings.rag_answer_model,
            "messages": [
                {"role": "system", "content": system_prompt.strip()},
                {"role": "user", "content": normalized},
            ],
            "temperature": self.settings.rag_answer_temperature,
            "max_completion_tokens": max_completion_tokens or self.settings.rag_answer_max_tokens,
        }
        if reasoning_effort:
            # The installed Groq 0.26 SDK forwards newer API options through
            # extra_body; a direct keyword raises TypeError before any HTTP call.
            kwargs["extra_body"] = {"reasoning_effort": reasoning_effort}
            kwargs["reasoning_format"] = "hidden"
        if response_schema is not None:
            kwargs["response_format"] = {"type": "json_schema", "json_schema": response_schema}
        try:
            response = await self.client.chat.completions.create(**kwargs)
        except APITimeoutError as exc:
            raise RagAnswerTimeoutError("RAG answer provider timed out") from exc
        except APIStatusError as exc:
            status_code = getattr(exc, "status_code", None)
            if status_code == 429:
                raise RagAnswerRateLimitError("RAG answer provider rate limit reached") from exc
            raise RagAnswerProviderError("RAG answer provider rejected the request") from exc
        except APIConnectionError as exc:
            raise RagAnswerProviderError("RAG answer provider is unavailable") from exc
        except RagAnswerProviderError:
            raise
        except Exception as exc:
            raise RagAnswerProviderError("RAG answer provider is unavailable") from exc
        return self._response_content(response)

    @staticmethod
    def _response_content(response: Any) -> str:
        try:
            content = response.choices[0].message.content
        except (AttributeError, IndexError, TypeError) as exc:
            raise RagAnswerInvalidResponseError("RAG answer provider returned no answer") from exc
        if not isinstance(content, str) or not content.strip():
            raise RagAnswerInvalidResponseError("RAG answer provider returned no answer")
        return content.strip()
