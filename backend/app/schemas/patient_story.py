from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


FactStatus = Literal["reported", "denied", "unknown", "declined"]
FollowUpTopic = Literal[
    "symptom_duration",
    "symptom_progress",
    "chronic_conditions",
    "current_medications",
    "medication_allergies",
    "doctor_reported_instructions",
    "visit_experience",
    "doctor_reported_diagnosis",
    "doctor_reported_tests",
    "doctor_reported_imaging",
    "doctor_reported_medications",
    "doctor_reported_follow_up",
    "new_symptoms",
    "test_completion",
    "medication_adherence",
    "instruction_difficulties",
    "follow_up_attendance",
    "additional_concerns",
]
StoryField = Literal[
    "chief_complaint",
    "symptoms",
    "symptom_duration",
    "symptom_progress",
    "chronic_conditions",
    "current_medications",
    "medication_allergies",
    "doctor_reported_instructions",
    "tests_mentioned",
    "doctor_reported_medications",
    "follow_up_instructions",
    "visit_experience",
    "medical_history",
    "new_symptoms",
    "test_completion",
    "medication_adherence",
    "instruction_difficulties",
    "follow_up_attendance",
    "additional_concerns",
]


class StoryModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PatientContext(StoryModel):
    first_name: str = Field(min_length=1, max_length=80)
    age: int | None = Field(default=None, ge=0, le=130)
    specialty: str | None = Field(default=None, max_length=160)
    chief_complaint: str | None = Field(default=None, max_length=500)
    context_source: Literal["receptionist_recorded"] = "receptionist_recorded"


class PatientReportedFact(StoryModel):
    status: FactStatus = "unknown"
    values: list[str] = Field(default_factory=list, max_length=30)
    mentioned: bool = False
    evidence: list[str] = Field(default_factory=list, max_length=10)
    uncertainty: bool = False
    source: Literal["patient_reported"] = "patient_reported"
    clinical_verification: Literal["unverified"] = "unverified"

    @model_validator(mode="after")
    def validate_status_semantics(self):
        self.values = [item.strip() for item in self.values if item.strip()]
        self.evidence = [item.strip() for item in self.evidence if item.strip()]
        if self.status in {"unknown", "declined"} and self.values:
            raise ValueError("unknown or declined facts cannot contain values")
        if self.status in {"reported", "denied", "declined"} and not self.evidence:
            raise ValueError("reported, denied, or declined facts require transcript evidence")
        if self.values and not self.mentioned:
            raise ValueError("facts with values must be marked mentioned")
        return self


class DoctorReportedInformation(StoryModel):
    status: FactStatus = "unknown"
    statements: list[str] = Field(default_factory=list, max_length=20)
    tests_mentioned: list[str] = Field(default_factory=list, max_length=20)
    diagnoses_mentioned: list[str] = Field(default_factory=list, max_length=20)
    imaging_mentioned: list[str] = Field(default_factory=list, max_length=20)
    medications_mentioned: list[str] = Field(default_factory=list, max_length=20)
    medication_mentioned: bool = False
    follow_up_instructions: list[str] = Field(default_factory=list, max_length=20)
    medication_instructions: list[str] = Field(default_factory=list, max_length=20)
    follow_up_date_text: str | None = Field(default=None, max_length=255)
    evidence: list[str] = Field(default_factory=list, max_length=10)
    uncertainty: bool = False
    source: Literal["patient_reported"] = "patient_reported"
    clinical_verification: Literal["unverified"] = "unverified"

    @model_validator(mode="after")
    def validate_report(self):
        collections = (
            self.statements,
            self.tests_mentioned,
            self.diagnoses_mentioned,
            self.imaging_mentioned,
            self.medications_mentioned,
            self.medication_instructions,
            self.follow_up_instructions,
        )
        if self.status in {"unknown", "declined"} and any(collections):
            raise ValueError("unknown or declined doctor reports cannot contain facts")
        if self.status in {"reported", "denied", "declined"} and not self.evidence:
            raise ValueError("reported, denied, or declined doctor reports require evidence")
        if self.medications_mentioned:
            self.medication_mentioned = True
        return self


class PatientStory(StoryModel):
    chief_complaint: PatientReportedFact = Field(default_factory=PatientReportedFact)
    symptoms: PatientReportedFact = Field(default_factory=PatientReportedFact)
    symptom_duration: PatientReportedFact = Field(default_factory=PatientReportedFact)
    symptom_progress: PatientReportedFact = Field(default_factory=PatientReportedFact)
    chronic_conditions: PatientReportedFact = Field(default_factory=PatientReportedFact)
    current_medications: PatientReportedFact = Field(default_factory=PatientReportedFact)
    medication_allergies: PatientReportedFact = Field(default_factory=PatientReportedFact)
    visit_experience: PatientReportedFact = Field(default_factory=PatientReportedFact)
    medical_history: PatientReportedFact = Field(default_factory=PatientReportedFact)
    new_symptoms: PatientReportedFact = Field(default_factory=PatientReportedFact)
    test_completion: PatientReportedFact = Field(default_factory=PatientReportedFact)
    medication_adherence: PatientReportedFact = Field(default_factory=PatientReportedFact)
    instruction_difficulties: PatientReportedFact = Field(default_factory=PatientReportedFact)
    follow_up_attendance: PatientReportedFact = Field(default_factory=PatientReportedFact)
    additional_concerns: PatientReportedFact = Field(default_factory=PatientReportedFact)
    doctor_reported: DoctorReportedInformation = Field(default_factory=DoctorReportedInformation)


class StoryCorrection(StoryModel):
    field: StoryField
    previous_value: str | None = Field(default=None, max_length=500)
    corrected_value: str = Field(min_length=1, max_length=500)
    evidence: str = Field(min_length=1, max_length=500)
    source: Literal["patient_reported"] = "patient_reported"
    clinical_verification: Literal["unverified"] = "unverified"


class StoryExtractionResult(StoryModel):
    extracted_story: PatientStory
    corrections: list[StoryCorrection] = Field(default_factory=list, max_length=20)
    contradictions: list[str] = Field(default_factory=list, max_length=20)
    transcript_relevant: bool = True
    patient_uncertain: bool = False
    stop_requested: bool = False


class ConversationHistoryTurn(StoryModel):
    patient_message: str = Field(min_length=1, max_length=12_000)
    assistant_message: str = Field(min_length=1, max_length=1_000)
    selected_topic: FollowUpTopic | None = None


class PatientStoryInput(StoryModel):
    patient_context: PatientContext
    current_story: PatientStory = Field(default_factory=PatientStory)
    asked_topics: list[FollowUpTopic] = Field(default_factory=list, max_length=20)
    recent_conversation: list[ConversationHistoryTurn] = Field(default_factory=list, max_length=6)
    new_transcript: str = Field(min_length=1, max_length=12_000)
    conversation_type: Literal["initial", "followup"] = "initial"
    prior_confirmed_story: PatientStory | None = None


class ProposedStoryUpdate(StoryModel):
    field: StoryField
    operation: Literal["add", "replace", "set_status"]
    status: FactStatus
    values: list[str] = Field(default_factory=list, max_length=30)
    evidence: list[str] = Field(default_factory=list, max_length=10)
    source: Literal["patient_reported"] = "patient_reported"
    clinical_verification: Literal["unverified"] = "unverified"


class QuestionPolicyResult(StoryModel):
    missing_topics: list[FollowUpTopic]
    selected_topic: FollowUpTopic | None = None
    ready_for_review: bool
    clarification_required: bool = False


class FollowUpGenerationResult(StoryModel):
    selected_topic: FollowUpTopic
    question: str = Field(min_length=2, max_length=350)


class ClarificationGenerationResult(StoryModel):
    question: str = Field(min_length=2, max_length=350)


class SafetySignal(StoryModel):
    code: Literal["potential_urgent_symptom"]
    matched_category: str = Field(min_length=1, max_length=80)
    notice: str = "Unvalidated conservative signal for a separate safety workflow"


class StoryProcessingResult(StoryModel):
    extracted_data: StoryExtractionResult
    proposed_story: PatientStory
    proposed_updates: list[ProposedStoryUpdate]
    missing_topics: list[FollowUpTopic]
    selected_topic: FollowUpTopic | None = None
    next_question: str | None = None
    ready_for_review: bool
    clarification_required: bool = False
    safety_flags: list[SafetySignal] = Field(default_factory=list)
    degraded_mode: bool = False

