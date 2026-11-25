"""Preparation-only; live Nemotron vectors + scoped in-memory cosine in next phase."""
from evaluation.runners.contracts import ADAPTER_REQUIREMENTS
STAGE="rag"
REQUIREMENTS=ADAPTER_REQUIREMENTS[STAGE]
PRODUCTION_ENTRYPOINT="app.services.embedding_service:OpenRouterEmbeddingService"
INDEX_ENTRYPOINT="evaluation.metrics.retrieval:InMemoryCosineIndex"
DIMENSIONS=2048
PRESCRIPTION_IMAGE_INDEXING_ALLOWED=False
