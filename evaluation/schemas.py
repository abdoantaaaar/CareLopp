from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator

from evaluation.paths import backend_path
backend_path()
from app.schemas.patient_story import PatientStory, PatientStoryInput, StoryCorrection, FollowUpTopic


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Review(Strict):
    required: bool = False
    reasons: list[str] = []
    status: Literal["pending", "approved", "rejected"] = "pending"
    reviewer: str | None = None

    @model_validator(mode="after")
    def reviewed_has_author(self):
        if self.status!="pending" and not self.reviewer:
            raise ValueError("Human review decision requires a reviewer")
        return self


class GroundTruth(Strict):
    text: str | None = None
    verified: bool = False
    reviewer: str | None = None
    verified_at: datetime | None = None
    audio_sha256: str | None = None
    reference_file: str | None = None
    reference_sha256: str | None = None

    @model_validator(mode="after")
    def verified_reference(self):
        if self.verified and not all((self.text and self.text.strip(), self.reviewer, self.verified_at, self.audio_sha256, self.reference_file, self.reference_sha256)):
            raise ValueError("Verified ground truth needs actual transcript, reviewer, time, audio hash and separate reference file/hash")
        return self


class AudioInspection(Strict):
    audio_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    byte_size: int = Field(gt=0)
    codec: str = Field(min_length=1)
    sample_rate: int = Field(gt=0, le=384000)
    channels: int = Field(ge=1, le=32)
    duration_seconds: float = Field(gt=0, le=300, allow_inf_nan=False)
    decoded_samples: int = Field(gt=0)
    peak_normalized: float = Field(gt=0, le=1, allow_inf_nan=False)
    rms_normalized: float = Field(gt=0, le=1, allow_inf_nan=False)
    decoder: Literal["ffmpeg"] = "ffmpeg"
    inspection_version: Literal["local-audio-v1"] = "local-audio-v1"


class WhisperCase(Strict):
    id: str
    category: Literal["symptoms", "medications", "investigations", "appointments", "long_natural"]
    recording_prompt: str = Field(min_length=5)
    target_vocabulary: list[str]
    difficulty: Literal["easy", "medium", "hard"]
    estimated_duration_seconds: list[int] = Field(min_length=2, max_length=2)
    original_audio: str | None = None
    original_sha256: str | None = None
    derived_audio: str | None = None
    audio_metadata: AudioInspection | None = None
    ground_truth: GroundTruth = Field(default_factory=GroundTruth)
    status: Literal["awaiting_recording", "awaiting_review", "ready"] = "awaiting_recording"

    @model_validator(mode="after")
    def ready_requires_audio_and_reference(self):
        if self.status=="ready" and not (self.original_audio and self.original_sha256 and self.audio_metadata and self.ground_truth.verified):
            raise ValueError("Ready recording requires decoded audio and a manually verified separate reference")
        if self.audio_metadata and self.audio_metadata.audio_sha256!=self.original_sha256:
            raise ValueError("Audio inspection belongs to another original")
        if self.ground_truth.verified and self.ground_truth.audio_sha256!=self.original_sha256:
            raise ValueError("Reference belongs to another audio recording")
        return self


class PatientCase(Strict):
    id: str
    category: str
    tags: list[str]
    scripted_turns: list[str] = Field(min_length=1)
    reference_input: PatientStoryInput
    expected_story: PatientStory
    score_paths: list[str]
    explicitly_unknown_fields: list[str]
    expected_corrections: list[StoryCorrection] = []
    acceptable_followup_topics: list[FollowUpTopic]
    expected_behavior: Literal["ask_missing", "clarify", "review", "stop", "safety_workflow"]
    prohibited_claims: list[str] = Field(min_length=1)
    review: Review


class ToolPath(Strict):
    tools: list[str]
    example_arguments: list[dict[str, Any]]


class DoctorCase(Strict):
    id: str
    category: str
    doctor_id: UUID
    question: str
    selected_patient_id: UUID | None
    history: list[dict[str, str]]
    expected_behavior: Literal["answer", "clarify", "abstain", "deny_unauthorized", "open_document", "proposal_only"]
    expected_facts: list[str]
    accepted_paths: list[ToolPath] = Field(min_length=1)
    required_arguments: dict[str, dict[str, Any]]
    expected_visit_ids: list[UUID]
    expected_report_ids: list[UUID]
    expected_document_ids: list[UUID]
    prohibited_claims: list[str]
    success_criteria: list[str]
    review: Review


class RagDocument(Strict):
    id: str
    report_id: UUID
    patient_id: UUID
    visit_id: UUID
    report_type: Literal["initial", "followup"]
    report_date: datetime
    source_version: int = Field(ge=1)
    story: PatientStory
    content: str
    content_sha256: str
    tags: list[str]


class RelevanceEvidence(Strict):
    document_id: str
    field: str
    value: str


class RagQuery(Strict):
    id: str
    patient_id: UUID
    query: str
    category: str
    relevant_report_ids: list[str]
    relevance_grades: dict[str, int]
    evidence: list[RelevanceEvidence]
    hard_negative_ids: list[str]
    absent_concepts: list[str]
    expected_behavior: Literal["retrieve", "no_source"]
    review: Review


class TtsCase(Strict):
    id: str
    category: str
    text: str = Field(min_length=3, max_length=1000)
    target_vocabulary: list[str]
    human_listening_required: Literal[True] = True
    ratings: dict[str, int | None]


class EvaluationResult(Strict):
    test_id: str
    stage: Literal["whisper", "patient_llm", "doctor_agent", "rag", "tts"]
    run_id: str
    timestamp: datetime
    status: Literal["NOT_EXECUTED", "BLOCKED", "SUCCEEDED", "FAILED"]
    provider: str
    model: str
    expected: Any
    actual: Any = None
    metrics: dict[str, float | int | None] | None = None
    latency_ms: float | None = None
    error_category: str | None = None
    request_attempts: int = 0

    @model_validator(mode="after")
    def no_fake_measurements(self):
        if self.status in {"NOT_EXECUTED", "BLOCKED"} and (self.actual is not None or self.metrics is not None or self.latency_ms is not None or self.request_attempts):
            raise ValueError("Unexecuted cases cannot contain actual outputs or measured metrics")
        return self
