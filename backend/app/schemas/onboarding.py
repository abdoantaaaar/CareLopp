from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.patient_story import FollowUpTopic, PatientStory


SessionStatus = Literal["not_started", "in_progress", "ready_for_review", "completed"]
SessionStage = Literal["opening", "storytelling", "clarification", "paused", "review", "completed"]


class OnboardingModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OnboardingStartIn(OnboardingModel):
    visit_id: UUID | None = None


class OnboardingMessageIn(OnboardingModel):
    session_id: UUID
    message: str = Field(min_length=1, max_length=12_000)
    client_request_id: str | None = Field(default=None, min_length=8, max_length=100)


class OnboardingSpeechIn(OnboardingModel):
    session_id: UUID
    client_request_id: str | None = Field(default=None, min_length=8, max_length=100)


class VoiceSessionTicketIn(OnboardingModel):
    session_id: UUID


class VoiceSessionTicketOut(OnboardingModel):
    ticket: str
    expires_at: datetime
    websocket_path: str


class OnboardingTranscriptionOut(OnboardingModel):
    transcript: str
    language: Literal["ar"] = "ar"
    model: str


class OpeningMessageResult(OnboardingModel):
    message: str = Field(min_length=2, max_length=700)


class OnboardingVisitContextOut(OnboardingModel):
    visit_id: UUID
    patient_first_name: str
    specialty: str | None = None
    chief_complaint: str | None = None
    visit_date: datetime


class OnboardingTurnOut(OnboardingModel):
    id: UUID
    client_request_id: str
    patient_message: str
    assistant_message: str
    selected_topic: FollowUpTopic | None = None
    created_at: datetime


class OnboardingSessionOut(OnboardingModel):
    session_id: UUID
    visit_context: OnboardingVisitContextOut
    status: SessionStatus
    stage: SessionStage
    opening_message: str
    draft_story: PatientStory
    asked_topics: list[FollowUpTopic]
    corrections: list[dict]
    uncertainty: dict
    turns: list[OnboardingTurnOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    resumed: bool = False
    conversation_type: Literal["initial", "followup"] = "initial"
    follow_up_opportunity_id: UUID | None = None


class OnboardingStatusOut(OnboardingModel):
    has_session: bool
    session_id: UUID | None = None
    visit_id: UUID | None = None
    status: SessionStatus | None = None
    stage: SessionStage | None = None
    ready_for_review: bool = False
    conversation_type: Literal["initial", "followup"] | None = None


class OnboardingMessageOut(OnboardingModel):
    session_id: UUID
    client_request_id: str
    status: SessionStatus
    stage: SessionStage
    assistant_message: str
    selected_topic: FollowUpTopic | None = None
    ready_for_review: bool
    clarification_required: bool = False
    safety_flags: list[dict] = Field(default_factory=list)


class OnboardingSummaryOut(OnboardingModel):
    session_id: UUID
    visit_id: UUID
    status: SessionStatus
    ready_for_review: bool
    patient_reported_story: PatientStory
    corrections: list[dict]
    uncertainty: dict
    clinical_verification: Literal["unverified"] = "unverified"


class OnboardingConfirmIn(OnboardingModel):
    session_id: UUID
    final_story: PatientStory
    expected_updated_at: datetime


class OnboardingConfirmationOut(OnboardingModel):
    session_id: UUID
    report_id: UUID
    visit_id: UUID
    status: Literal["completed"] = "completed"
    completion_message: str
    confirmed_at: datetime
    already_completed: bool = False
    source: Literal["patient_reported"] = "patient_reported"
    clinical_verification: Literal["unverified"] = "unverified"
    report_type: Literal["initial", "followup"] = "initial"


class ConfirmedPatientReportOut(OnboardingModel):
    report_id: UUID
    session_id: UUID
    visit_id: UUID
    patient_reported_story: PatientStory
    correction_audit: list[dict]
    confirmed_at: datetime
    source: Literal["patient_reported"] = "patient_reported"
    clinical_verification: Literal["unverified"] = "unverified"
    report_type: Literal["initial", "followup"] = "initial"
