from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.onboarding import OnboardingSessionOut
from app.schemas.patient_story import PatientStory


class LongitudinalModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FollowUpOpportunityOut(LongitudinalModel):
    id: UUID
    visit_id: UUID
    source_report_id: UUID
    interval_days: int
    due_at: datetime
    effective_due_at: datetime
    status: Literal["scheduled", "available", "in_progress", "completed", "skipped", "postponed"]
    available: bool
    active_session_id: UUID | None = None
    completed_report_id: UUID | None = None


class FollowUpStartOut(LongitudinalModel):
    opportunity: FollowUpOpportunityOut
    session: OnboardingSessionOut


class FollowUpPostponeIn(LongitudinalModel):
    days: int = Field(default=1, ge=1, le=30)


class DemoClockUpdateIn(LongitudinalModel):
    advance_days: int | None = Field(default=None, ge=0, le=365)
    after_minutes: Literal[1, 2, 3] | None = None
    skip_waiting: bool = False
    reset: bool = False

    @model_validator(mode="after")
    def one_action_only(self):
        actions = sum((self.advance_days is not None, self.after_minutes is not None, self.skip_waiting, self.reset))
        if actions != 1:
            raise ValueError("Choose exactly one demo-clock action")
        return self


class DemoClockOut(LongitudinalModel):
    enabled: bool
    simulated: bool
    mode: Literal["real", "days", "minutes"]
    offset_days: int
    test_minutes: int | None = None
    countdown_seconds: int | None = None
    next_follow_up_id: UUID | None = None
    next_follow_up_at: datetime | None = None
    real_now: datetime
    effective_now: datetime


class PatientReportOut(LongitudinalModel):
    report_id: UUID
    visit_id: UUID
    report_type: Literal["initial", "followup"]
    sequence_number: int
    parent_report_id: UUID | None = None
    confirmed_at: datetime
    source: Literal["patient_reported"] = "patient_reported"
    clinical_verification: Literal["unverified"] = "unverified"
    patient_confirmed: bool = True
    story: PatientStory


class TimelineEventOut(LongitudinalModel):
    event_id: UUID
    visit_id: UUID
    event_type: Literal["initial_report", "followup_report"]
    occurred_at: datetime
    title: str
    summary: list[str]
    source: Literal["patient_reported"] = "patient_reported"
    clinical_verification: Literal["unverified"] = "unverified"
    report: PatientReportOut
