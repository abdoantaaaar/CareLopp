import json
from evaluation.paths import ROOT
from evaluation.schemas import WhisperCase, PatientCase, DoctorCase, RagDocument, RagQuery, TtsCase

FILES={
    "whisper": ("datasets/whisper/manifest.json",WhisperCase),
    "patient_llm": ("datasets/patient_llm/scenarios.json",PatientCase),
    "doctor_agent": ("datasets/doctor_agent/scenarios.json",DoctorCase),
    "rag": ("datasets/rag/queries.json",RagQuery),
    "tts": ("datasets/tts/sentences.json",TtsCase),
}


def read_json(relative):
    return json.loads((ROOT/relative).read_text(encoding="utf-8"))


def load_stage(stage):
    filename,model=FILES[stage]
    return [model.model_validate(row) for row in read_json(filename)]


def load_documents():
    return [RagDocument.model_validate(row) for row in read_json("datasets/rag/documents.json")]
