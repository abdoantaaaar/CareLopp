"""Preparation-only adapter contract. No provider or ConversationManager calls."""
from evaluation.runners.contracts import ADAPTER_REQUIREMENTS
STAGE="patient_llm"
REQUIREMENTS=ADAPTER_REQUIREMENTS[STAGE]
PRODUCTION_ENTRYPOINT="app.services.patient_story_service:PatientStoryProcessingService.process_patient_story"
EXTRACTION_ENTRYPOINT="app.services.patient_story_service:PatientStoryExtractionService.extract_patient_story"
BENCHMARK_UNITS=("latest-turn delta with verified history", "full conversation with model-carried state")
