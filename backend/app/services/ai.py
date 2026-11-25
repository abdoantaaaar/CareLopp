"""Explicit seams for AI work that is not part of the current STT feature.

Arabic speech-to-text is implemented in :mod:`speech_to_text`. The services in
this module remain disabled because they would interpret, summarize, or reason
about medical content.
"""


class AIUnavailableError(RuntimeError):
    pass


class ClinicalExtractionService:
    def extract(self, _text: str) -> dict:
        raise AIUnavailableError("Clinical extraction is not enabled in this phase")


class EmbeddingService:
    def embed(self, _text: str) -> list[float]:
        raise AIUnavailableError("Embeddings are not enabled in this phase")


class RagService:
    def retrieve(self, _query: str) -> list[dict]:
        raise AIUnavailableError("RAG is not enabled in this phase")


class AgentService:
    def respond(self, _query: str) -> dict:
        raise AIUnavailableError("Agent reasoning is not enabled in this phase")
