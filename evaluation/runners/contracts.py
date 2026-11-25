from typing import Protocol, Any
from evaluation.schemas import EvaluationResult


class StageAdapter(Protocol):
    """Future adapter must preserve real orchestration and count every HTTP attempt."""
    async def run_case(self, case: Any, *, request_budget: int) -> EvaluationResult: ...


ADAPTER_REQUIREMENTS={
    "patient_llm": "Use production extraction + processing; evaluate last-turn verified-history and model-carried multi-turn runs separately; record degraded_mode, prompt/config version; no ConversationManager DB calls.",
    "doctor_agent": "Run real DoctorAgentService + real GPT-OSS native tool loop against a future isolated fixture store. Current executor needs SQLAlchemy Session; no live adapter is installed. Do not substitute scripted tool choices. Never call follow-up confirmation.",
    "rag": "Use real OpenRouterEmbeddingService for all corpus/query vectors, then patient-filtered InMemoryCosineIndex; supply budget-counting transport because service internally retries 3 times. No Neon, no prescription images. This is not pgvector acceptance.",
    "tts": "Reuse ElevenLabsTextToSpeechService, save synthetic audio only, measure first HTTP audio byte separately from device playback and full generation. No human quality scores until listening; no adapter installed yet.",
}
